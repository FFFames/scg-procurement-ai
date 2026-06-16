"""
Document Routing
================
Document-type classification and ingestion routing for the SCG Procurement AI pipeline.

Modules
-------
- classifier: DocumentClassifier + Pydantic models for feature/result/config
- strategies: RouteStrategy interface + VectorRoute + ScannedRoute
- router: IngestionRouter + RouterOrchestrator + manifest models

Quick start
-----------
>>> from ml_tools.routing import IngestionRouter
>>> router = IngestionRouter()
>>> result = router.route("invoice.pdf")
>>> print(result.route, result.status)
"""

from .classifier import (
    # Enums
    DocType,
    FileType,
    # Models
    ClassificationFeatures,
    ClassificationResult,
    ClassifierConfig,
    # Extractors
    FeatureExtractor,
    PDFFeatureExtractor,
    ImageFeatureExtractor,
    # Main class
    DocumentClassifier,
)
from .strategies import (
    ExtractedText,
    OCRQueueItem,
    RouteResult,
    RouteStrategy,
    ScannedRoute,
    VectorRoute,
)
from .router import (
    IngestionManifest,
    IngestionRouter,
    RouterConfig,
    RouterOrchestrator,
)

__version__ = "2.0.0"
__all__ = [
    # Classifier
    "DocType",
    "FileType",
    "ClassificationFeatures",
    "ClassificationResult",
    "ClassifierConfig",
    "FeatureExtractor",
    "PDFFeatureExtractor",
    "ImageFeatureExtractor",
    "DocumentClassifier",
    # Strategies
    "ExtractedText",
    "OCRQueueItem",
    "RouteResult",
    "RouteStrategy",
    "ScannedRoute",
    "VectorRoute",
    # Router
    "IngestionManifest",
    "IngestionRouter",
    "RouterConfig",
    "RouterOrchestrator",
]
