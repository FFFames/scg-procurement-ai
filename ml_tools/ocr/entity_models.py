"""
Pydantic models for entity extraction and document post-processing.

Sits on top of :mod:`ml_tools.ocr.models` and :mod:`ml_tools.ocr.table_models`.
Defines the typed contract for every document that passes through the
:class:`~ml_tools.ocr.entity_extractor.EntityExtractor` pipeline.

Architecture
------------
- ``ExtractedEntity``  — a single key-value extraction with provenance metadata.
- ``LineItem``         — one structured procurement line (sku/name/qty/price/total).
- ``ProcessedDocument``— top-level result: all entities + line items + validation.
- ``BatchStats``       — aggregate accuracy / coverage statistics for a batch run.

The ``field_name`` values mirror the ground-truth label schema
(seller_name, seller_tax_id, doc_date, grand_total, vat_amount, ...)
so evaluation code can compare apples-to-apples.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator, model_validator


# ────────────────────────────────────────────────────────────────────
#  Single extracted entity
# ────────────────────────────────────────────────────────────────────

class ExtractedEntity(BaseModel):
    """One extracted key-value pair with provenance and confidence.

    ``value`` is the post-processed, typed value (string for text fields,
    float for numeric fields, dict for structured data).  ``raw_text`` is
    the original OCR text the value was derived from, before normalisation.
    """

    field_name: str = Field(
        ..., description="Semantic name, e.g. tax_id, grand_total, company_name"
    )
    value: Any = Field(None, description="Typed, normalised value")
    raw_text: str = Field("", description="Original OCR text before normalisation")
    confidence: float = Field(
        0.0, ge=0.0, le=1.0, description="Extraction confidence (0-1)"
    )
    extraction_method: str = Field(
        "regex", description="How extracted: regex|heuristic|table|keyword"
    )
    source_block_index: Optional[int] = Field(
        None, description="Index of the OCR block this entity came from"
    )

    @field_validator("raw_text")
    @classmethod
    def _strip_raw(cls, v: str) -> str:
        return v.strip() if v else ""

    @property
    def is_numeric(self) -> bool:
        return isinstance(self.value, (int, float))

    @property
    def is_empty(self) -> bool:
        if self.value is None:
            return True
        if isinstance(self.value, str):
            return self.value.strip() == ""
        return False


# ────────────────────────────────────────────────────────────────────
#  Line item (table row → structured)
# ────────────────────────────────────────────────────────────────────

class LineItem(BaseModel):
    """One procurement line item extracted from a table row.

    Each field carries its OCR confidence (``None`` if cell was missing).
    Numeric fields (quantity, unit_price, total) are parsed to float when
    the raw text is parseable.
    """

    sku: Optional[str] = Field(None, description="Product code, e.g. SKU-33098")
    name: Optional[str] = Field(None, description="Product description (Thai)")
    quantity: Optional[float] = Field(None, description="Quantity ordered")
    unit: Optional[str] = Field(None, description="Unit of measure (Thai)")
    unit_price: Optional[float] = Field(None, description="Price per unit (THB)")
    total: Optional[float] = Field(None, description="Line total (THB)")

    # Per-field OCR confidence
    sku_confidence: Optional[float] = Field(None)
    name_confidence: Optional[float] = Field(None)
    quantity_confidence: Optional[float] = Field(None)
    unit_confidence: Optional[float] = Field(None)
    unit_price_confidence: Optional[float] = Field(None)
    total_confidence: Optional[float] = Field(None)

    row_index: int = Field(0, ge=0, description="Row index in the source table")

    @property
    def has_data(self) -> bool:
        """True if at least one field is non-None."""
        return any(
            getattr(self, f) is not None
            for f in ("sku", "name", "quantity", "unit", "unit_price", "total")
        )

    @property
    def mean_confidence(self) -> float:
        """Average confidence across fields that have values."""
        confs = [
            c for c in (
                self.sku_confidence, self.name_confidence,
                self.quantity_confidence, self.unit_confidence,
                self.unit_price_confidence, self.total_confidence,
            )
            if c is not None
        ]
        return round(sum(confs) / len(confs), 4) if confs else 0.0

    @model_validator(mode="after")
    def _check_line_total(self) -> "LineItem":
        """Soft-check: quantity × unit_price ≈ total (within 1%)."""
        if (
            self.quantity is not None
            and self.unit_price is not None
            and self.total is not None
            and self.quantity > 0
        ):
            expected = self.quantity * self.unit_price
            if abs(expected - self.total) / max(abs(expected), 1.0) > 0.01:
                # Mark with a flag rather than rejecting — OCR may have errors
                self._line_total_mismatch = True
            else:
                self._line_total_mismatch = False
        return self


# ────────────────────────────────────────────────────────────────────
#  Document-level validation result
# ────────────────────────────────────────────────────────────────────

class ValidationIssue(BaseModel):
    """A single cross-check failure or warning."""

    severity: str = Field("warning", description="error|warning|info")
    check_name: str = Field(..., description="Name of the validation check")
    message: str = Field("", description="Human-readable description")
    expected: Any = Field(None)
    actual: Any = Field(None)


# ────────────────────────────────────────────────────────────────────
#  Processed document — top-level result
# ────────────────────────────────────────────────────────────────────

class ProcessedDocument(BaseModel):
    """Complete entity-extraction output for one document.

    Combines non-table entities (from OCR text) with structured line items
    (from table results) and cross-validates financial totals.
    """

    source_name: str = Field(..., description="OCR source filename")
    doc_id: str = Field("", description="Derived doc id, e.g. DOC-00001")
    degradation_variant: Optional[str] = Field(None, description="clean|medium|severe")

    # Core entities
    company_name: Optional[ExtractedEntity] = Field(None)
    tax_id: Optional[ExtractedEntity] = Field(None)
    doc_type: Optional[ExtractedEntity] = Field(None)
    doc_number: Optional[ExtractedEntity] = Field(None)
    document_date: Optional[ExtractedEntity] = Field(None)
    due_date: Optional[ExtractedEntity] = Field(None)
    buyer_name: Optional[ExtractedEntity] = Field(None)
    buyer_tax_id: Optional[ExtractedEntity] = Field(None)
    subtotal: Optional[ExtractedEntity] = Field(None)
    vat_amount: Optional[ExtractedEntity] = Field(None)
    vat_rate: Optional[ExtractedEntity] = Field(None)
    grand_total: Optional[ExtractedEntity] = Field(None)

    # Line items from table extraction
    line_items: List[LineItem] = Field(default_factory=list)

    # Metadata
    ocr_mean_confidence: float = Field(0.0, ge=0.0, le=1.0)
    processing_time_ms: float = Field(0.0, ge=0.0)
    text_processed: bool = Field(False, description="Whether Thai post-processing was applied")

    # Validation
    validation_issues: List[ValidationIssue] = Field(default_factory=list)
    is_valid: bool = Field(True, description="True if no error-severity issues")

    error: Optional[str] = Field(None)

    # ── convenience accessors ────────────────────────────────────

    @property
    def entity_count(self) -> int:
        """Count of non-None entity fields."""
        return sum(
            1 for v in [
                self.company_name, self.tax_id, self.doc_type,
                self.doc_number, self.document_date, self.due_date,
                self.buyer_name, self.buyer_tax_id,
                self.subtotal, self.vat_amount, self.vat_rate,
                self.grand_total,
            ]
            if v is not None and not v.is_empty
        )

    def get_entity(self, field_name: str) -> Optional[ExtractedEntity]:
        """Get an entity by field name."""
        return getattr(self, field_name, None)

    def get_value(self, field_name: str, default=None) -> Any:
        """Get the typed value of an entity by field name."""
        ent = self.get_entity(field_name)
        if ent is None:
            return default
        return ent.value

    @model_validator(mode="after")
    def _aggregate_validation(self) -> "ProcessedDocument":
        """Update ``is_valid`` based on issue severities."""
        self.is_valid = not any(
            issue.severity == "error" for issue in self.validation_issues
        )
        return self


# ────────────────────────────────────────────────────────────────────
#  Batch statistics
# ────────────────────────────────────────────────────────────────────

class BatchStats(BaseModel):
    """Aggregate accuracy and coverage for a batch extraction run."""

    total_files: int = Field(0)
    processed: int = Field(0)
    errors: int = Field(0)

    # Per-variant breakdown
    by_variant: Dict[str, Dict[str, Any]] = Field(default_factory=dict)

    # Per-field accuracy (when ground truth is available)
    field_accuracy: Dict[str, float] = Field(default_factory=dict)
    field_coverage: Dict[str, float] = Field(default_factory=dict)

    # Numeric accuracy (within tolerance)
    numeric_accuracy: Dict[str, float] = Field(default_factory=dict)

    # Line item stats
    line_item_count_match: float = Field(0.0, ge=0.0, le=1.0)
    line_item_field_accuracy: Dict[str, float] = Field(default_factory=dict)

    elapsed_seconds: float = Field(0.0)

    @property
    def success_rate(self) -> float:
        if self.total_files == 0:
            return 0.0
        return round(self.processed / self.total_files, 4)
