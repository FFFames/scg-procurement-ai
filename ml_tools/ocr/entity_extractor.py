"""
Entity extraction for Thai procurement documents.

Combines OCR text post-processing (:mod:`ml_tools.ocr.text_processor`)
with structured table data (:mod:`ml_tools.ocr.table_models`) to extract
key business entities from procurement documents.

Extracted entities:
- ``company_name``  — seller company name (first non-label text block)
- ``tax_id``        — 13-digit Thai tax ID
- ``doc_type``      — ใบกำกับภาษี / ใบวางบิล / ใบสั่งซื้อ / etc.
- ``doc_number``    — document reference number (e.g. TAX256758879)
- ``document_date`` — issue date (ISO normalised)
- ``due_date``      — payment due date (ISO normalised)
- ``buyer_name``    — buyer/customer company name
- ``buyer_tax_id``  — buyer tax ID (when present)
- ``subtotal``      — sum before VAT
- ``vat_amount``    — VAT amount
- ``vat_rate``      — VAT rate (0.0 or 0.07)
- ``grand_total``   — total including VAT
- ``line_items``    — structured procurement line items from tables

Cross-validation:
- Tax ID: exactly 13 digits
- Date: valid calendar date, era auto-converted (Buddhist → Gregorian)
- Subtotal + VAT = grand_total (within tolerance)
- Line items sum ≈ subtotal

Usage
-----
>>> from ml_tools.ocr.entity_extractor import EntityExtractor
>>> extractor = EntityExtractor()
>>> result = extractor.extract("data/ocr_results/DOC-00001_clean.json")
>>> print(result.get_value("tax_id"))
>>> print(result.get_value("grand_total"))
"""
from __future__ import annotations

import json
import os
import re
import time
from typing import Any, Dict, List, Optional, Tuple

from ml_tools.ocr.entity_models import (
    BatchStats,
    ExtractedEntity,
    LineItem,
    ProcessedDocument,
    ValidationIssue,
)
from ml_tools.ocr.text_processor import (
    DOC_TYPE_KEYWORDS,
    FINANCE_KEYWORDS,
    ThaiTextProcessor,
    _best_keyword_match,
    normalize_company_name,
    normalize_date,
    normalize_tax_id,
    parse_thai_number,
)
from ml_tools.ocr.models import TextBlock, BBox


# ────────────────────────────────────────────────────────────────────
#  Regex patterns
# ────────────────────────────────────────────────────────────────────

# 13-digit tax ID (possibly with separators)
_TAX_ID_RE = re.compile(r"(\d[\d\s\-]{12,18}\d)", re.UNICODE)

# Tax ID after Thai keyword
_TAX_ID_LABELED_RE = re.compile(
    r"(?:เลขประจำตัวผู้เสียภาษี|เลขผู้เสียภาษี|Tax\s*ID)[:\s]*(\d{13})",
    re.UNICODE | re.IGNORECASE,
)

# DD/MM/YYYY date
_DATE_DDMMYYYY_RE = re.compile(
    r"(\d{1,2}[/\-.](\d{1,2})[/\-.](\d{4}))",
)
# YYYY-MM-DD date
_DATE_ISO_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")

# Thai-currency-formatted amount: 9,470.40 or 27,406.96
_AMOUNT_RE = re.compile(r"[\d][\d,]*\.?\d+")

# Document number pattern: TAX123456789, INV-12345, PO-12345
_DOC_NUMBER_RE = re.compile(r"([A-Z]{2,5}[\-]?\d{5,})", re.UNICODE)

# Phone pattern (for skipping)
_PHONE_RE = re.compile(r"\b\d{2,3}[-\s]?\d{3,4}[-\s]?\d{3,4}\b")

# VAT rate pattern: 7% or 0%
_VAT_RATE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*%")

# Buyer name after ชื่อ: label (not ลูกค้า/ผู้ซื้อ which are section headers without names)
_BUYER_LABELED_RE = re.compile(
    r"ชื่อ[:\s]+(.+?)(?:\n|$)",
    re.UNICODE,
)

# Due date after กำหนดชำระ: label
_DUE_DATE_LABELED_RE = re.compile(
    r"(?:กำหนดชำระ|ครบกำหนด)[:\s]*(\d{1,2}[/\-.]\d{1,2}[/\-.]\d{4})",
    re.UNICODE,
)

# Doc date after วันที่: label
_DOC_DATE_LABELED_RE = re.compile(
    r"(?:วันที่|ลงวันที่)[:\s]*(\d{1,2}[/\-.]\d{1,2}[/\-.]\d{4})",
    re.UNICODE,
)

# Company-type prefixes for detecting company name blocks
_COMPANY_PREFIX_RE = re.compile(
    r"^(?:บริษัท|บจก\.?|หจก\.?|ห้างหุ้นส่วนจำกัด|ห้างหุ้นส่วน)",
    re.UNICODE,
)

# Currency symbol / unit markers to strip from amounts
_CURRENCY_RE = re.compile(r"[฿$€£]|\b(?:THB|USD|EUR|บาท)\b", re.UNICODE)


# ────────────────────────────────────────────────────────────────────
#  EntityExtractor
# ────────────────────────────────────────────────────────────────────

class EntityExtractor:
    """Extracts structured entities from OCR results + table results.

    Workflow per document:
    1. Load OCR result JSON (blocks + full_text).
    2. Post-process Thai text (normalise + spell-correct).
    3. Load table result JSON (if available) for line items.
    4. Extract entities via regex + heuristics on blocks/text.
    5. Cross-validate financial totals.
    6. Return a :class:`ProcessedDocument`.

    Parameters
    ----------
    text_processor : ThaiTextProcessor, optional
        Custom processor instance. If None, a default is created.
    amount_tolerance : float
        Relative tolerance for amount cross-checks (default 0.02 = 2%).
    """

    def __init__(
        self,
        text_processor: Optional[ThaiTextProcessor] = None,
        amount_tolerance: float = 0.02,
    ):
        self.tp = text_processor or ThaiTextProcessor()
        self.amount_tolerance = amount_tolerance

    # ── Public API ──────────────────────────────────────────────

    def extract(
        self,
        ocr_path: str,
        table_path: Optional[str] = None,
    ) -> ProcessedDocument:
        """Extract all entities from a single document.

        Parameters
        ----------
        ocr_path : str
            Path to the OCR result JSON file.
        table_path : str, optional
            Path to the table result JSON. If None, inferred from ocr_path.

        Returns
        -------
        ProcessedDocument
        """
        start_time = time.time()

        with open(ocr_path, "r", encoding="utf-8") as f:
            ocr_data = json.load(f)

        # Derive table path if not given
        if table_path is None:
            ocr_dir = os.path.dirname(ocr_path)
            project_root = os.path.dirname(os.path.dirname(ocr_dir))
            table_dir = os.path.join(project_root, "data", "table_results")
            fname = os.path.basename(ocr_path)
            table_path = os.path.join(table_dir, fname)
            if not os.path.exists(table_path):
                table_path = None

        # Load table data if available
        table_data = None
        if table_path and os.path.exists(table_path):
            try:
                with open(table_path, "r", encoding="utf-8") as f:
                    table_data = json.load(f)
            except (json.JSONDecodeError, OSError):
                table_data = None

        result = self._extract_from_data(ocr_data, table_data)

        result.processing_time_ms = round(
            (time.time() - start_time) * 1000, 2
        )
        return result

    def extract_batch(
        self,
        ocr_dir: str,
        table_dir: Optional[str] = None,
        output_dir: Optional[str] = None,
        labels_dir: Optional[str] = None,
    ) -> Tuple[List[ProcessedDocument], Optional[BatchStats]]:
        """Extract entities from all OCR results in a directory.

        Parameters
        ----------
        ocr_dir : str
            Directory containing OCR result JSON files.
        table_dir : str, optional
            Directory containing table result JSON files.
        output_dir : str, optional
            If given, write each result as JSON here.
        labels_dir : str, optional
            If given, evaluate against ground-truth labels.

        Returns
        -------
        (results, stats) — list of ProcessedDocument + optional BatchStats
        """
        start_time = time.time()

        ocr_files = sorted(
            f for f in os.listdir(ocr_dir)
            if f.endswith(".json") and not f.startswith("_")
        )

        results: List[ProcessedDocument] = []
        for fname in ocr_files:
            ocr_path = os.path.join(ocr_dir, fname)

            table_path = None
            if table_dir:
                table_path = os.path.join(table_dir, fname)
                if not os.path.exists(table_path):
                    table_path = None

            try:
                result = self.extract(ocr_path, table_path)
            except Exception as e:
                result = ProcessedDocument(
                    source_name=fname,
                    error=str(e),
                )

            if output_dir:
                os.makedirs(output_dir, exist_ok=True)
                out_path = os.path.join(output_dir, fname.replace(".json", "_entities.json"))
                with open(out_path, "w", encoding="utf-8") as f:
                    f.write(result.model_dump_json(indent=2, exclude_none=True))

            results.append(result)

        stats = None
        if labels_dir:
            stats = self._evaluate(results, labels_dir)
            stats.total_files = len(ocr_files)
            stats.processed = len(results)
            stats.errors = sum(1 for r in results if r.error)
            stats.elapsed_seconds = round(time.time() - start_time, 2)

        return results, stats

    # ── Core extraction ─────────────────────────────────────────

    def _extract_from_data(
        self,
        ocr_data: Dict[str, Any],
        table_data: Optional[Dict[str, Any]],
    ) -> ProcessedDocument:
        """Extract entities from parsed OCR + table data dicts."""
        source_name = ocr_data.get("source_name", "")
        doc_id = re.match(r"(DOC-\d+)", source_name)
        doc_id = doc_id.group(1) if doc_id else source_name
        degradation = ocr_data.get("degradation_variant")

        # Get blocks from OCR data
        blocks: List[Dict] = []
        full_text = ocr_data.get("full_text", "")
        for page in ocr_data.get("pages", []):
            for b in page.get("blocks", []):
                blocks.append(b)

        # Post-process text
        corrected_blocks = self._postprocess_blocks(blocks)
        corrected_text = "\n".join(b["text"] for b in corrected_blocks)

        doc = ProcessedDocument(
            source_name=source_name,
            doc_id=doc_id,
            degradation_variant=degradation,
            ocr_mean_confidence=ocr_data.get("mean_confidence", 0.0),
            text_processed=True,
        )

        # Extract each entity category
        doc.company_name = self._extract_company_name(corrected_blocks)
        doc.tax_id = self._extract_tax_id(corrected_blocks, corrected_text)
        doc.doc_type = self._extract_doc_type(corrected_blocks, corrected_text)
        doc.doc_number = self._extract_doc_number(corrected_blocks, corrected_text)
        doc.document_date = self._extract_date(corrected_blocks, corrected_text, is_doc_date=True)
        doc.due_date = self._extract_date(corrected_blocks, corrected_text, is_doc_date=False)
        doc.buyer_name = self._extract_buyer_name(corrected_blocks, corrected_text)
        doc.buyer_tax_id = self._extract_buyer_tax_id(corrected_blocks, corrected_text)

        # Financial entities
        doc.subtotal, doc.vat_amount, doc.vat_rate, doc.grand_total = (
            self._extract_financials(corrected_blocks, corrected_text)
        )

        # Line items from table data
        if table_data:
            doc.line_items = self._extract_line_items(table_data)
        else:
            doc.line_items = []

        # Cross-validate
        doc.validation_issues = self._cross_validate(doc)

        return doc

    # ── Text post-processing ────────────────────────────────────

    def _postprocess_blocks(
        self, raw_blocks: List[Dict]
    ) -> List[Dict[str, Any]]:
        """Apply Thai text post-processing to OCR blocks.

        Returns a list of block dicts with corrected ``text`` and
        adjusted ``confidence``.  Original blocks are not mutated.
        """
        if not raw_blocks:
            return []

        corrected: List[Dict[str, Any]] = []
        for i, b in enumerate(raw_blocks):
            text = b.get("text", "")
            new_text = self.tp.correct_text(text)

            new_conf = b.get("confidence", 0.0)
            if new_text != text and new_conf < 0.95:
                new_conf = min(0.95, new_conf + 0.05)

            corrected.append({
                "text": new_text,
                "confidence": new_conf,
                "bbox": b.get("bbox"),
                "block_index": b.get("block_index", i),
            })
        return corrected

    # ── Entity extraction methods ───────────────────────────────

    def _extract_company_name(
        self, blocks: List[Dict]
    ) -> Optional[ExtractedEntity]:
        """Extract seller company name.

        Strategy: the first text block that starts with a company-type
        prefix (บริษัท, บจก., หจก., ห้างหุ้นส่วนจำกัด).
        Falls back to the very first block if no prefix match.
        """
        if not blocks:
            return None

        # Try: first block with company prefix
        for i, b in enumerate(blocks):
            text = b.get("text", "").strip()
            if not text:
                continue
            if _COMPANY_PREFIX_RE.match(text):
                name = normalize_company_name(text)
                return ExtractedEntity(
                    field_name="company_name",
                    value=name,
                    raw_text=text,
                    confidence=b.get("confidence", 0.0),
                    extraction_method="heuristic",
                    source_block_index=i,
                )

        # Fallback: first non-empty block (likely the company name header)
        for i, b in enumerate(blocks):
            text = b.get("text", "").strip()
            if text and len(text) > 3:
                # Skip if it looks like a label or phone number
                if _PHONE_RE.search(text):
                    continue
                return ExtractedEntity(
                    field_name="company_name",
                    value=normalize_company_name(text),
                    raw_text=text,
                    confidence=b.get("confidence", 0.0) * 0.8,  # lower confidence for fallback
                    extraction_method="heuristic_fallback",
                    source_block_index=i,
                )

        return None

    def _extract_tax_id(
        self, blocks: List[Dict], full_text: str
    ) -> Optional[ExtractedEntity]:
        """Extract 13-digit Thai tax ID.

        Strategy: look for a block containing the tax-ID keyword,
        then extract digits from the same or adjacent block.
        Falls back to any 13-digit sequence in the full text.
        """
        # Strategy 1: labeled — block containing tax keyword + 13 digits
        for i, b in enumerate(blocks):
            text = b.get("text", "")
            # Check if this block has the tax keyword
            m = _TAX_ID_LABELED_RE.search(text)
            if m:
                tid = m.group(1)
                return ExtractedEntity(
                    field_name="tax_id",
                    value=tid,
                    raw_text=text,
                    confidence=b.get("confidence", 0.9),
                    extraction_method="keyword+regex",
                    source_block_index=i,
                )

            # Sometimes the label and number are in separate blocks
            if _best_keyword_match(
                text.split(":")[0] if ":" in text else text,
                FINANCE_KEYWORDS["tax_id"],
                threshold=0.7,
            ):
                # Look for 13 digits in this block or next block
                digits = re.sub(r"\D", "", text)
                if len(digits) >= 13:
                    return ExtractedEntity(
                        field_name="tax_id",
                        value=digits[:13],
                        raw_text=text,
                        confidence=b.get("confidence", 0.85),
                        extraction_method="keyword+regex",
                        source_block_index=i,
                    )
                # Check next block
                if i + 1 < len(blocks):
                    next_text = blocks[i + 1].get("text", "")
                    next_digits = re.sub(r"\D", "", next_text)
                    if len(next_digits) >= 13:
                        return ExtractedEntity(
                            field_name="tax_id",
                            value=next_digits[:13],
                            raw_text=f"{text} {next_text}",
                            confidence=blocks[i + 1].get("confidence", 0.8),
                            extraction_method="keyword+adjacent",
                            source_block_index=i + 1,
                        )

        # Strategy 2: any 13-digit number in full text
        # (but skip phone numbers)
        for i, b in enumerate(blocks):
            text = b.get("text", "")
            # Skip phone-number-like blocks
            if _PHONE_RE.search(text) and len(text) < 20:
                continue
            digits = re.sub(r"\D", "", text)
            if len(digits) == 13:
                return ExtractedEntity(
                    field_name="tax_id",
                    value=digits,
                    raw_text=text,
                    confidence=b.get("confidence", 0.0) * 0.8,
                    extraction_method="regex_fallback",
                    source_block_index=i,
                )

        return None

    def _extract_doc_type(
        self, blocks: List[Dict], full_text: str
    ) -> Optional[ExtractedEntity]:
        """Extract document type (ใบกำกับภาษี, ใบวางบิล, etc.).

        Strategy: find a block that fuzzy-matches a known doc type.
        """
        for i, b in enumerate(blocks):
            text = b.get("text", "").strip()
            if not text or len(text) > 40:
                continue
            match = _best_keyword_match(text, DOC_TYPE_KEYWORDS, threshold=0.7)
            if match:
                return ExtractedEntity(
                    field_name="doc_type",
                    value=match,
                    raw_text=text,
                    confidence=b.get("confidence", 0.0),
                    extraction_method="keyword_fuzzy",
                    source_block_index=i,
                )

        return None

    def _extract_doc_number(
        self, blocks: List[Dict], full_text: str
    ) -> Optional[ExtractedEntity]:
        """Extract document reference number (e.g. TAX256758879).

        Strategy: look for a block with the doc-number keyword, then
        extract the alphanumeric reference.  Falls back to regex on full text.
        """
        # Strategy 1: after เลขที่: label
        for i, b in enumerate(blocks):
            text = b.get("text", "")
            if "เลขที่" in text:
                # Extract the part after the label
                after_label = text.split("เลขที่")[-1].strip(": ").strip()
                m = _DOC_NUMBER_RE.search(after_label)
                if m:
                    return ExtractedEntity(
                        field_name="doc_number",
                        value=m.group(1),
                        raw_text=text,
                        confidence=b.get("confidence", 0.9),
                        extraction_method="keyword+regex",
                        source_block_index=i,
                    )
                # Maybe in next block
                if i + 1 < len(blocks):
                    next_text = blocks[i + 1].get("text", "")
                    m = _DOC_NUMBER_RE.search(next_text)
                    if m:
                        return ExtractedEntity(
                            field_name="doc_number",
                            value=m.group(1),
                            raw_text=f"{text} {next_text}",
                            confidence=blocks[i + 1].get("confidence", 0.8),
                            extraction_method="keyword+adjacent",
                            source_block_index=i + 1,
                        )

        # Strategy 2: any TAX/INV/PO pattern in full text
        m = _DOC_NUMBER_RE.search(full_text)
        if m:
            return ExtractedEntity(
                field_name="doc_number",
                value=m.group(1),
                raw_text=m.group(0),
                confidence=0.7,
                extraction_method="regex",
            )

        return None

    def _extract_date(
        self,
        blocks: List[Dict],
        full_text: str,
        is_doc_date: bool = True,
    ) -> Optional[ExtractedEntity]:
        """Extract a date (document date or due date).

        Strategy:
        - For doc_date: look after วันที่: label.
        - For due_date: look after กำหนดชำระ: label.
        Falls back to scanning blocks for DD/MM/YYYY patterns.
        """
        field_name = "document_date" if is_doc_date else "due_date"

        if is_doc_date:
            labeled_re = _DOC_DATE_LABELED_RE
            keyword_str = "วันที่"
        else:
            labeled_re = _DUE_DATE_LABELED_RE
            keyword_str = "กำหนดชำระ"

        # Strategy 1: labeled date in full text
        m = labeled_re.search(full_text)
        if m:
            raw_date = m.group(1)
            normalized = normalize_date(raw_date)
            if normalized:
                # Find confidence from the matching block
                conf = self._find_block_confidence(blocks, raw_date)
                return ExtractedEntity(
                    field_name=field_name,
                    value=normalized,
                    raw_text=raw_date,
                    confidence=conf,
                    extraction_method="keyword+regex",
                )

        # Strategy 2: labeled date per-block
        for i, b in enumerate(blocks):
            text = b.get("text", "")
            if keyword_str in text:
                m = labeled_re.search(text)
                if m:
                    raw_date = m.group(1)
                    normalized = normalize_date(raw_date)
                    if normalized:
                        return ExtractedEntity(
                            field_name=field_name,
                            value=normalized,
                            raw_text=raw_date,
                            confidence=b.get("confidence", 0.9),
                            extraction_method="keyword+regex",
                            source_block_index=i,
                        )

        # Strategy 3: for doc_date, first DD/MM/YYYY in blocks
        if is_doc_date:
            for i, b in enumerate(blocks):
                text = b.get("text", "")
                m = _DATE_DDMMYYYY_RE.search(text)
                if m:
                    raw_date = m.group(1)
                    normalized = normalize_date(raw_date)
                    if normalized:
                        return ExtractedEntity(
                            field_name=field_name,
                            value=normalized,
                            raw_text=raw_date,
                            confidence=b.get("confidence", 0.0) * 0.85,
                            extraction_method="regex_fallback",
                            source_block_index=i,
                        )

        return None

    def _extract_buyer_name(
        self, blocks: List[Dict], full_text: str
    ) -> Optional[ExtractedEntity]:
        """Extract buyer/customer company name.

        Strategy: text after ชื่อ: label.
        """
        m = _BUYER_LABELED_RE.search(full_text)
        if m:
            raw = m.group(1).strip()
            name = normalize_company_name(raw)
            if name:
                conf = self._find_block_confidence(blocks, raw)
                return ExtractedEntity(
                    field_name="buyer_name",
                    value=name,
                    raw_text=raw,
                    confidence=conf,
                    extraction_method="keyword+regex",
                )

        # Block-level search
        for i, b in enumerate(blocks):
            text = b.get("text", "")
            if text.startswith("ชื่อ"):
                after = text.split(":", 1)[-1].strip() if ":" in text else ""
                if not after:
                    after = text.replace("ชื่อ", "").strip(": ")
                if after and len(after) > 3:
                    return ExtractedEntity(
                        field_name="buyer_name",
                        value=normalize_company_name(after),
                        raw_text=text,
                        confidence=b.get("confidence", 0.0) * 0.9,
                        extraction_method="keyword+block",
                        source_block_index=i,
                    )
                # Maybe in next block
                if i + 1 < len(blocks):
                    next_text = blocks[i + 1].get("text", "").strip()
                    if next_text and len(next_text) > 3:
                        return ExtractedEntity(
                            field_name="buyer_name",
                            value=normalize_company_name(next_text),
                            raw_text=f"{text} {next_text}",
                            confidence=blocks[i + 1].get("confidence", 0.0) * 0.85,
                            extraction_method="keyword+adjacent",
                            source_block_index=i + 1,
                        )

        return None

    def _extract_buyer_tax_id(
        self, blocks: List[Dict], full_text: str
    ) -> Optional[ExtractedEntity]:
        """Extract buyer tax ID (usually not present in these docs).

        Falls back to the second 13-digit number if there are two.
        """
        # Collect all 13-digit numbers
        all_tids: List[Tuple[int, str, float]] = []
        for i, b in enumerate(blocks):
            text = b.get("text", "")
            digits = re.sub(r"\D", "", text)
            if len(digits) == 13 and not _PHONE_RE.search(text):
                all_tids.append((i, digits, b.get("confidence", 0.0)))

        # The seller tax ID is already extracted; buyer tax ID would be
        # the second one. But in these documents, buyer tax ID is rarely
        # shown separately. Return None unless we find a labeled one.
        return None

    def _extract_financials(
        self, blocks: List[Dict], full_text: str
    ) -> Tuple[
        Optional[ExtractedEntity],
        Optional[ExtractedEntity],
        Optional[ExtractedEntity],
        Optional[ExtractedEntity],
    ]:
        """Extract subtotal, VAT amount, VAT rate, and grand total.

        Strategy: find blocks that fuzzy-match finance keywords and
        extract the adjacent numeric value.
        """
        subtotal_ent: Optional[ExtractedEntity] = None
        vat_ent: Optional[ExtractedEntity] = None
        vat_rate_ent: Optional[ExtractedEntity] = None
        grand_total_ent: Optional[ExtractedEntity] = None

        # Match blocks to finance keywords
        for i, b in enumerate(blocks):
            text = b.get("text", "").strip()
            if not text:
                continue

            # Extract Thai-text part and numeric part
            numeric_part = re.findall(r"[\d,]+\.?\d*", text)
            # Extract VAT rate (X%)
            vat_m = _VAT_RATE_RE.search(text)

            # Check subtotal keywords
            for kw in FINANCE_KEYWORDS["subtotal"]:
                kw_part = re.sub(r"[\d.,%\(\)฿B/\-]+", "", text).strip()
                match = _best_keyword_match(kw_part, [kw], threshold=0.6)
                if match:
                    # Value might be in this block or the next
                    value = self._find_adjacent_amount(blocks, i, text)
                    if value is not None:
                        subtotal_ent = ExtractedEntity(
                            field_name="subtotal",
                            value=value,
                            raw_text=text,
                            confidence=b.get("confidence", 0.0),
                            extraction_method="keyword+amount",
                            source_block_index=i,
                        )
                    break

            # Check VAT keywords
            for kw in FINANCE_KEYWORDS["vat_amount"]:
                kw_part = re.sub(r"[\d.,%\(\)฿B/\-]+", "", text).strip()
                match = _best_keyword_match(kw_part, [kw], threshold=0.6)
                if match:
                    value = self._find_adjacent_amount(blocks, i, text)
                    if value is not None:
                        vat_ent = ExtractedEntity(
                            field_name="vat_amount",
                            value=value,
                            raw_text=text,
                            confidence=b.get("confidence", 0.0),
                            extraction_method="keyword+amount",
                            source_block_index=i,
                        )
                    if vat_m:
                        rate_str = vat_m.group(1)
                        try:
                            rate_val = float(rate_str)
                            vat_rate_ent = ExtractedEntity(
                                field_name="vat_rate",
                                value=rate_val / 100.0,
                                raw_text=rate_str,
                                confidence=0.95,
                                extraction_method="regex",
                                source_block_index=i,
                            )
                        except ValueError:
                            pass
                    break

            # Check grand total keywords
            for kw in FINANCE_KEYWORDS["grand_total"]:
                kw_part = re.sub(r"[\d.,%\(\)฿B/\-]+", "", text).strip()
                match = _best_keyword_match(kw_part, [kw], threshold=0.6)
                if match:
                    value = self._find_adjacent_amount(blocks, i, text)
                    if value is not None:
                        grand_total_ent = ExtractedEntity(
                            field_name="grand_total",
                            value=value,
                            raw_text=text,
                            confidence=b.get("confidence", 0.0),
                            extraction_method="keyword+amount",
                            source_block_index=i,
                        )
                    break

        return subtotal_ent, vat_ent, vat_rate_ent, grand_total_ent

    def _extract_line_items(
        self, table_data: Dict[str, Any]
    ) -> List[LineItem]:
        """Extract line items from table result data.

        Uses the structured table (header + body rows) from Phase 3.2.
        """
        items: List[LineItem] = []
        tables = table_data.get("tables", [])
        if not tables:
            return items

        # Use the largest table (primary)
        table = max(tables, key=lambda t: len(t.get("rows", [])))
        header_row_idx = table.get("header_row_index", 0)
        rows = table.get("rows", [])

        for row in rows:
            if row.get("row_index") == header_row_idx:
                continue

            cells = row.get("cells", [])
            if not cells:
                continue

            item = LineItem(row_index=row.get("row_index", 0))

            for cell in cells:
                if cell.get("is_header"):
                    continue
                field = cell.get("field_name")
                text = cell.get("text", "").strip()
                conf = cell.get("confidence", 0.0)

                if not text or not field:
                    continue

                if field == "sku":
                    item.sku = text
                    item.sku_confidence = conf
                elif field == "name":
                    # Apply text correction to product name
                    item.name = self.tp.correct_text(text)
                    item.name_confidence = conf
                elif field == "quantity":
                    item.quantity = parse_thai_number(text)
                    item.quantity_confidence = conf
                elif field == "unit":
                    item.unit = self.tp.correct_text(text)
                    item.unit_confidence = conf
                elif field == "unit_price":
                    item.unit_price = parse_thai_number(text)
                    item.unit_price_confidence = conf
                elif field == "total":
                    item.total = parse_thai_number(text)
                    item.total_confidence = conf

            if item.has_data:
                items.append(item)

        return items

    # ── Cross-validation ────────────────────────────────────────

    def _cross_validate(self, doc: ProcessedDocument) -> List[ValidationIssue]:
        """Cross-validate extracted entities for internal consistency.

        Checks:
        1. Tax ID: exactly 13 digits.
        2. Subtotal + VAT = grand_total (within tolerance).
        3. Line items sum ≈ subtotal (within tolerance).
        4. VAT rate consistency (VAT amount / subtotal ≈ rate).
        """
        issues: List[ValidationIssue] = []

        # 1. Tax ID format
        if doc.tax_id and doc.tax_id.value:
            tid = str(doc.tax_id.value)
            if len(tid) != 13 or not tid.isdigit():
                issues.append(ValidationIssue(
                    severity="error",
                    check_name="tax_id_format",
                    message=f"Tax ID '{tid}' is not 13 digits",
                    expected="13-digit numeric",
                    actual=tid,
                ))

        # 2. Subtotal + VAT = grand_total
        sub = doc.get_value("subtotal")
        vat = doc.get_value("vat_amount")
        gt = doc.get_value("grand_total")

        if sub is not None and vat is not None and gt is not None:
            expected_total = sub + vat
            if abs(expected_total - gt) / max(abs(gt), 1.0) > self.amount_tolerance:
                issues.append(ValidationIssue(
                    severity="warning",
                    check_name="total_crosscheck",
                    message=f"Subtotal({sub}) + VAT({vat}) = {expected_total:.2f} ≠ Grand Total({gt})",
                    expected=expected_total,
                    actual=gt,
                ))

        # 3. Line items sum ≈ subtotal
        if doc.line_items and sub is not None:
            items_sum = sum(
                li.total for li in doc.line_items
                if li.total is not None
            )
            if items_sum > 0 and abs(items_sum - sub) / max(abs(sub), 1.0) > self.amount_tolerance:
                issues.append(ValidationIssue(
                    severity="warning",
                    check_name="line_items_sum",
                    message=f"Sum of line item totals ({items_sum:.2f}) ≠ subtotal ({sub})",
                    expected=sub,
                    actual=items_sum,
                ))

        # 4. VAT rate consistency
        if sub is not None and vat is not None and vat > 0 and sub > 0:
            implied_rate = vat / sub
            if doc.vat_rate and doc.vat_rate.value:
                stated_rate = doc.vat_rate.value
                if abs(implied_rate - stated_rate) > 0.01:
                    issues.append(ValidationIssue(
                        severity="info",
                        check_name="vat_rate_consistency",
                        message=f"Implied VAT rate ({implied_rate:.4f}) ≠ stated ({stated_rate:.4f})",
                        expected=stated_rate,
                        actual=implied_rate,
                    ))

        return issues

    # ── Helpers ─────────────────────────────────────────────────

    def _find_adjacent_amount(
        self, blocks: List[Dict], idx: int, current_text: str
    ) -> Optional[float]:
        """Find a numeric amount in the current block or the next one.

        Finance keywords and their amounts are often in separate blocks
        (e.g. block N = "รวมทั้งสิ้น (B)", block N+1 = "29,325.45").
        Allows 0 values (valid for VAT = 0% documents).
        """
        # Try current block first
        for m in _AMOUNT_RE.finditer(current_text):
            val = parse_thai_number(m.group())
            if val is not None and val >= 0:
                return val

        # Try next block
        if idx + 1 < len(blocks):
            next_text = blocks[idx + 1].get("text", "")
            for m in _AMOUNT_RE.finditer(next_text):
                val = parse_thai_number(m.group())
                if val is not None and val >= 0:
                    return val

        return None

    def _find_block_confidence(
        self, blocks: List[Dict], search_text: str
    ) -> float:
        """Find the confidence of the block containing ``search_text``."""
        for b in blocks:
            if search_text in b.get("text", ""):
                return b.get("confidence", 0.0)
        return 0.85  # default

    # ── Evaluation ──────────────────────────────────────────────

    def _evaluate(
        self, results: List[ProcessedDocument], labels_dir: str
    ) -> BatchStats:
        """Evaluate extraction results against ground-truth labels."""
        stats = BatchStats()

        # Per-field accuracy tracking
        field_correct: Dict[str, int] = {}
        field_total: Dict[str, int] = {}
        numeric_correct: Dict[str, int] = {}
        numeric_total: Dict[str, int] = {}
        line_count_correct = 0
        line_count_total = 0

        # Line item field accuracy
        li_field_correct: Dict[str, int] = {}
        li_field_total: Dict[str, int] = {}

        # Per-variant stats
        variant_stats: Dict[str, Dict[str, Any]] = {}

        for result in results:
            if result.error:
                continue

            label_path = os.path.join(labels_dir, f"{result.doc_id}.json")
            if not os.path.exists(label_path):
                continue

            with open(label_path, "r", encoding="utf-8") as f:
                label = json.load(f).get("document", {})

            variant = result.degradation_variant or "unknown"
            if variant not in variant_stats:
                variant_stats[variant] = {
                    "count": 0,
                    "field_correct": {},
                    "field_total": {},
                }
            variant_stats[variant]["count"] += 1

            # Map extraction fields to label fields
            field_mapping = {
                "company_name": "seller_name",
                "tax_id": "seller_tax_id",
                "doc_type": "doc_type",
                "doc_number": "doc_number",
                "document_date": "doc_date",
                "due_date": "due_date",
                "buyer_name": "buyer_name",
                "grand_total": "grand_total",
                "vat_amount": "vat_amount",
                "subtotal": "subtotal",
            }

            for ext_field, label_field in field_mapping.items():
                ext_val = result.get_value(ext_field)
                label_val = label.get(label_field)

                if label_val is None:
                    continue

                # Normalize for comparison
                ext_norm = self._normalize_for_compare(ext_val, ext_field)
                label_norm = self._normalize_for_compare(label_val, ext_field)

                field_total[ext_field] = field_total.get(ext_field, 0) + 1
                variant_stats[variant]["field_total"][ext_field] = (
                    variant_stats[variant]["field_total"].get(ext_field, 0) + 1
                )

                if ext_norm is not None and ext_norm == label_norm:
                    field_correct[ext_field] = field_correct.get(ext_field, 0) + 1
                    variant_stats[variant]["field_correct"][ext_field] = (
                        variant_stats[variant]["field_correct"].get(ext_field, 0) + 1
                    )

                # Numeric accuracy (within tolerance)
                if ext_field in ("grand_total", "vat_amount", "subtotal"):
                    ext_num = parse_thai_number(str(ext_val)) if ext_val else None
                    label_num = float(label_val) if label_val else None
                    numeric_total[ext_field] = numeric_total.get(ext_field, 0) + 1
                    if (
                        ext_num is not None
                        and label_num is not None
                        and label_num != 0
                        and abs(ext_num - label_num) / abs(label_num) < self.amount_tolerance
                    ):
                        numeric_correct[ext_field] = numeric_correct.get(ext_field, 0) + 1

            # Line item count match
            label_items = label.get("items", [])
            if result.line_items or label_items:
                line_count_total += 1
                if len(result.line_items) == len(label_items):
                    line_count_correct += 1

                # Per-field line item accuracy (match by row index)
                for li_idx, (ext_item, label_item) in enumerate(
                    zip(result.line_items, label_items)
                ):
                    for field in ("sku", "quantity", "unit_price", "total"):
                        ext_val = getattr(ext_item, field, None)
                        label_val = label_item.get(field)

                        li_field_total[field] = li_field_total.get(field, 0) + 1

                        if field in ("quantity", "unit_price", "total"):
                            ext_num = parse_thai_number(str(ext_val)) if ext_val else None
                            label_num = float(label_val) if label_val else None
                            if (
                                ext_num is not None
                                and label_num is not None
                                and label_num != 0
                                and abs(ext_num - label_num) / abs(label_num) < 0.05
                            ):
                                li_field_correct[field] = li_field_correct.get(field, 0) + 1
                        else:
                            if ext_val is not None and str(ext_val).strip() == str(label_val).strip():
                                li_field_correct[field] = li_field_correct.get(field, 0) + 1

        # Compute accuracy
        for field in field_total:
            stats.field_accuracy[field] = round(
                field_correct.get(field, 0) / field_total[field], 4
            ) if field_total[field] > 0 else 0.0
            stats.field_coverage[field] = round(
                field_correct.get(field, 0) / field_total[field], 4
            )

        for field in numeric_total:
            stats.numeric_accuracy[field] = round(
                numeric_correct.get(field, 0) / numeric_total[field], 4
            ) if numeric_total[field] > 0 else 0.0

        # Line items
        if line_count_total > 0:
            stats.line_item_count_match = round(
                line_count_correct / line_count_total, 4
            )
        for field in li_field_total:
            stats.line_item_field_accuracy[field] = round(
                li_field_correct.get(field, 0) / li_field_total[field], 4
            ) if li_field_total[field] > 0 else 0.0

        # Per-variant breakdown
        for variant, vs in variant_stats.items():
            variant_acc = {}
            for field in vs["field_total"]:
                variant_acc[field] = round(
                    vs["field_correct"].get(field, 0) / vs["field_total"][field], 4
                ) if vs["field_total"][field] > 0 else 0.0
            stats.by_variant[variant] = {
                "count": vs["count"],
                "field_accuracy": variant_acc,
            }

        return stats

    def _normalize_for_compare(
        self, value: Any, field_name: str
    ) -> Optional[str]:
        """Normalize a value for comparison with ground truth."""
        if value is None:
            return None

        if field_name in ("grand_total", "vat_amount", "subtotal"):
            num = parse_thai_number(str(value)) if isinstance(value, str) else value
            if num is not None:
                return f"{num:.2f}"
            return None

        if field_name == "tax_id":
            return re.sub(r"\D", "", str(value))

        if field_name in ("document_date", "due_date"):
            return normalize_date(str(value))

        # Collapse whitespace for text fields (company names, etc.)
        return " ".join(str(value).strip().split())
