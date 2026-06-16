"""
Routing Strategies (Strategy Pattern)
=====================================
Defines the ``RouteStrategy`` interface and two concrete strategies:

- **VectorRoute**  — digital PDFs whose text is directly extractable via PyMuPDF.
- **ScannedRoute** — raster images / scanned PDFs that need OCR (queued for Phase 3).

Each strategy consumes a :class:`~ml_tools.routing.classifier.ClassificationResult`
and produces a :class:`RouteResult` containing the data the downstream pipeline
needs (extracted text for vector docs, OCR-queue metadata for scanned docs).

Architecture
------------
::

    ClassificationResult ──▶ RouteStrategy.route() ──▶ RouteResult
                                    │
                    ┌───────────────┴───────────────┐
                    ▼                               ▼
              VectorRoute                     ScannedRoute
           (PyMuPDF text)                  (OCR queue metadata)

Usage
-----
>>> from ml_tools.routing.strategies import VectorRoute, ScannedRoute
>>> from ml_tools.routing import DocumentClassifier
>>> clf = DocumentClassifier()
>>> result = clf.classify("invoice.pdf")
>>> vr = VectorRoute()
>>> route_result = vr.route(result)
>>> route_result.extracted_text[:80]
"""
from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Dict, List, Optional

import fitz  # PyMuPDF
from pydantic import BaseModel, Field

from .classifier import (
    ClassificationFeatures,
    ClassificationResult,
    DocType,
    FileType,
)

logger = logging.getLogger(__name__)


# ────────────────────────────────────────────────────────────────────
#  Route outcome models
# ────────────────────────────────────────────────────────────────────


class ExtractedText(BaseModel):
    """Structured text extracted from a vector PDF."""

    full_text: str = Field("", description="All text concatenated across pages")
    page_texts: List[str] = Field(
        default_factory=list, description="Per-page text blocks"
    )
    char_count: int = Field(0, ge=0, description="Total character count")
    page_count: int = Field(0, ge=0, description="Number of pages with text")
    language_hint: Optional[str] = Field(
        None, description="Detected script hint (thai/latin/mixed)"
    )


class OCRQueueItem(BaseModel):
    """Metadata queued for the Phase-3 OCR pipeline."""

    image_path: str = Field(..., description="Path to the image/PDF to OCR")
    estimated_dpi: float = Field(0.0, ge=0.0, description="Estimated scan DPI")
    sharpness: Optional[float] = Field(None, description="Laplacian variance")
    noise_estimate: Optional[float] = Field(None, description="Immerkaer noise σ")
    contrast: Optional[float] = Field(None, description="Grayscale std-dev")
    brightness: Optional[float] = Field(None, description="Mean grayscale")
    page_count: int = Field(1, ge=1, description="Pages to OCR")
    degradation_variant: Optional[str] = Field(
        None, description="Augraphy variant if known (clean/medium/severe)"
    )
    recommended_ocr_dpi: int = Field(
        300, ge=72, description="Recommended rendering DPI for OCR pass"
    )


class RouteResult(BaseModel):
    """Output of routing a single document through a strategy.

    Exactly one of ``extracted_text`` (vector) or ``ocr_queue`` (scanned)
    will be populated, depending on the route taken.
    """

    file_path: str = Field(..., description="Absolute path to the source file")
    file_name: str = Field(..., description="Basename of the file")
    route: str = Field(..., description="Route taken: vector | scanned | mixed")
    status: str = Field(
        ..., description="Processing status: extracted | queued_for_ocr | error"
    )
    doc_type: str = Field(..., description="Original classification doc_type")
    confidence: float = Field(0.0, description="Classification confidence")
    extracted_text: Optional[ExtractedText] = Field(
        None, description="Extracted text (vector route only)"
    )
    ocr_queue: Optional[OCRQueueItem] = Field(
        None, description="OCR queue item (scanned route only)"
    )
    error: Optional[str] = Field(None, description="Error message if routing failed")
    processing_time_ms: float = Field(
        0.0, description="Time spent in the strategy (milliseconds)"
    )


# ────────────────────────────────────────────────────────────────────
#  Strategy interface
# ────────────────────────────────────────────────────────────────────


class RouteStrategy(ABC):
    """Abstract base for routing strategies.

    Subclasses implement :meth:`route` to process a single document
    and return a :class:`RouteResult`.
    """

    @abstractmethod
    def route(self, classification: ClassificationResult) -> RouteResult:
        """Process a classified document and return the routing result."""
        raise NotImplementedError

    @staticmethod
    def _detect_degradation_variant(file_name: str) -> Optional[str]:
        """Extract degradation variant from filename (clean/medium/severe)."""
        name_lower = file_name.lower()
        for variant in ("clean", "medium", "severe"):
            if variant in name_lower:
                return variant
        return None

    @staticmethod
    def _detect_language_hint(text: str) -> Optional[str]:
        """Crude script detection: Thai (U+0E00–U+0E7F) vs Latin."""
        thai_chars = sum(1 for c in text if "\u0e00" <= c <= "\u0e7f")
        latin_chars = sum(1 for c in text if c.isascii() and c.isalpha())
        total = thai_chars + latin_chars
        if total == 0:
            return None
        thai_ratio = thai_chars / total
        if thai_ratio > 0.3:
            return "thai" if thai_ratio > 0.7 else "mixed"
        return "latin"


# ────────────────────────────────────────────────────────────────────
#  Concrete strategies
# ────────────────────────────────────────────────────────────────────


class VectorRoute(RouteStrategy):
    """Direct text-extraction route for digital (vector) PDFs.

    Uses PyMuPDF to pull text from every page, returning structured
    :class:`ExtractedText`.
    """

    def route(self, classification: ClassificationResult) -> RouteResult:
        import time

        t0 = time.perf_counter()
        path = Path(classification.file_path)
        features = classification.features

        try:
            doc = fitz.open(str(path))
            page_texts: List[str] = []
            full_parts: List[str] = []

            for page in doc:
                text = page.get_text("text").strip()
                page_texts.append(text)
                if text:
                    full_parts.append(text)
            doc.close()

            full_text = "\n\n".join(full_parts)
            char_count = len(full_text)
            pages_with_text = sum(1 for t in page_texts if t)
            lang = self._detect_language_hint(full_text)

            extracted = ExtractedText(
                full_text=full_text,
                page_texts=page_texts,
                char_count=char_count,
                page_count=pages_with_text,
                language_hint=lang,
            )

            elapsed = (time.perf_counter() - t0) * 1000

            status = "extracted" if char_count > 0 else "error"
            error = None if char_count > 0 else "No text extracted from vector PDF"

            return RouteResult(
                file_path=str(path.resolve()),
                file_name=path.name,
                route="vector",
                status=status,
                doc_type=classification.doc_type.value,
                confidence=classification.confidence,
                extracted_text=extracted,
                error=error,
                processing_time_ms=round(elapsed, 2),
            )

        except Exception as exc:
            elapsed = (time.perf_counter() - t0) * 1000
            logger.error("VectorRoute failed for %s: %s", path, exc, exc_info=True)
            return RouteResult(
                file_path=str(path.resolve()),
                file_name=path.name,
                route="vector",
                status="error",
                doc_type=classification.doc_type.value,
                confidence=classification.confidence,
                error=str(exc),
                processing_time_ms=round(elapsed, 2),
            )


class ScannedRoute(RouteStrategy):
    """OCR-queue route for raster images and scanned PDFs.

    Does not perform OCR itself (that's Phase 3). Instead it packages the
    document's metadata into an :class:`OCRQueueItem` so the OCR pipeline
    knows where to find the file, what quality to expect, and what DPI to
    render at.
    """

    def route(self, classification: ClassificationResult) -> RouteResult:
        import time

        t0 = time.perf_counter()
        path = Path(classification.file_path)
        features = classification.features
        variant = self._detect_degradation_variant(path.name)

        # Determine recommended OCR DPI from estimated scan DPI
        if features.dpi_estimate >= 250:
            ocr_dpi = 300
        elif features.dpi_estimate >= 150:
            ocr_dpi = 300
        else:
            ocr_dpi = 400  # upsample low-DPI scans for better OCR

        ocr_item = OCRQueueItem(
            image_path=str(path.resolve()),
            estimated_dpi=features.dpi_estimate,
            sharpness=features.sharpness_score,
            noise_estimate=features.noise_estimate,
            contrast=features.contrast_score,
            brightness=features.brightness_score,
            page_count=features.page_count,
            degradation_variant=variant,
            recommended_ocr_dpi=ocr_dpi,
        )

        elapsed = (time.perf_counter() - t0) * 1000

        return RouteResult(
            file_path=str(path.resolve()),
            file_name=path.name,
            route="scanned",
            status="queued_for_ocr",
            doc_type=classification.doc_type.value,
            confidence=classification.confidence,
            ocr_queue=ocr_item,
            processing_time_ms=round(elapsed, 2),
        )
