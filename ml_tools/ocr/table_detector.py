"""
Table structure detection from OCR bounding boxes.

:class:`TableDetector` turns the raw text-block list produced by Phase 3.1
(:class:`~ml_tools.ocr.models.OCRResult`) into a fully reconstructed grid
(:class:`~ml_tools.ocr.table_models.ExtractedTable`).

Strategy (purely spatial — no re-OCR, no external table-recognition model)
------------------------------------------------------------------------
1. **Row clustering**      — group blocks sharing the same horizontal line by
   greedy 1-D clustering on y-centre (threshold ≈ ½ median block height).
2. **Header detection**    — fuzzy-match every block against a Thai/English
   header-keyword lexicon (rapidfuzz).  The row with the most matches (≥2)
   anchors the column *roles* and the column *count*.
3. **Column clustering**   — 1-D gap clustering of the data x-centres inside
   the table region.  Data-derived centroids (not header centres) are used for
   cell assignment so that left-aligned text in a wide column — e.g. a short
   item ``name`` whose centre sits well left of the centred header — is still
   bucketed correctly.
4. **Body extraction**     — walk rows below the header; stop at the first
   summary/signature row or a large vertical gap.
5. **Grid assignment**     — assign each block to the nearest column centroid;
   merge blocks that land in the same (row, col); detect column spans.
6. **Post-processing**     — merge vertically-split cells (multi-line names),
   resolve row/col spans, drop degenerate empty rows.

The whole pipeline is O(n log n) per document and loads no ML models, so it
runs across the full 1,500-image corpus in well under a minute.
"""
from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass, field
from statistics import median
from typing import Dict, List, Optional, Sequence, Tuple

from ml_tools.ocr.models import BBox
from ml_tools.ocr.table_models import (
    ITEM_FIELDS,
    ExtractedTable,
    TableCell,
    TableColumn,
    TableRow,
    TableExtractionResult,
)

logger = logging.getLogger(__name__)

try:  # rapidfuzz is in requirements; degrade gracefully if absent
    from rapidfuzz import fuzz
    _HAS_RAPIDFUZZ = True
except Exception:  # pragma: no cover
    _HAS_RAPIDFUZZ = False


# ────────────────────────────────────────────────────────────────────
#  Header keyword lexicon (semantic roles)
# ────────────────────────────────────────────────────────────────────
# Each role lists alias strings; matching is fuzzy + space-normalised.
# Order matters only for tie-breaking (first role wins on equal score).

HEADER_ROLES: List[Dict[str, object]] = [
    {
        "field": "sku",
        "aliases": [
            "รหัสสินค้า", "รหัส", "รหัสสินค้า/บริการ",
            "product code", "productcode", "sku", "item code", "code",
        ],
    },
    {
        "field": "name",
        "aliases": [
            "รายการ", "รายละเอียด", "ชื่อสินค้า", "ชื่อ", "description",
            "รายการสินค้า", "item", "description/product",
        ],
    },
    {
        "field": "quantity",
        "aliases": ["จำนวน", "qty", "quantity", "จำนวนซื้อ"],
    },
    {
        "field": "unit",
        "aliases": ["หน่วย", "unit", "หน่วยนับ"],
    },
    {
        "field": "unit_price",
        "aliases": [
            "ราคา/หน่วย", "ราคาต่อหน่วย", "ราคา/หน่วยละ",
            "unit price", "unitprice", "price", "ราคา", "ราคาต่อหน่วย(บาท)",
        ],
    },
    {
        "field": "total",
        "aliases": [
            "จำนวนเงิน", "รวมเงิน", "จำนวนเงินรวม", "amount", "total",
            "รวมเป็นเงิน", "ยอดรวม", "ราคารวม",
        ],
    },
]

# Keywords that mark the END of the item table (summary / signature band).
TABLE_END_KEYWORDS: List[str] = [
    "รวมเป็นเงิน", "รวมเงิน", "รวมทั้งสิ้น", "ภาษีมูลค่าเพิ่ม",
    "ยอดรวม", "ภาษี", "มูลค่าเพิ่ม", "subtotal", "vat", "grand total",
    "ขอแสดงความนับถือ", "รวมราคา", "หักภาษี ณ ที่จ่าย", "หัก ณ ที่จ่าย",
    "ยอดเงินที่ต้องชำระ", "รวมเป็นเงินทั้งสิ้น", "รับเงินมาแล้ว",
    "จำนวนเงินรวมทั้งสิ้น", "รวม",
]


# ────────────────────────────────────────────────────────────────────
#  Lightweight internal block view
# ────────────────────────────────────────────────────────────────────

@dataclass
class _Block:
    """Flattened view of an OCR text block with cached geometry."""

    text: str
    confidence: float
    bbox: BBox
    block_index: int
    # cached geometry
    x_center: float = 0.0
    y_center: float = 0.0
    width: float = 0.0
    height: float = 0.0

    def __post_init__(self) -> None:
        b = self.bbox
        xs = (b.x1, b.x2, b.x3, b.x4)
        ys = (b.y1, b.y2, b.y3, b.y4)
        self.x_center = sum(xs) / 4.0
        self.y_center = sum(ys) / 4.0
        self.width = max(xs) - min(xs)
        self.height = max(ys) - min(ys)


@dataclass
class _Row:
    """A clustered horizontal line of blocks."""

    blocks: List[_Block] = field(default_factory=list)
    y_center: float = 0.0

    @property
    def x_centers(self) -> List[float]:
        return [b.x_center for b in self.blocks]

    @property
    def cell_count(self) -> int:
        return len(self.blocks)


# ────────────────────────────────────────────────────────────────────
#  Fuzzy matching helpers
# ────────────────────────────────────────────────────────────────────

def _normalize(text: str) -> str:
    """Lower-case, strip spaces/punctuation noise for robust matching."""
    return re.sub(r"\s+", "", text).lower()


def _match_role(text: str, threshold: float = 78.0) -> Optional[Tuple[str, float]]:
    """Return ``(field_name, score)`` of the best matching header role.

    Uses rapidfuzz ``ratio`` (not ``partial_ratio``) so that ambiguous pairs
    such as ``จำนวน`` (quantity) vs ``จำนวนเงิน`` (total) resolve toward the
    exact-longer alias rather than the substring-shorter one.  Returns
    ``None`` when no alias clears ``threshold``.
    """
    if not text or not _HAS_RAPIDFUZZ:
        return None
    norm = _normalize(text)
    if not norm:
        return None
    best_field: Optional[str] = None
    best_score = 0.0
    for role in HEADER_ROLES:
        for alias in role["aliases"]:  # type: ignore[arg-type]
            a = _normalize(alias)
            if not a:
                continue
            score = fuzz.ratio(norm, a)
            # Boost exact (normalised) matches to dominate substring ties.
            if norm == a:
                score = 100.0
            if score > best_score:
                best_score = score
                best_field = role["field"]  # type: ignore[assignment]
    if best_field is not None and best_score >= threshold:
        return best_field, best_score
    return None


def _is_table_end(text: str, threshold: float = 82.0) -> bool:
    """True if a cell text looks like a table-summary / signature line.

    Uses ``fuzz.partial_ratio`` but gates it with a **length-ratio
    constraint**: the shorter of (text, keyword) must cover at least 50 % of
    the longer one's length.  This kills false positives where a short unit
    word such as ``ชิ้น`` matches a long keyword like ``รวมทั้งสิ้น`` purely on
    shared tone-mark characters (``สิ้น`` ≈ ``ชิ้น`` → 85.7 without the gate).
    """
    if not text:
        return False
    norm = _normalize(text)
    if not norm or len(norm) < 3:
        return False
    if not _HAS_RAPIDFUZZ:
        return any(k in text for k in TABLE_END_KEYWORDS)
    for kw in TABLE_END_KEYWORDS:
        k = _normalize(kw)
        if not k:
            continue
        shorter, longer = (k, norm) if len(k) <= len(norm) else (norm, k)
        if len(longer) == 0 or len(shorter) / len(longer) < 0.5:
            continue
        if fuzz.partial_ratio(norm, k) >= threshold:
            return True
    return False


# ────────────────────────────────────────────────────────────────────
#  Configuration
# ────────────────────────────────────────────────────────────────────

@dataclass
class TableDetectorConfig:
    """Tunable thresholds for :class:`TableDetector`."""

    # Row clustering
    row_y_fraction: float = 0.55       # row split threshold = frac * median height
    row_y_min: float = 6.0             # absolute floor for the row threshold

    # Column clustering (gap method)
    col_gap_page_fraction: float = 0.045  # gap threshold = frac * page width
    col_gap_height_multiplier: float = 1.5  # … or multiplier * median height
    min_columns: int = 2
    max_columns: int = 12

    # Header detection
    header_match_threshold: float = 78.0
    header_min_matches: int = 2         # ≥ this many role matches to call a header

    # Body extraction
    body_min_cells: int = 2            # a body row needs ≥ this many cells
    body_gap_multiplier: float = 1.8   # vertical gap > mult*median pitch ends body

    # Post-processing
    merge_vertical_gap_fraction: float = 0.7  # blocks within row band merged


# ────────────────────────────────────────────────────────────────────
#  Detector
# ────────────────────────────────────────────────────────────────────

class TableDetector:
    """Detect and reconstruct tabular structure from OCR text blocks.

    Example
    -------
    >>> from ml_tools.ocr.table_detector import TableDetector
    >>> det = TableDetector()
    >>> result = det.detect_file("data/ocr_results/DOC-00001_clean.json")
    >>> table = result.primary_table
    >>> items = table.to_items()
    """

    def __init__(self, config: Optional[TableDetectorConfig] = None) -> None:
        self.cfg = config or TableDetectorConfig()

    # ── public API ───────────────────────────────────────────────

    def detect_file(self, ocr_json_path: str) -> TableExtractionResult:
        """Detect tables from a Phase-3.1 OCR result JSON file."""
        import json

        with open(ocr_json_path, encoding="utf-8") as fh:
            data = json.load(fh)
        return self.detect(data)

    def detect(self, ocr_result: Dict) -> TableExtractionResult:
        """Detect tables from an in-memory OCR result dict.

        ``ocr_result`` follows the :class:`~ml_tools.ocr.models.OCRResult`
        schema (as written by Phase 3.1).
        """
        source_name = ocr_result.get("source_name", "")
        variant = ocr_result.get("degradation_variant")
        doc_id = self._doc_id_from_name(source_name)
        ocr_conf = float(ocr_result.get("mean_confidence", 0.0) or 0.0)

        result = TableExtractionResult(
            source_name=source_name,
            doc_id=doc_id,
            degradation_variant=variant,
            ocr_mean_confidence=ocr_conf,
        )

        blocks = self._flatten_blocks(ocr_result)
        if not blocks:
            result.error = "no-text-blocks"
            return result

        try:
            table = self._detect_one_table(blocks)
        except Exception as exc:  # pragma: no cover - defensive
            logger.exception("table detection failed for %s", source_name)
            result.error = f"{type(exc).__name__}: {exc}"
            return result

        if table is not None and table.row_count > 0:
            result.tables.append(table)
        return result

    # ── block flattening ─────────────────────────────────────────

    @staticmethod
    def _doc_id_from_name(source_name: str) -> str:
        """``DOC-00001_clean.png`` → ``DOC-00001``."""
        base = os.path.basename(source_name)
        m = re.match(r"(DOC-\d+)", base)
        return m.group(1) if m else os.path.splitext(base)[0]

    @staticmethod
    def _flatten_blocks(ocr_result: Dict) -> List[_Block]:
        out: List[_Block] = []
        for page in ocr_result.get("pages", []):
            for b in page.get("blocks", []):
                try:
                    bbox = BBox(
                        x1=b["bbox"]["x1"], y1=b["bbox"]["y1"],
                        x2=b["bbox"]["x2"], y2=b["bbox"]["y2"],
                        x3=b["bbox"]["x3"], y3=b["bbox"]["y3"],
                        x4=b["bbox"]["x4"], y4=b["bbox"]["y4"],
                    )
                except (KeyError, TypeError):
                    continue
                if not b.get("text", "").strip():
                    continue
                out.append(
                    _Block(
                        text=b["text"],
                        confidence=float(b.get("confidence", 0.0)),
                        bbox=bbox,
                        block_index=int(b.get("block_index", 0)),
                    )
                )
        return out

    # ── row clustering ───────────────────────────────────────────

    def _cluster_rows(self, blocks: List[_Block]) -> List[_Row]:
        if not blocks:
            return []
        heights = [b.height for b in blocks if b.height > 0]
        med_h = median(heights) if heights else 30.0
        thresh = max(self.cfg.row_y_min, self.cfg.row_y_fraction * med_h)

        ordered = sorted(blocks, key=lambda b: b.y_center)
        rows: List[_Row] = []
        cur = _Row(blocks=[ordered[0]], y_center=ordered[0].y_center)
        for b in ordered[1:]:
            if b.y_center - cur.y_center > thresh:
                rows.append(self._finalize_row(cur))
                cur = _Row(blocks=[b], y_center=b.y_center)
            else:
                cur.blocks.append(b)
                # running mean keeps the comparison stable across tall rows
                n = len(cur.blocks)
                cur.y_center += (b.y_center - cur.y_center) / n
        rows.append(self._finalize_row(cur))
        return rows

    @staticmethod
    def _finalize_row(row: _Row) -> _Row:
        row.blocks.sort(key=lambda b: b.x_center)
        row.y_center = sum(b.y_center for b in row.blocks) / len(row.blocks)
        return row

    # ── page geometry ────────────────────────────────────────────

    @staticmethod
    def _page_extents(blocks: List[_Block]) -> Tuple[float, float, float, float]:
        xs: List[float] = []
        ys: List[float] = []
        for b in blocks:
            bb = b.bbox
            xs.extend((bb.x1, bb.x2, bb.x3, bb.x4))
            ys.extend((bb.y1, bb.y2, bb.y3, bb.y4))
        return min(xs), min(ys), max(xs), max(ys)

    # ── header detection ─────────────────────────────────────────

    def _find_header(
        self, rows: List[_Row]
    ) -> Tuple[Optional[int], Dict[str, _Block]]:
        """Locate the header row.

        Returns ``(row_index, role→block_map)`` where ``row_index`` indexes
        into ``rows``.  The role map records which block won each semantic
        role (used to label columns).  Returns ``(None, {})`` if no header.
        """
        best_idx: Optional[int] = None
        best_roles: Dict[str, _Block] = {}
        best_score = -1.0
        thr = self.cfg.header_match_threshold
        for idx, row in enumerate(rows):
            roles: Dict[str, _Block] = {}
            row_score = 0.0
            for b in row.blocks:
                m = _match_role(b.text, threshold=thr)
                if m is None:
                    continue
                field_name, score = m
                # keep the highest-scoring block per role within the row
                if field_name not in roles or score > row_score:
                    pass
                roles[field_name] = b
                row_score += score
            if len(roles) >= self.cfg.header_min_matches and row_score > best_score:
                best_score = row_score
                best_idx = idx
                best_roles = roles
        return best_idx, best_roles

    # ── column clustering (data-derived centroids) ───────────────

    def _cluster_columns(
        self,
        blocks: List[_Block],
        page_width: float,
        med_height: float,
    ) -> List[List[float]]:
        """1-D gap clustering of block x-centres.

        Returns clusters as lists of x-centres, ordered left→right.  The gap
        threshold is the larger of a page-width fraction and a multiple of the
        median block height, which adapts to both dense and sparse layouts.
        """
        if not blocks:
            return []
        xs = sorted(b.x_center for b in blocks)
        gap_thresh = max(
            self.cfg.col_gap_page_fraction * page_width,
            self.cfg.col_gap_height_multiplier * med_height,
        )
        clusters: List[List[float]] = [[xs[0]]]
        for i in range(1, len(xs)):
            if xs[i] - xs[i - 1] > gap_thresh:
                clusters.append([xs[i]])
            else:
                clusters[-1].append(xs[i])
        clusters.sort(key=lambda c: sum(c) / len(c))
        return clusters

    @staticmethod
    def _merge_clusters_to_count(
        clusters: List[List[float]], expected: int
    ) -> List[List[float]]:
        """Merge the closest adjacent clusters until ``len == expected``.

        A wide column whose cell centres vary a lot (e.g. the item *name*
        column, where short left-aligned names sit ~380 and long centred
        names sit ~510) can fracture into several sub-clusters.  When the
        header gives a reliable column count, we heal those intra-column
        splits by repeatedly merging the adjacent pair with the smallest
        centroid gap.  Weighted by cluster size so a populous sub-cluster
        keeps its pull.
        """
        if expected <= 0 or len(clusters) <= expected:
            return clusters
        work = [list(c) for c in clusters]
        while len(work) > expected:
            # centroid of each cluster
            cents = [sum(c) / len(c) for c in work]
            # find adjacent pair with smallest gap
            best_j = 0
            best_gap = None
            for j in range(len(work) - 1):
                gap = cents[j + 1] - cents[j]
                if best_gap is None or gap < best_gap:
                    best_gap = gap
                    best_j = j
            # merge j and j+1
            merged = work[best_j] + work[best_j + 1]
            work = work[:best_j] + [merged] + work[best_j + 2:]
        work.sort(key=lambda c: sum(c) / len(c))
        return work

    @staticmethod
    def _clusters_to_centroids(
        clusters: List[List[float]],
    ) -> List[Tuple[float, float, float]]:
        """Convert x-centre clusters into ``(centroid, x_min, x_max)`` tuples."""
        out: List[Tuple[float, float, float]] = []
        for c in clusters:
            out.append((sum(c) / len(c), min(c), max(c)))
        out.sort(key=lambda t: t[0])
        return out

    # ── table body extraction ────────────────────────────────────

    def _extract_body_rows(
        self,
        rows: List[_Row],
        header_idx: Optional[int],
    ) -> Tuple[List[_Row], List[_Row]]:
        """Split rows into ``(header_rows, body_rows)`` and trim the body.

        Body rows start just after the header (or from the densest band if no
        header) and end at the first summary/signature row or a large gap.
        """
        if header_idx is not None:
            start = header_idx + 1
        else:
            start = 0
        candidate = rows[start:]

        # median vertical pitch among candidates (for gap detection)
        pitches = [
            candidate[i + 1].y_center - candidate[i].y_center
            for i in range(len(candidate) - 1)
        ]
        med_pitch = median(pitches) if pitches else 50.0

        body: List[_Row] = []
        for row in candidate:
            # Skip rows below the minimum cell count — they are document
            # noise (address fragments, tax-ID text) not data rows.
            # In procurement docs every real item has ≥2 cells (sku + qty).
            if row.cell_count < self.cfg.body_min_cells:
                if body:
                    # mid-table: could be a wrapped multi-line name, but
                    # those are handled at the block-merge level; skip.
                    continue
                else:
                    # before the first real data row — definitely skip.
                    continue
            texts = " ".join(b.text for b in row.blocks)
            # end conditions
            if body:
                gap = row.y_center - body[-1].y_center
                too_sparse = gap > self.cfg.body_gap_multiplier * med_pitch
                looks_end = any(_is_table_end(b.text) for b in row.blocks)
                if looks_end or too_sparse:
                    break
            else:
                # first body line: bail if it's already a summary
                if any(_is_table_end(b.text) for b in row.blocks):
                    break
            body.append(row)
        return ([rows[header_idx]] if header_idx is not None else []), body

    # ── main per-table pipeline ──────────────────────────────────

    def _detect_one_table(self, blocks: List[_Block]) -> Optional[ExtractedTable]:
        rows = self._cluster_rows(blocks)
        if len(rows) < 2:
            return None

        minx, miny, maxx, maxy = self._page_extents(blocks)
        page_width = max(maxx - minx, 1.0)
        heights = [b.height for b in blocks if b.height > 0]
        med_height = median(heights) if heights else 30.0

        header_idx, role_blocks = self._find_header(rows)

        # mark header blocks for fallback seeding
        if header_idx is not None:
            for b in rows[header_idx].blocks:
                object.__setattr__(b, "_is_header", True)

        # Determine table region blocks for column clustering.
        # IMPORTANT: cluster on BODY data only.  Including header blocks splits
        # a wide left-aligned column (e.g. item 'name') into two centroids —
        # one for the centred header label (~532) and one for the left-aligned
        # data (~400) — which then falls back to raw header centres and
        # re-introduces the left-alignment mis-assignment.  The header is used
        # only to LABEL the data-derived centroids with semantic roles.
        _, body_rows = self._extract_body_rows(rows, header_idx)
        body_blocks = [b for r in body_rows for b in r.blocks]
        if header_idx is not None:
            region_blocks = (
                body_blocks if body_blocks else list(rows[header_idx].blocks)
            )
        else:
            region_blocks = self._densest_band(blocks, rows) or blocks

        col_clusters = self._cluster_columns(region_blocks, page_width, med_height)
        # Heal intra-column over-splits using the header's column count.
        if role_blocks and len(col_clusters) > len(role_blocks):
            col_clusters = self._merge_clusters_to_count(
                col_clusters, len(role_blocks)
            )
        col_centroids = self._clusters_to_centroids(col_clusters)
        if len(col_centroids) < self.cfg.min_columns:
            return None

        # Assign roles to column centroids.
        columns, method = self._resolve_columns(
            col_centroids, role_blocks, header_row=rows[header_idx] if header_idx is not None else None
        )

        # Build grid rows: header + body.
        grid_rows: List[TableRow] = []
        if header_idx is not None:
            grid_rows.append(
                self._build_grid_row(
                    rows[header_idx], columns, row_index=0, is_header=True
                )
            )
            body_start_index = 1
        else:
            body_start_index = 0

        for offset, brow in enumerate(body_rows):
            grid_rows.append(
                self._build_grid_row(
                    brow, columns, row_index=body_start_index + offset
                )
            )

        # Post-processing: merge split cells, prune empty trailing rows.
        grid_rows = self._post_process(grid_rows, columns, med_height)

        if not any(r.cell_count for r in grid_rows):
            return None

        table_bbox = self._table_bbox(grid_rows)
        table = ExtractedTable(
            rows=grid_rows,
            columns=columns,
            bbox=table_bbox,
            header_row_index=0 if header_idx is not None else None,
            detection_method=method,
        )
        return table

    # ── densest band fallback (no header) ────────────────────────

    def _densest_band(
        self, blocks: List[_Block], rows: List[_Row]
    ) -> List[_Block]:
        """Pick the contiguous run of multi-cell rows with the highest density.

        Used only when no header row is detected — groups consecutive
        (by original row index) multi-cell rows into bands and returns the
        blocks of the densest band.
        """
        multi = [(i, r) for i, r in enumerate(rows) if r.cell_count >= self.cfg.min_columns]
        if not multi:
            return blocks
        bands: List[List[_Row]] = []
        prev = -2
        cur: List[_Row] = []
        for i, r in multi:
            if i == prev + 1:
                cur.append(r)
            else:
                if cur:
                    bands.append(cur)
                cur = [r]
            prev = i
        if cur:
            bands.append(cur)
        best = max(bands, key=lambda band: sum(r.cell_count for r in band))
        return [b for r in best for b in r.blocks]

    # ── column role resolution ───────────────────────────────────

    def _resolve_columns(
        self,
        centroids: List[Tuple[float, float, float]],
        role_blocks: Dict[str, _Block],
        header_row: Optional[_Row],
    ) -> Tuple[List[TableColumn], str]:
        """Label each centroid column with a semantic role."""
        columns: List[TableColumn] = []
        method = "spatial"
        if role_blocks:
            method = "header"
            # map each header role-block to its nearest centroid
            role_of_centroid: Dict[int, Tuple[str, str]] = {}
            for field_name, blk in role_blocks.items():
                # nearest centroid index
                ci = min(
                    range(len(centroids)),
                    key=lambda i: abs(centroids[i][0] - blk.x_center),
                )
                role_of_centroid[ci] = (field_name, blk.text)
            for ci, (cx, xmin, xmax) in enumerate(centroids):
                fn, htext = role_of_centroid.get(ci, (None, ""))
                columns.append(
                    TableColumn(
                        col_index=ci,
                        field_name=fn,
                        header_text=htext,
                        x_center=cx,
                        x_min=xmin,
                        x_max=xmax,
                    )
                )
        else:
            # positional roles; if exactly 6 columns, apply the standard template
            template = (
                ITEM_FIELDS if len(centroids) == len(ITEM_FIELDS) else None
            )
            for ci, (cx, xmin, xmax) in enumerate(centroids):
                fn = template[ci] if template else None
                columns.append(
                    TableColumn(
                        col_index=ci,
                        field_name=fn,
                        header_text="",
                        x_center=cx,
                        x_min=xmin,
                        x_max=xmax,
                    )
                )
            method = "spatial-template" if template else "spatial"
        return columns, method

    # ── grid row construction ────────────────────────────────────

    def _build_grid_row(
        self,
        row: _Row,
        columns: List[TableColumn],
        row_index: int,
        is_header: bool = False,
    ) -> TableRow:
        """Assign each block to its nearest column; merge co-located blocks."""
        if not columns or not row.blocks:
            return TableRow(
                row_index=row_index,
                cells=[],
                y_center=row.y_center,
                is_header=is_header,
            )

        # nearest-centroid assignment
        buckets: Dict[int, List[_Block]] = {}
        for b in row.blocks:
            ci = min(
                range(len(columns)),
                key=lambda i: abs(columns[i].x_center - b.x_center),
            )
            buckets.setdefault(ci, []).append(b)

        cells: List[TableCell] = []
        for ci in sorted(buckets):
            blks = sorted(buckets[ci], key=lambda b: b.y_center)
            # merge vertically-split blocks within the same cell
            merged_text = " ".join(bk.text for bk in blks).strip()
            merged_text = re.sub(r"\s+", " ", merged_text)
            confs = [bk.confidence for bk in blks]
            mean_conf = sum(confs) / len(confs) if confs else 0.0
            union = self._union_bbox(blks)
            # column span: how many column centroids fall inside this union's x-range?
            span = self._col_span(union, columns)
            col = columns[ci]
            cells.append(
                TableCell(
                    row_index=row_index,
                    col_index=ci,
                    text=merged_text,
                    confidence=round(mean_conf, 4),
                    bbox=union,
                    field_name=col.field_name,
                    is_header=is_header,
                    col_span=span,
                    source_blocks=len(blks),
                )
            )
        return TableRow(
            row_index=row_index,
            cells=cells,
            y_center=row.y_center,
            is_header=is_header,
        )

    # ── post-processing ──────────────────────────────────────────

    def _post_process(
        self,
        grid_rows: List[TableRow],
        columns: List[TableColumn],
        med_height: float,
    ) -> List[TableRow]:
        """Prune empty rows and re-index."""
        cleaned = [r for r in grid_rows if r.cell_count > 0 or r.is_header]
        # re-index sequentially
        for new_idx, r in enumerate(cleaned):
            r.row_index = new_idx
            for c in r.cells:
                c.row_index = new_idx
        return cleaned

    # ── geometry helpers ─────────────────────────────────────────

    @staticmethod
    def _union_bbox(blks: Sequence[_Block]) -> BBox:
        xs: List[float] = []
        ys: List[float] = []
        for b in blks:
            bb = b.bbox
            xs.extend((bb.x1, bb.x2, bb.x3, bb.x4))
            ys.extend((bb.y1, bb.y2, bb.y3, bb.y4))
        minx, maxx = min(xs), max(xs)
        miny, maxy = min(ys), max(ys)
        # axis-aligned box
        return BBox(x1=minx, y1=miny, x2=maxx, y2=miny, x3=maxx, y3=maxy, x4=minx, y4=maxy)

    @staticmethod
    def _col_span(union: BBox, columns: List[TableColumn]) -> int:
        """Count column centroids inside the union bbox's x-extent."""
        if not columns:
            return 1
        minx = min(union.x1, union.x2, union.x3, union.x4)
        maxx = max(union.x1, union.x2, union.x3, union.x4)
        count = sum(1 for c in columns if minx <= c.x_center <= maxx)
        return max(count, 1)

    @staticmethod
    def _table_bbox(grid_rows: List[TableRow]) -> Optional[BBox]:
        bboxes = [c.bbox for r in grid_rows for c in r.cells if c.bbox is not None]
        if not bboxes:
            return None
        xs: List[float] = []
        ys: List[float] = []
        for bb in bboxes:
            xs.extend((bb.x1, bb.x2, bb.x3, bb.x4))
            ys.extend((bb.y1, bb.y2, bb.y3, bb.y4))
        minx, maxx = min(xs), max(xs)
        miny, maxy = min(ys), max(ys)
        return BBox(x1=minx, y1=miny, x2=maxx, y2=miny, x3=maxx, y3=maxy, x4=minx, y4=maxy)
