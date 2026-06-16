"""
Synthetic Thai Document Generator
==================================
Generate realistic Thai procurement / tax-invoice documents (PDF)
with structured JSON ground-truth labels.

Modules
-------
- models:         Pydantic schema for documents, line items, labels
- fonts:          Font registry (Sarabun / Noto Sans Thai)
- data_providers: Thai-localised Faker content
- pdf_builder:    fpdf2-based PDF rendering
- generator:      Orchestrator that produces N documents + labels + log
- degradation:    Image degradation pipeline (OpenCV + Augraphy)
"""

from .models import LineItem, ProcurementDocument, DocumentLabel
from .generator import SyntheticDocumentGenerator

# Degradation pipeline (Phase 1.2)
from .degradation import (
    DegradationConfig,
    GaussianNoiseConfig,
    MotionBlurConfig,
    PerspectiveWarpConfig,
    InkBleedConfig,
    PaperTextureConfig,
    FoldLinesConfig,
    VariantConfig,
    VariantType,
    VariantFactory,
    BaseDegradation,
    GaussianNoiseDegradation,
    MotionBlurDegradation,
    PerspectiveWarpDegradation,
    InkBleedDegradation,
    PaperTextureDegradation,
    FoldLinesDegradation,
    DegradationPipeline,
    PDFRasterizer,
    DegradationOrchestrator,
)

__version__ = "1.1.0"
__all__ = [
    # Phase 1.1
    "LineItem",
    "ProcurementDocument",
    "DocumentLabel",
    "SyntheticDocumentGenerator",
    # Phase 1.2 — degradation
    "DegradationConfig",
    "GaussianNoiseConfig",
    "MotionBlurConfig",
    "PerspectiveWarpConfig",
    "InkBleedConfig",
    "PaperTextureConfig",
    "FoldLinesConfig",
    "VariantConfig",
    "VariantType",
    "VariantFactory",
    "BaseDegradation",
    "GaussianNoiseDegradation",
    "MotionBlurDegradation",
    "PerspectiveWarpDegradation",
    "InkBleedDegradation",
    "PaperTextureDegradation",
    "FoldLinesDegradation",
    "DegradationPipeline",
    "PDFRasterizer",
    "DegradationOrchestrator",
]
