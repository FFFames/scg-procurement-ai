"""
Pydantic models for the OCR pipeline.

Defines structured, validated output for every page that passes through
:class:`~ml_tools.ocr.processor.OCRProcessor`.

Architecture
------------
- ``BBox``          — axis-aligned / 4-point bounding box.
- ``TextBlock``     — one detected text region: bbox + text + confidence.
- ``OCRPageResult`` — all text blocks on a single image page + aggregate stats.
- ``OCRResult``     — per-document result (one or more pages).
- ``OCRProcessorConfig`` — tunable thresholds and model names (Pydantic-validated).

Usage
-----
>>> from ml_tools.ocr.models import TextBlock, OCRResult
>>> block = TextBlock(text="ใบกำกับภาษี", confidence=0.98, bbox=...)
"""
from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, Field, field_validator


# ────────────────────────────────────────────────────────────────────
#  Bounding box
# ────────────────────────────────────────────────────────────────────

class BBox(BaseModel):
    """Four-point bounding box (quadrilateral).

    Points are stored top-left → top-right → bottom-right → bottom-left.
    For axis-aligned boxes all four corners form a rectangle.
    """

    x1: float = Field(..., description="Top-left X")
    y1: float = Field(..., description="Top-left Y")
    x2: float = Field(..., description="Top-right X")
    y2: float = Field(..., description="Top-right Y")
    x3: float = Field(..., description="Bottom-right X")
    y3: float = Field(..., description="Bottom-right Y")
    x4: float = Field(..., description="Bottom-left X")
    y4: float = Field(..., description="Bottom-left Y")

    @property
    def width(self) -> float:
        return max(self.x1, self.x2, self.x3, self.x4) - min(
            self.x1, self.x2, self.x3, self.x4
        )

    @property
    def height(self) -> float:
        return max(self.y1, self.y2, self.y3, self.y4) - min(
            self.y1, self.y2, self.y3, self.y4
        )

    @classmethod
    def from_poly(cls, poly) -> "BBox":
        """Build from a PaddleOCR polygon — ``[[x1,y1],[x2,y2],[x3,y3],[x4,y4]]``
        or a flat ``[x1,y1,x2,y2,x3,y3,x4,y4]`` list.
        """
        if len(poly) == 4 and not isinstance(poly[0], (int, float)):
            # [[x1,y1], [x2,y2], [x3,y3], [x4,y4]]
            flat = [float(c) for p in poly for c in p]
        else:
            flat = [float(c) for c in poly]
        return cls(
            x1=flat[0], y1=flat[1], x2=flat[2], y2=flat[3],
            x3=flat[4], y3=flat[5], x4=flat[6], y4=flat[7],
        )

    def to_list(self) -> List[List[float]]:
        """Serialise to ``[[x1,y1],[x2,y2],[x3,y3],[x4,y4]]``."""
        return [
            [self.x1, self.y1], [self.x2, self.y2],
            [self.x3, self.y3], [self.x4, self.y4],
        ]


# ────────────────────────────────────────────────────────────────────
#  Text block
# ────────────────────────────────────────────────────────────────────

class TextBlock(BaseModel):
    """A single detected text region on the page."""

    text: str = Field(..., description="Recognised text string")
    confidence: float = Field(
        ..., ge=0.0, le=1.0, description="Recognition confidence (0–1)"
    )
    bbox: BBox = Field(..., description="Bounding box quadrilateral")
    block_index: int = Field(0, ge=0, description="Order index on the page")

    @field_validator("text")
    @classmethod
    def _strip_text(cls, v: str) -> str:
        return v.strip()


# ────────────────────────────────────────────────────────────────────
#  Page result
# ────────────────────────────────────────────────────────────────────

class OCRPageResult(BaseModel):
    """OCR output for a single image page."""

    page_index: int = Field(0, ge=0, description="0-based page number")
    blocks: List[TextBlock] = Field(
        default_factory=list, description="Detected text blocks in reading order"
    )
    full_text: str = Field("", description="All block texts joined by newline")
    mean_confidence: float = Field(
        0.0, ge=0.0, le=1.0, description="Mean recognition confidence"
    )
    block_count: int = Field(0, ge=0, description="Number of text blocks detected")

    def recompute(self) -> "OCRPageResult":
        """Recalculate derived fields after block list changes."""
        self.block_count = len(self.blocks)
        self.full_text = "\n".join(b.text for b in self.blocks)
        if self.blocks:
            self.mean_confidence = round(
                sum(b.confidence for b in self.blocks) / len(self.blocks), 4
            )
        else:
            self.mean_confidence = 0.0
        return self


# ────────────────────────────────────────────────────────────────────
#  Document result
# ────────────────────────────────────────────────────────────────────

class OCRResult(BaseModel):
    """Complete OCR output for one source image (one or more pages).

    For single-page PNG inputs (the common case in this pipeline) the
    ``pages`` list will contain exactly one :class:`OCRPageResult`.
    """

    source_path: str = Field(..., description="Absolute path to the source image")
    source_name: str = Field("", description="Basename of the source file")
    pages: List[OCRPageResult] = Field(
        default_factory=list, description="Per-page OCR results"
    )
    full_text: str = Field("", description="Concatenated text across all pages")
    total_blocks: int = Field(0, ge=0, description="Total text blocks across pages")
    mean_confidence: float = Field(
        0.0, ge=0.0, le=1.0, description="Mean confidence across all blocks"
    )
    processing_time_ms: float = Field(
        0.0, ge=0.0, description="Wall-clock processing time (ms)"
    )
    degradation_variant: Optional[str] = Field(
        None, description="Inherited from OCR queue (clean/medium/severe)"
    )
    error: Optional[str] = Field(
        None, description="Error message if OCR failed (null on success)"
    )

    @field_validator("source_name", mode="before")
    @classmethod
    def _default_name(cls, v, info):
        import os
        if not v and info.data.get("source_path"):
            return os.path.basename(info.data["source_path"])
        return v

    def recompute(self) -> "OCRResult":
        """Recalculate derived fields after page list changes."""
        all_blocks = [b for p in self.pages for b in p.blocks]
        self.total_blocks = len(all_blocks)
        self.full_text = "\n".join(p.full_text for p in self.pages)
        if all_blocks:
            self.mean_confidence = round(
                sum(b.confidence for b in all_blocks) / len(all_blocks), 4
            )
        else:
            self.mean_confidence = 0.0
        return self


# ────────────────────────────────────────────────────────────────────
#  Processor configuration
# ────────────────────────────────────────────────────────────────────

class OCRProcessorConfig(BaseModel):
    """Tunable configuration for :class:`OCRProcessor`.

    Defaults are tuned for 16 GB macOS (CPU-only) running PaddleOCR 3.x
    with the lightweight mobile models to avoid OOM.
    """

    # Model selection
    lang: str = Field("th", description="Primary OCR language code")
    text_detection_model: str = Field(
        "PP-OCRv5_mobile_det",
        description="Detection model name (mobile = lighter, avoids OOM on 16 GB)",
    )
    text_recognition_model: str = Field(
        "th_PP-OCRv5_mobile_rec",
        description="Recognition model name (Thai PP-OCRv5 mobile)",
    )

    # Preprocessing toggles (disabled to save memory)
    use_doc_orientation_classify: bool = Field(
        False, description="Enable document orientation classification"
    )
    use_doc_unwarping: bool = Field(
        False, description="Enable document unwarping (memory-heavy)"
    )
    use_textline_orientation: bool = Field(
        False, description="Enable textline orientation classification"
    )

    # Detection parameters
    text_det_limit_side_len: int = Field(
        960, ge=320, description="Detection input image side length limit"
    )
    text_det_thresh: float = Field(
        0.3, ge=0.0, le=1.0, description="Detection pixel confidence threshold"
    )
    text_det_box_thresh: float = Field(
        0.6, ge=0.0, le=1.0, description="Detection box confidence threshold"
    )
    text_det_unclip_ratio: float = Field(
        1.5, ge=0.5, description="Detection unclip ratio (expand boxes)"
    )
    text_rec_score_thresh: float = Field(
        0.5, ge=0.0, le=1.0,
        description="Minimum recognition confidence to keep a block",
    )

    # Batch processing
    num_workers: int = Field(
        2, ge=1, le=8,
        description="Number of parallel OCR worker processes",
    )

    @field_validator("num_workers")
    @classmethod
    def _check_workers(cls, v: int) -> int:
        import multiprocessing
        cpu = multiprocessing.cpu_count()
        return min(v, cpu)
