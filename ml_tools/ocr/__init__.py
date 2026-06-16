"""
OCR Pipeline
============
Thai-text OCR for degraded procurement document images using PaddleOCR 3.x.

Modules
-------
- models:         BBox, TextBlock, OCRPageResult, OCRResult, OCRProcessorConfig
- processor:      OCRProcessor class + multiprocessing workers
- table_models:   TableCell, TableRow, TableColumn, ExtractedTable, TableExtractionResult
- table_detector:  TableDetector + TableDetectorConfig
- text_processor:  ThaiTextProcessor (Thai char normalisation + spell correction)
- entity_models:   ExtractedEntity, LineItem, ProcessedDocument, BatchStats
- entity_extractor: EntityExtractor (regex + heuristics for procurement entities)

Quick start
-----------
>>> from ml_tools.ocr import OCRProcessor
>>> proc = OCRProcessor()
>>> result = proc.process("data/synthetic/degraded/images/DOC-00001_clean.png")
>>> print(result.full_text[:60])
>>> print(f"blocks={result.total_blocks} conf={result.mean_confidence:.3f}")

>>> from ml_tools.ocr import TableDetector
>>> det = TableDetector()
>>> tres = det.detect_file("data/ocr_results/DOC-00001_clean.json")
>>> items = tres.primary_table.to_items()

>>> from ml_tools.ocr import EntityExtractor
>>> ext = EntityExtractor()
>>> doc = ext.extract("data/ocr_results/DOC-00001_clean.json")
>>> print(doc.get_value("tax_id"), doc.get_value("grand_total"))
"""

from .models import (
    BBox,
    OCRPageResult,
    OCRProcessorConfig,
    OCRResult,
    TextBlock,
)
from .processor import (
    OCRProcessor,
    _pool_init,
    _pool_process,
)
from .table_models import (
    ITEM_FIELDS,
    ExtractedTable,
    TableCell,
    TableColumn,
    TableRow,
    TableExtractionResult,
)
from .table_detector import (
    HEADER_ROLES,
    TableDetector,
    TableDetectorConfig,
)
from .text_processor import (
    DOC_TYPE_KEYWORDS,
    FINANCE_KEYWORDS,
    ThaiTextProcessor,
)
from .entity_models import (
    BatchStats,
    ExtractedEntity,
    LineItem,
    ProcessedDocument,
    ValidationIssue,
)
from .entity_extractor import EntityExtractor

__version__ = "1.2.0"
__all__ = [
    # Models
    "BBox",
    "TextBlock",
    "OCRPageResult",
    "OCRResult",
    "OCRProcessorConfig",
    # Processor
    "OCRProcessor",
    # Multiprocessing workers
    "_pool_init",
    "_pool_process",
    # Table detection
    "TableCell",
    "TableRow",
    "TableColumn",
    "ExtractedTable",
    "TableExtractionResult",
    "ITEM_FIELDS",
    "TableDetector",
    "TableDetectorConfig",
    "HEADER_ROLES",
    # Text processing
    "ThaiTextProcessor",
    "DOC_TYPE_KEYWORDS",
    "FINANCE_KEYWORDS",
    # Entity extraction
    "ExtractedEntity",
    "LineItem",
    "ProcessedDocument",
    "ValidationIssue",
    "BatchStats",
    "EntityExtractor",
]
