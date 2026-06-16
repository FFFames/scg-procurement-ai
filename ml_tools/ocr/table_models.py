"""
Pydantic models for tabular structure detection.

Sits on top of :mod:`ml_tools.ocr.models` (re-uses :class:`BBox`).  Every
table that :class:`~ml_tools.ocr.table_detector.TableDetector` emits is
expressed with these validated models so downstream consumers (field parser,
Thai spelling corrector, reconciliation) get a stable, typed contract.

Architecture
------------
- ``TableCell``              — one grid cell: (row, col) coords + text + bbox.
- ``TableRow``               — ordered list of cells on one horizontal line.
- ``TableColumn``            — semantic column definition (role + x position).
- ``ExtractedTable``         — a single detected table (rows + columns + bbox).
- ``TableExtractionResult``  — per-document result (one or more tables + stats).

The semantic ``field_name`` values mirror the ground-truth item schema so a
table can be projected straight into item dicts via :meth:`ExtractedTable.to_items`.
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from ml_tools.ocr.models import BBox

# ────────────────────────────────────────────────────────────────────
#  Semantic roles — must match the ground-truth ``items`` field names
# ────────────────────────────────────────────────────────────────────

ITEM_FIELDS: List[str] = ["sku", "name", "quantity", "unit", "unit_price", "total"]


# ────────────────────────────────────────────────────────────────────
#  Cell
# ────────────────────────────────────────────────────────────────────

class TableCell(BaseModel):
    """A single cell in the extracted grid.

    A cell aggregates one or more OCR text blocks that the detector assigned
    to the same (row, col) position.  ``source_blocks`` records how many raw
    blocks were merged in.
    """

    row_index: int = Field(..., ge=0, description="Grid row index (0 = header)")
    col_index: int = Field(..., ge=0, description="Grid column index (left→right)")
    text: str = Field("", description="Aggregated cell text")
    confidence: float = Field(
        0.0, ge=0.0, le=1.0, description="Mean OCR confidence of source blocks"
    )
    bbox: Optional[BBox] = Field(None, description="Union bbox of merged blocks")
    field_name: Optional[str] = Field(
        None, description="Semantic role (sku/name/quantity/unit/unit_price/total)"
    )
    is_header: bool = Field(False, description="True for header-row cells")
    col_span: int = Field(1, ge=1, description="Number of columns spanned")
    row_span: int = Field(1, ge=1, description="Number of rows spanned")
    source_blocks: int = Field(1, ge=1, description="Count of OCR blocks merged here")

    @field_validator("text")
    @classmethod
    def _strip_text(cls, v: str) -> str:
        return v.strip()


# ────────────────────────────────────────────────────────────────────
#  Row
# ────────────────────────────────────────────────────────────────────

class TableRow(BaseModel):
    """One horizontal line of the table."""

    row_index: int = Field(..., ge=0)
    cells: List[TableCell] = Field(default_factory=list)
    y_center: float = Field(0.0, description="Mean y of the row's blocks")
    is_header: bool = Field(False)

    @property
    def cell_count(self) -> int:
        """Number of non-empty cells."""
        return sum(1 for c in self.cells if c.text)

    def cell_by_field(self, field_name: str) -> Optional[TableCell]:
        """Return the cell for a semantic field, or ``None``."""
        for c in self.cells:
            if c.field_name == field_name and c.text:
                return c
        return None


# ────────────────────────────────────────────────────────────────────
#  Column
# ────────────────────────────────────────────────────────────────────

class TableColumn(BaseModel):
    """A logical column definition.

    ``x_center`` / ``x_min`` / ``x_max`` describe the spatial extent used for
    nearest-centroid cell assignment.  ``field_name`` carries the semantic role
    resolved from the header row.
    """

    col_index: int = Field(..., ge=0)
    field_name: Optional[str] = Field(None, description="Semantic role, if known")
    header_text: str = Field("", description="Header label text")
    x_center: float = Field(0.0, description="Column centroid (data-derived)")
    x_min: float = Field(0.0)
    x_max: float = Field(0.0)


# ────────────────────────────────────────────────────────────────────
#  Table
# ────────────────────────────────────────────────────────────────────

class ExtractedTable(BaseModel):
    """A fully reconstructed table: header + body rows + column definitions."""

    rows: List[TableRow] = Field(default_factory=list)
    columns: List[TableColumn] = Field(default_factory=list)
    bbox: Optional[BBox] = Field(None, description="Bounding box of the whole table")
    header_row_index: Optional[int] = Field(
        None, description="Index of the header row within ``rows``"
    )
    confidence: float = Field(
        0.0, ge=0.0, le=1.0, description="Mean cell OCR confidence"
    )
    detection_method: str = Field(
        "header", description="How columns were resolved: header|spatial|none"
    )

    @property
    def row_count(self) -> int:
        return len(self.rows)

    @property
    def col_count(self) -> int:
        return len(self.columns)

    @property
    def body_rows(self) -> List[TableRow]:
        """Rows excluding the header row."""
        if self.header_row_index is None:
            return list(self.rows)
        return [r for r in self.rows if r.row_index != self.header_row_index]

    @property
    def item_count(self) -> int:
        """Number of body rows with at least one non-empty data cell."""
        return sum(1 for r in self.body_rows if r.cell_count > 0)

    def to_items(self) -> List[Dict[str, object]]:
        """Project the table body into a list of semantic item dicts.

        Keys mirror the ground-truth schema: ``sku, name, quantity, unit,
        unit_price, total``.  Numeric fields are parsed to ``float`` when
        possible, otherwise kept as raw strings under the same key.
        Missing cells are omitted (sparse dict).
        """
        items: List[Dict[str, object]] = []
        for row in self.body_rows:
            if row.cell_count == 0:
                continue
            item: Dict[str, object] = {}
            for cell in row.cells:
                if not cell.text or not cell.field_name:
                    continue
                key = cell.field_name
                if key in ("quantity", "unit_price", "total"):
                    parsed = _parse_number(cell.text)
                    item[key] = parsed if parsed is not None else cell.text
                else:
                    item[key] = cell.text
            if item:
                items.append(item)
        return items

    @model_validator(mode="after")
    def _recompute_confidence(self) -> "ExtractedTable":
        cells = [c for r in self.rows for c in r.cells if c.text]
        if cells:
            self.confidence = round(
                sum(c.confidence for c in cells) / len(cells), 4
            )
        return self


# ────────────────────────────────────────────────────────────────────
#  Document result
# ────────────────────────────────────────────────────────────────────

class TableExtractionResult(BaseModel):
    """Table-extraction output for one OCR result file."""

    source_name: str = Field(..., description="OCR source filename, e.g. DOC-00001_clean.png")
    doc_id: str = Field("", description="Derived document id, e.g. DOC-00001")
    degradation_variant: Optional[str] = Field(
        None, description="clean|medium|severe"
    )
    tables: List[ExtractedTable] = Field(default_factory=list)
    ocr_mean_confidence: float = Field(
        0.0, ge=0.0, le=1.0, description="Inherited from the OCR result"
    )
    error: Optional[str] = Field(None, description="Error message, null on success")

    @property
    def table_count(self) -> int:
        return len(self.tables)

    @property
    def primary_table(self) -> Optional[ExtractedTable]:
        """The largest table by row count, if any."""
        if not self.tables:
            return None
        return max(self.tables, key=lambda t: t.row_count)


# ────────────────────────────────────────────────────────────────────
#  Helpers
# ────────────────────────────────────────────────────────────────────

_NUM_RE = re.compile(r"[^\d.]")


def _parse_number(text: str) -> Optional[float]:
    """Parse a numeric cell value, tolerating thousands separators.

    Handles Thai formatted numbers such as ``9,470.40`` and stray currency
    symbols / stray characters.  Returns ``None`` when no parseable number
    is present.
    """
    if not text:
        return None
    # keep digits, dot, minus; drop everything else (commas included)
    cleaned = _NUM_RE.sub("", text)
    if cleaned in ("", ".", "-", "-."):
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None
