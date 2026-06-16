"""
Document Type Classifier
========================
Classifies documents as **scanned** (image-based, requires OCR),
**vector** (digital, text directly extractable), or **mixed**
(contains both extractable text and large raster images).

Architecture
------------
- ``ClassificationFeatures``  — Pydantic model with quantitative features.
- ``ClassificationResult``    — Pydantic model: doc_type + confidence + reasoning.
- ``ClassifierConfig``        — tunable thresholds (Pydantic-validated).
- ``PDFFeatureExtractor``     — PyMuPDF-based feature extraction for PDFs.
- ``ImageFeatureExtractor``   — OpenCV/Pillow-based extraction + quality for images.
- ``DocumentClassifier``      — composable orchestrator (strategy pattern).

Usage
-----
>>> from ml_tools.routing import DocumentClassifier
>>> clf = DocumentClassifier()
>>> result = clf.classify("path/to/doc.pdf")
>>> result.doc_type          # DocType.VECTOR
>>> result.confidence        # 0.98
"""
from __future__ import annotations

import logging
import math
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import fitz  # PyMuPDF
import numpy as np
from PIL import Image
from pydantic import BaseModel, Field, field_validator

logger = logging.getLogger(__name__)

# ────────────────────────────────────────────────────────────────────
#  Enums
# ────────────────────────────────────────────────────────────────────


class DocType(str, Enum):
    """Document classification outcome."""

    SCANNED = "scanned"
    VECTOR = "vector"
    MIXED = "mixed"


class FileType(str, Enum):
    """Supported input file types."""

    PDF = "pdf"
    PNG = "png"
    JPG = "jpg"
    JPEG = "jpeg"
    TIFF = "tiff"
    TIF = "tif"
    BMP = "bmp"
    UNKNOWN = "unknown"


# ────────────────────────────────────────────────────────────────────
#  Pydantic Models
# ────────────────────────────────────────────────────────────────────


class ClassificationFeatures(BaseModel):
    """Quantitative features extracted from a single document."""

    # ── Text ──
    text_length: int = Field(
        0, ge=0, description="Total extractable text characters across all pages"
    )
    text_density: float = Field(
        0.0,
        ge=0.0,
        description="Chars per 10 000 sq-pt of page area (higher = text-rich)",
    )

    # ── Images ──
    image_count: int = Field(0, ge=0, description="Number of embedded raster images")
    image_coverage_ratio: float = Field(
        0.0,
        ge=0.0,
        le=1.0,
        description="Fraction of total page area covered by raster images",
    )

    # ── Vector content ──
    vector_content_ratio: float = Field(
        0.0,
        ge=0.0,
        le=1.0,
        description="Fraction of content indicators that are vector (text/drawings)",
    )
    drawing_count: int = Field(
        0, ge=0, description="Number of vector drawing operations (lines, fills…)"
    )

    # ── Resolution ──
    dpi_estimate: float = Field(
        0.0, ge=0.0, description="Estimated scanning/rendering resolution in DPI"
    )

    # ── Structure ──
    page_count: int = Field(1, ge=1, description="Number of pages")
    font_count: int = Field(0, ge=0, description="Number of distinct embedded fonts")
    has_fonts: bool = Field(False, description="True if at least one font is embedded")
    is_raster_file: bool = Field(
        False, description="True if the input is a raw image file (PNG/JPG…)"
    )

    # ── Quality metrics (populated for scanned / raster documents) ──
    sharpness_score: Optional[float] = Field(
        None, description="Laplacian variance (higher = sharper edges)"
    )
    noise_estimate: Optional[float] = Field(
        None, description="Immerkaer noise estimate (higher = noisier)"
    )
    contrast_score: Optional[float] = Field(
        None, description="Std-dev of grayscale intensities (0-255)"
    )
    brightness_score: Optional[float] = Field(
        None, description="Mean grayscale intensity (0-255)"
    )


class ClassificationResult(BaseModel):
    """Complete classification output for one document."""

    file_path: str = Field(..., description="Absolute path to the source file")
    file_name: str = Field(..., description="Basename of the file")
    file_type: FileType = Field(..., description="Detected file type")
    doc_type: DocType = Field(..., description="Classification outcome")
    confidence: float = Field(
        ..., ge=0.0, le=1.0, description="Classification confidence"
    )
    features: ClassificationFeatures = Field(
        ..., description="Extracted quantitative features"
    )
    reasoning: List[str] = Field(
        default_factory=list, description="Human-readable justification steps"
    )
    error: Optional[str] = Field(None, description="Error message if classification failed")


class ClassifierConfig(BaseModel):
    """Tunable thresholds for the document classifier."""

    # ── Vector detection ──
    min_text_chars: int = Field(
        50, ge=1, description="Min extractable chars to count as 'has text'"
    )
    min_text_density: float = Field(
        0.1, ge=0.0, description="Min chars per 10 k sq-pt for confident vector"
    )
    max_image_coverage_for_vector: float = Field(
        0.05,
        ge=0.0,
        le=1.0,
        description="Max image-coverage ratio for a pure-vector classification",
    )

    # ── Scanned detection (within PDFs) ──
    scanned_image_coverage: float = Field(
        0.5,
        ge=0.0,
        le=1.0,
        description="Min image coverage for a text-less PDF to be 'scanned'",
    )

    # ── Confidence presets ──
    raster_confidence: float = Field(
        0.97, ge=0.0, le=1.0, description="Confidence for raster image files"
    )
    pure_vector_confidence: float = Field(
        0.98, ge=0.0, le=1.0, description="Confidence ceiling for pure-vector PDFs"
    )
    scanned_pdf_confidence: float = Field(
        0.93, ge=0.0, le=1.0, description="Confidence for scanned PDFs (image-only)"
    )
    mixed_confidence: float = Field(
        0.85, ge=0.0, le=1.0, description="Confidence for mixed documents"
    )

    # ── DPI estimation ──
    a4_width_in: float = Field(8.27, description="A4 width in inches (210 mm)")
    a4_height_in: float = Field(11.69, description="A4 height in inches (297 mm)")

    # ── File extensions ──
    pdf_extensions: Tuple[str, ...] = (".pdf",)
    image_extensions: Tuple[str, ...] = (
        ".png",
        ".jpg",
        ".jpeg",
        ".tiff",
        ".tif",
        ".bmp",
    )

    @field_validator("max_image_coverage_for_vector")
    @classmethod
    def _check_coverage(cls, v: float) -> float:
        if v > 0.5:
            raise ValueError(
                "max_image_coverage_for_vector should be <= 0.5; "
                "higher values blur the vector/scanned boundary"
            )
        return v


# ────────────────────────────────────────────────────────────────────
#  Feature Extractors (Strategy pattern)
# ────────────────────────────────────────────────────────────────────


class FeatureExtractor:
    """Abstract base for feature-extraction strategies."""

    def extract(self, path: Path) -> ClassificationFeatures:  # pragma: no cover
        raise NotImplementedError


class PDFFeatureExtractor(FeatureExtractor):
    """Extract structural features from PDFs via PyMuPDF."""

    def __init__(self, config: ClassifierConfig) -> None:
        self.config = config

    def extract(self, path: Path) -> ClassificationFeatures:
        doc = fitz.open(str(path))
        page_count = len(doc)

        total_text = 0
        total_page_area = 0.0
        total_image_area = 0.0
        image_count = 0
        drawing_count = 0
        font_set: set[str] = set()
        max_image_dpi = 0.0

        for page in doc:
            # ── Text ──
            text = page.get_text("text").strip()
            total_text += len(text)

            # ── Page geometry ──
            page_area = page.rect.width * page.rect.height
            total_page_area += page_area

            # ── Images: coverage + DPI ──
            try:
                img_infos = page.get_image_info(hashes=False)
            except Exception:
                img_infos = []

            for info in img_infos:
                image_count += 1
                bbox = info.get("bbox")
                if bbox:
                    r = fitz.Rect(bbox)
                    total_image_area += abs(r.width * r.height)
                # DPI estimate from pixel dims vs display size
                px_w = info.get("width", 0)
                px_h = info.get("height", 0)
                if bbox and px_w and px_w > 0:
                    r = fitz.Rect(bbox)
                    w_in = r.width / 72.0
                    if w_in > 0:
                        dpi_w = px_w / w_in
                        max_image_dpi = max(max_image_dpi, dpi_w)
                if bbox and px_h and px_h > 0:
                    r = fitz.Rect(bbox)
                    h_in = r.height / 72.0
                    if h_in > 0:
                        dpi_h = px_h / h_in
                        max_image_dpi = max(max_image_dpi, dpi_h)

            # ── Vector drawings ──
            drawing_count += len(page.get_drawings())

            # ── Fonts ──
            for f in page.get_fonts(full=True):
                font_set.add(f[3])

        doc.close()

        # ── Derived metrics ──
        text_density = (
            total_text / total_page_area * 10_000 if total_page_area > 0 else 0.0
        )
        image_coverage = (
            min(1.0, total_image_area / total_page_area)
            if total_page_area > 0
            else 0.0
        )

        # vector_content_ratio: how much of the content is vector vs raster
        content_indicators = 0
        if total_text > 0:
            content_indicators += 1
        if drawing_count > 0:
            content_indicators += 1
        if image_count > 0:
            content_indicators += 1
        vector_indicators = (1 if total_text > 0 else 0) + (
            1 if drawing_count > 0 else 0
        )
        vector_ratio = (
            vector_indicators / content_indicators if content_indicators > 0 else 0.0
        )

        dpi_estimate = max_image_dpi if max_image_dpi > 0 else 72.0

        return ClassificationFeatures(
            text_length=total_text,
            text_density=round(text_density, 4),
            image_count=image_count,
            image_coverage_ratio=round(image_coverage, 4),
            vector_content_ratio=round(vector_ratio, 4),
            drawing_count=drawing_count,
            dpi_estimate=round(dpi_estimate, 1),
            page_count=page_count,
            font_count=len(font_set),
            has_fonts=len(font_set) > 0,
            is_raster_file=False,
        )


class ImageFeatureExtractor(FeatureExtractor):
    """Extract features and quality metrics from raster images (OpenCV)."""

    def __init__(self, config: ClassifierConfig) -> None:
        self.config = config

    def extract(self, path: Path) -> ClassificationFeatures:
        img = cv2.imread(str(path), cv2.IMREAD_COLOR)
        if img is None:
            raise ValueError(f"OpenCV cannot read image: {path}")

        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        h, w = gray.shape

        # ── DPI estimate ──
        dpi = self._estimate_dpi(path, w, h)

        # ── Quality metrics ──
        sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        contrast = float(gray.std())
        brightness = float(gray.mean())
        noise = self._estimate_noise(gray)

        return ClassificationFeatures(
            text_length=0,
            text_density=0.0,
            image_count=1,
            image_coverage_ratio=1.0,
            vector_content_ratio=0.0,
            drawing_count=0,
            dpi_estimate=round(dpi, 1),
            page_count=1,
            font_count=0,
            has_fonts=False,
            is_raster_file=True,
            sharpness_score=round(sharpness, 2),
            noise_estimate=round(noise, 4),
            contrast_score=round(contrast, 2),
            brightness_score=round(brightness, 2),
        )

    # ── DPI estimation ──
    def _estimate_dpi(self, path: Path, w: int, h: int) -> float:
        # 1. Try embedded DPI metadata
        try:
            with Image.open(str(path)) as pil:
                dpi = pil.info.get("dpi")
                if dpi and dpi[0] and dpi[0] > 0:
                    return float(dpi[0])
        except Exception:
            pass

        # 2. Estimate from A4 dimensions using aspect ratio
        aspect = w / h if h > 0 else 1.0
        if 0.65 < aspect < 0.76:  # A4 portrait
            return w / self.config.a4_width_in
        elif 1.30 < aspect < 1.50:  # A4 landscape
            return w / self.config.a4_height_in
        # Fallback: assume A4 portrait width
        return w / self.config.a4_width_in

    # ── Immerkaer fast noise estimation ──
    @staticmethod
    def _estimate_noise(gray: np.ndarray) -> float:
        kernel = np.array(
            [[1, -2, 1], [-2, 4, -2], [1, -2, 1]], dtype=np.float64
        )
        filtered = cv2.filter2D(gray.astype(np.float64), -1, kernel)
        h, w = gray.shape
        denominator = 6.0 * max(1, (h - 2)) * max(1, (w - 2))
        sigma = (
            float(np.sum(np.abs(filtered)))
            * math.sqrt(0.5 * math.pi)
            / denominator
        )
        return sigma


# ────────────────────────────────────────────────────────────────────
#  Document Classifier (orchestrator)
# ────────────────────────────────────────────────────────────────────

# Extension → FileType lookup
_EXT_MAP: Dict[str, FileType] = {
    ".pdf": FileType.PDF,
    ".png": FileType.PNG,
    ".jpg": FileType.JPG,
    ".jpeg": FileType.JPEG,
    ".tiff": FileType.TIFF,
    ".tif": FileType.TIF,
    ".bmp": FileType.BMP,
}


class DocumentClassifier:
    """Composable document-type classifier.

    Routes each file to the appropriate feature extractor (PDF or image)
    and applies threshold-based classification logic.

    Parameters
    ----------
    config : ClassifierConfig, optional
        Tunable thresholds.  Defaults are sensible for A4 procurement docs.
    """

    def __init__(self, config: Optional[ClassifierConfig] = None) -> None:
        self.config = config or ClassifierConfig()
        self._pdf_extractor = PDFFeatureExtractor(self.config)
        self._img_extractor = ImageFeatureExtractor(self.config)

    # ── Public API ──

    def classify(self, path: str | Path) -> ClassificationResult:
        """Classify a single document file.

        Returns a :class:`ClassificationResult` — never raises
        (errors are captured in ``result.error``).
        """
        p = Path(path)
        file_type = self._detect_file_type(p)

        try:
            if file_type == FileType.PDF:
                features = self._pdf_extractor.extract(p)
                return self._classify_pdf(p, features, file_type)
            elif file_type in (
                FileType.PNG,
                FileType.JPG,
                FileType.JPEG,
                FileType.TIFF,
                FileType.TIF,
                FileType.BMP,
            ):
                features = self._img_extractor.extract(p)
                return self._classify_image(p, features, file_type)
            else:
                return ClassificationResult(
                    file_path=str(p.resolve()),
                    file_name=p.name,
                    file_type=FileType.UNKNOWN,
                    doc_type=DocType.MIXED,
                    confidence=0.0,
                    features=ClassificationFeatures(),
                    reasoning=[f"Unsupported file extension: {p.suffix}"],
                    error="unsupported_file_type",
                )
        except Exception as exc:
            logger.error("Classification error for %s: %s", p, exc, exc_info=True)
            return ClassificationResult(
                file_path=str(p.resolve()),
                file_name=p.name,
                file_type=file_type,
                doc_type=DocType.MIXED,
                confidence=0.0,
                features=ClassificationFeatures(),
                reasoning=[f"Exception during classification: {exc}"],
                error=str(exc),
            )

    def classify_batch(
        self, paths: List[str | Path]
    ) -> List[ClassificationResult]:
        """Classify a list of files sequentially."""
        return [self.classify(p) for p in paths]

    # ── PDF classification ──

    def _classify_pdf(
        self, path: Path, f: ClassificationFeatures, ft: FileType
    ) -> ClassificationResult:
        cfg = self.config
        reasoning: List[str] = []

        has_text = f.text_length >= cfg.min_text_chars
        has_significant_images = (
            f.image_coverage_ratio > cfg.max_image_coverage_for_vector
        )

        if has_text and not has_significant_images:
            # ── VECTOR ──
            doc_type = DocType.VECTOR
            text_factor = min(1.0, f.text_length / 500.0)
            image_factor = max(0.0, 1.0 - f.image_coverage_ratio * 10.0)
            font_factor = 1.0 if f.has_fonts else 0.5
            confidence = (
                0.60
                + 0.20 * text_factor
                + 0.10 * image_factor
                + 0.10 * font_factor
            )
            confidence = min(cfg.pure_vector_confidence, confidence)

            reasoning.extend(
                [
                    f"Extractable text: {f.text_length:,} chars "
                    f"(density {f.text_density:.2f}/10 k sq-pt)",
                    f"Image coverage: {f.image_coverage_ratio:.1%} "
                    f"({f.image_count} images)",
                    f"Vector drawings: {f.drawing_count}",
                    f"Embedded fonts: {f.font_count}",
                    "→ Classified as VECTOR (digital, text directly extractable)",
                ]
            )

        elif not has_text and f.image_count > 0:
            # ── SCANNED PDF ──
            doc_type = DocType.SCANNED
            coverage_factor = min(1.0, f.image_coverage_ratio / 0.8)
            confidence = (
                cfg.scanned_pdf_confidence * (0.7 + 0.3 * coverage_factor)
            )
            reasoning.extend(
                [
                    f"No extractable text across {f.page_count} page(s)",
                    f"{f.image_count} embedded image(s) "
                    f"covering {f.image_coverage_ratio:.1%} of page area",
                    f"Estimated DPI: {f.dpi_estimate:.0f}",
                    "→ Classified as SCANNED (image-based PDF, requires OCR)",
                ]
            )

        elif has_text and has_significant_images:
            # ── MIXED ──
            doc_type = DocType.MIXED
            confidence = cfg.mixed_confidence
            reasoning.extend(
                [
                    f"Text present: {f.text_length:,} chars",
                    f"Image coverage: {f.image_coverage_ratio:.1%} "
                    f"({f.image_count} images)",
                    "→ Classified as MIXED (both text and significant images)",
                ]
            )

        else:
            # ── EMPTY / UNUSUAL ──
            doc_type = DocType.MIXED
            confidence = 0.5
            reasoning.extend(
                [
                    f"No text and no images detected in {f.page_count} page(s)",
                    "→ Classified as MIXED (unusual / empty document)",
                ]
            )

        return ClassificationResult(
            file_path=str(path.resolve()),
            file_name=path.name,
            file_type=ft,
            doc_type=doc_type,
            confidence=round(confidence, 4),
            features=f,
            reasoning=reasoning,
        )

    # ── Image classification ──

    def _classify_image(
        self, path: Path, f: ClassificationFeatures, ft: FileType
    ) -> ClassificationResult:
        reasoning: List[str] = [
            f"Raster image file ({f.dpi_estimate:.0f} DPI estimated)",
            "Auto-classified as SCANNED (requires OCR)",
        ]

        # Quality annotations
        if f.sharpness_score is not None:
            if f.sharpness_score < 100:
                reasoning.append(
                    f"⚠ Low sharpness ({f.sharpness_score:.0f}) — heavy blur"
                )
            elif f.sharpness_score < 500:
                reasoning.append(f"Moderate sharpness ({f.sharpness_score:.0f})")
            else:
                reasoning.append(f"Good sharpness ({f.sharpness_score:.0f})")

        if f.noise_estimate is not None and f.noise_estimate > 5.0:
            reasoning.append(f"⚠ Elevated noise ({f.noise_estimate:.1f})")

        if f.contrast_score is not None and f.contrast_score < 30:
            reasoning.append(f"⚠ Low contrast ({f.contrast_score:.1f})")

        confidence = self.config.raster_confidence

        return ClassificationResult(
            file_path=str(path.resolve()),
            file_name=path.name,
            file_type=ft,
            doc_type=DocType.SCANNED,
            confidence=confidence,
            features=f,
            reasoning=reasoning,
        )

    # ── Helpers ──

    @staticmethod
    def _detect_file_type(path: Path) -> FileType:
        return _EXT_MAP.get(path.suffix.lower(), FileType.UNKNOWN)
