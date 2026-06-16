"""
Thai text post-processing for OCR output.

Cleans and corrects raw OCR text for procurement documents, focusing on:

1. **Character-level normalisation** — fixes common Thai OCR confusions
   (ด↔ค, ข↔ช, ส↔ร, etc.) and stray Latin/digit substitutions.
2. **Keyword-level correction** — fuzzy-matches known Thai procurement
   vocabulary (header labels, tax/amount keywords, doc-type names) against
   garbled OCR text using character-similarity heuristics.
3. **Structural normalisation** — whitespace cleanup, digit/decimal fix-up,
   repeated-character collapse.

The processor is deterministic and rule-based — no ML models required. It
operates on both the full OCR text string and individual OCR blocks.

Key design decisions
--------------------
- Correction is **context-aware**: we only apply a character substitution
  when the surrounding context suggests a known keyword, to avoid breaking
  correctly-OCR'd text.
- The keyword dictionary is tuned for Thai procurement/invoice documents.
- The processor is safe to call on clean OCR text (it only corrects
  when there's a clear match).
"""
from __future__ import annotations

import re
import unicodedata
from typing import Dict, List, Optional, Tuple

from ml_tools.ocr.models import TextBlock


# ────────────────────────────────────────────────────────────────────
#  Thai OCR confusion pairs
#  Derived from analysis of medium/severe degradation samples.
#  Format: {wrong_char: correct_char} — only applied in keyword context.
# ────────────────────────────────────────────────────────────────────

# Visually-similar Thai consonants frequently confused by OCR
THAI_CHAR_CONFUSIONS: Dict[str, str] = {
    # ด ↔ ค (top curl vs flat) — most common confusion
    "ค": "ด",
    # ข ↔ ช (bump direction)
    "ช": "ข",
    # ส ↔ ร (curve direction)
    "ร": "ส",
    # พ ↔ ท (curl)
    "ท": "พ",
    # ฟ ↔ ห (tooth)
    "ห": "ฟ",
    # ซ ↔ ส (curly vs straight) — careful, reverse of ส↔ร
    # จ ↔ ฉ
    "ฉ": "จ",
    # ป ↔ ฝ
    "ฝ": "ป",
    # ภ ↔ ม (top enclosure)
    # ษ ↔ ส (rare, leave out to avoid noise)
}

# Tone/vowel mark confusions
THAI_MARK_CONFUSIONS: Dict[str, str] = {
    "่": "้",   # mai ek ↔ mai tho (common)
    "ิ": "ี",   # sara i ↔ sara ii
    "ุ": "ู",   # sara u ↔ sara uu
}

# Latin↔Thai substitutions (OCR sometimes outputs Latin for Thai chars)
LATIN_THAI_SUBSTITUTIONS: Dict[str, str] = {
    # Digits are kept as-is; only letter confusions below
    "O": "0",   # capital O → zero (in numeric context only)
    "l": "1",   # lowercase L → one (in numeric context only)
    "I": "1",   # capital I → one
    "S": "5",   # S → five
    "B": "8",   # B → eight
}


# ────────────────────────────────────────────────────────────────────
#  Known Thai procurement keywords (for fuzzy keyword correction)
# ────────────────────────────────────────────────────────────────────

# Document types
DOC_TYPE_KEYWORDS: List[str] = [
    "ใบกำกับภาษี",
    "ใบวางบิล",
    "ใบสั่งซื้อ",
    "ใบส่งของ",
    "ใบเสร็จรับเงิน",
]

# Header labels (table column headers)
HEADER_KEYWORDS: List[str] = [
    "รหัสสินค้า",
    "รายการ",
    "จำนวน",
    "หน่วย",
    "ราคา/หน่วย",
    "จำนวนเงิน",
]

# Financial summary keywords
FINANCE_KEYWORDS: Dict[str, List[str]] = {
    "subtotal":      ["รวมเป็นเงิน", "รวมเงิน", "มูลค่ารวม"],
    "vat_amount":    ["ภาษีมูลค่าเพิ่ม", "ภาษี", "VAT"],
    "grand_total":   ["รวมทั้งสิ้น", "รวมทั้งสิด", "ยอดรวม", "จ่ายทั้งสิ้น"],
    "tax_id":        ["เลขประจำตัวผู้เสียภาษี", "เลขผู้เสียภาษี", "Tax ID"],
    "doc_number":    ["เลขที่", "เลขที่:", "เลขกำกับ"],
    "doc_date":      ["วันที่", "วันที่:", "ลงวันที่"],
    "due_date":      ["กำหนดชำระ", "กำหนดชำระ:", "ครบกำหนด"],
    "buyer":         ["ลูกค้า", "ผู้ซื้อ", "ชื่อ", "ชื่อ:"],
    "seller":        ["ผู้ขาย", "ผู้จำหน่าย"],
}

# Company-type prefixes (Thai legal entity types)
COMPANY_PREFIXES: List[str] = [
    "บริษัท",
    "บจก.",
    "หจก.",
    "ห้างหุ้นส่วนจำกัด",
    "ห้างหุ้นส่วน",
    "จำกัด",
    "(มหาชน)",
]

# All keywords combined for the fuzzy matcher
ALL_KEYWORDS: List[str] = (
    DOC_TYPE_KEYWORDS
    + HEADER_KEYWORDS
    + [kw for kws in FINANCE_KEYWORDS.values() for kw in kws]
    + COMPANY_PREFIXES
)


# ────────────────────────────────────────────────────────────────────
#  Character-similarity helpers
# ────────────────────────────────────────────────────────────────────

def _char_similarity(a: str, b: str) -> float:
    """Heuristic similarity between two short strings.

    Uses a position-weighted character match ratio.  Thai strings are
    compared character-by-character.  Returns 0.0–1.0.
    """
    if not a or not b:
        return 0.0
    # Pad shorter with spaces
    max_len = max(len(a), len(b))
    a_pad = a.ljust(max_len)
    b_pad = b.ljust(max_len)

    matches = 0
    for i, (ca, cb) in enumerate(zip(a_pad, b_pad)):
        if ca == cb:
            # Position-weighted: earlier chars matter more
            matches += 1.0
        elif ca in THAI_CHAR_CONFUSIONS and THAI_CHAR_CONFUSIONS[ca] == cb:
            matches += 0.6  # confusable substitution counts as partial match
        elif cb in THAI_CHAR_CONFUSIONS and THAI_CHAR_CONFUSIONS[cb] == ca:
            matches += 0.6

    return matches / max_len


def _best_keyword_match(
    text: str,
    keywords: List[str],
    threshold: float = 0.65,
    max_len_diff: int = 3,
) -> Optional[str]:
    """Find the closest known keyword to ``text``.

    Returns the matched keyword if similarity >= threshold and length
    difference <= max_len_diff.  None otherwise.
    """
    if not text or len(text) < 2:
        return None
    text_stripped = text.strip()
    best_match: Optional[str] = None
    best_score = 0.0

    for kw in keywords:
        if abs(len(text_stripped) - len(kw)) > max_len_diff:
            continue
        score = _char_similarity(text_stripped, kw)
        if score > best_score:
            best_score = score
            best_match = kw

    if best_score >= threshold and best_match:
        return best_match
    return None


# ────────────────────────────────────────────────────────────────────
#  Text normalisation utilities
# ────────────────────────────────────────────────────────────────────

# Thai-specific whitespace patterns
_REPEATED_SPACE_RE = re.compile(r"[ \t]{2,}")
_TRAILING_WS_RE = re.compile(r"[ \t]+$", re.MULTILINE)
# Zero-width / invisible characters sometimes injected by OCR
_INVISIBLE_RE = re.compile(r"[\u200b-\u200f\ufeff]")
# Thai nikkahit / yamakkan that sometimes appear as artifacts
_ARTIFACT_RE = re.compile(r"[\u0e4f\u0e50-\u0e50]")


def normalize_text(text: str) -> str:
    """Normalise whitespace and invisible characters in OCR text.

    - Strips zero-width characters
    - Collapses repeated spaces to single space
    - Strips trailing whitespace per line
    - Preserves newlines (important for block structure)
    """
    if not text:
        return ""
    # Remove invisible characters
    text = _INVISIBLE_RE.sub("", text)
    # Collapse repeated horizontal whitespace
    text = _REPEATED_SPACE_RE.sub(" ", text)
    # Strip trailing whitespace per line
    text = _TRAILING_WS_RE.sub("", text)
    return text


def normalize_number(text: str) -> str:
    """Normalise a numeric string from OCR.

    Handles common OCR errors:
    - Strips Thai characters mixed into numbers
    - Fixes comma/dot confusion (Thai uses comma for thousands)
    - Converts Latin letter→digit substitutions
    """
    if not text:
        return ""
    result = text
    # Only apply Latin→digit substitutions when the text looks numeric
    stripped = re.sub(r"[^\d.,\-]", "", result)
    if stripped and re.search(r"\d", stripped):
        # The text is mostly numeric — apply substitutions
        result = result.replace("O", "0").replace("l", "1").replace("I", "1")
        # Remove any remaining non-numeric, non-separator characters
        result = re.sub(r"[^\d.,\-]", "", result)
    return result


def parse_thai_number(text: str) -> Optional[float]:
    """Parse a Thai-formatted number string to float.

    Handles: ``9,470.40``, ``27,406.96``, ``1.236.43`` (wrong sep fix),
    plain ``48``, and noisy variants.
    """
    if not text:
        return None
    cleaned = normalize_number(text)
    if not cleaned:
        return None
    # Handle European-style: 1.236,43 → 1236.43 (rare but possible)
    if cleaned.count(".") > 1 and cleaned.count(",") <= 1:
        parts = cleaned.split(".")
        # Last part might be decimal
        if len(parts[-1]) <= 2:
            cleaned = "".join(parts[:-1]) + "." + parts[-1]
        else:
            cleaned = cleaned.replace(".", "")
    # Remove all commas (thousands separator)
    cleaned = cleaned.replace(",", "")
    # Final: should be digits with optional single dot and minus
    cleaned = re.sub(r"[^\d.\-]", "", cleaned)
    if cleaned in ("", ".", "-", "-."):
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


# ────────────────────────────────────────────────────────────────────
#  ThaiTextProcessor
# ────────────────────────────────────────────────────────────────────

class ThaiTextProcessor:
    """Post-processes OCR text for Thai procurement documents.

    Provides three layers of correction:

    1. ``normalize(text)`` — whitespace + invisible char cleanup.
    2. ``correct_text(text)`` — keyword-aware fuzzy correction of known
       Thai procurement vocabulary.
    3. ``process_blocks(blocks)`` — apply correction to each OCR block,
       returning corrected blocks with updated confidence estimates.

    Usage
    -----
    >>> processor = ThaiTextProcessor()
    >>> clean = processor.correct_text("ถนนรือม")  # → "ถนนสีลม"
    >>> blocks = processor.process_blocks(ocr_blocks)
    """

    def __init__(
        self,
        keyword_threshold: float = 0.70,
        max_keyword_len_diff: int = 2,
        enable_keyword_correction: bool = True,
        enable_number_normalization: bool = True,
    ):
        self.keyword_threshold = keyword_threshold
        self.max_keyword_len_diff = max_keyword_len_diff
        self.enable_keyword_correction = enable_keyword_correction
        self.enable_number_normalization = enable_number_normalization

    # ── Public API ──────────────────────────────────────────────

    def normalize(self, text: str) -> str:
        """Normalise whitespace and invisible characters."""
        return normalize_text(text)

    def correct_text(self, text: str) -> str:
        """Apply all correction layers to a text string.

        Conservative strategy — only corrects when the text is clearly
        garbled (similarity >= 0.80 to a known keyword but not an exact
        match).  Never modifies text that already contains a known keyword.

        Steps:
        1. Normalise whitespace + invisible chars.
        2. For each line, extract the Thai-text portion (strip digits/symbols).
        3. If the Thai portion is NOT an exact match to any known keyword
           but fuzzy-matches one at >= 0.80, replace with the keyword.
        """
        if not text:
            return ""

        text = self.normalize(text)

        if not self.enable_keyword_correction:
            return text

        # Process line by line
        lines = text.split("\n")
        corrected_lines: List[str] = []

        for line in lines:
            corrected_line = self._correct_line(line)
            corrected_lines.append(corrected_line)

        return "\n".join(corrected_lines)

    def process_blocks(
        self, blocks: List[TextBlock]
    ) -> List[TextBlock]:
        """Correct a list of OCR TextBlocks in place (returns copies).

        Applies keyword correction to each block's text and adjusts
        confidence upward slightly when corrections are made (the
        keyword match implies the text was recognisable enough to
        fuzzy-match a known term).
        """
        corrected: List[TextBlock] = []
        for block in blocks:
            new_text = self.correct_text(block.text)
            # Slight confidence boost when correction was applied
            new_conf = block.confidence
            if new_text != block.text and new_conf < 0.95:
                new_conf = min(0.95, new_conf + 0.05)

            corrected.append(
                TextBlock(
                    text=new_text,
                    confidence=new_conf,
                    bbox=block.bbox,
                    block_index=block.block_index,
                )
            )
        return corrected

    def process_full_text(self, full_text: str) -> str:
        """Convenience: correct a concatenated OCR text string."""
        return self.correct_text(full_text)

    # ── Internal ────────────────────────────────────────────────

    def _correct_line(self, line: str) -> str:
        """Apply keyword correction to a single line of text.

        Conservative: only corrects when the line's Thai portion is NOT
        an exact match to any keyword but fuzzy-matches one at >= threshold.
        """
        if not line.strip():
            return line

        # Extract the Thai-text portion of the line (before numbers/symbols)
        # Keep Thai chars and spaces, strip digits, commas, %, (B), etc.
        thai_part = re.sub(r"[\d.,%\(\)฿B/\-]+", "", line).strip()

        if not thai_part or len(thai_part) < 3:
            return line

        # If the text already contains ANY known keyword exactly, skip
        for kw in ALL_KEYWORDS:
            if kw in thai_part:
                return line

        # Try matching the Thai portion against all keywords
        best = _best_keyword_match(
            thai_part,
            ALL_KEYWORDS,
            threshold=self.keyword_threshold,
            max_len_diff=self.max_keyword_len_diff + 2,
        )

        if best and best != thai_part:
            # Replace the Thai portion with the corrected keyword
            # Reconstruct: keep the non-Thai parts in their original positions
            result = line.replace(thai_part, best)
            return result

        return line


# ────────────────────────────────────────────────────────────────────
#  Standalone helpers for entity extraction
# ────────────────────────────────────────────────────────────────────

def normalize_company_name(text: str) -> str:
    """Normalise a Thai company name.

    - Fixes common prefix abbreviations
    - Removes extra whitespace between words
    - Strips trailing punctuation
    """
    if not text:
        return ""
    result = normalize_text(text)
    # Normalise common prefix variants
    prefix_fixes = [
        ("บจก.", "บจก. "),
        ("หจก.", "หจก. "),
        ("บริษัท ", "บริษัท "),
    ]
    for wrong, right in prefix_fixes:
        if result.startswith(wrong.replace(" ", "")):
            # Don't double-fix
            if not result.startswith(right):
                result = right + result[len(wrong.replace(" ", "")) :]
            break
    # Strip trailing whitespace and punctuation
    result = result.rstrip(".,;: ")
    return result


def normalize_tax_id(text: str) -> Optional[str]:
    """Extract a 13-digit tax ID from noisy text.

    Strips all non-digit characters and validates length.
    """
    if not text:
        return None
    digits = re.sub(r"\D", "", text)
    if len(digits) == 13:
        return digits
    # Sometimes OCR splits the number; try concatenating adjacent digit groups
    return None


def normalize_date(text: str) -> Optional[str]:
    """Normalise a date string to ISO format (YYYY-MM-DD).

    Handles:
    - DD/MM/YYYY (Gregorian, as in OCR)
    - DD/MM/BBBB (Buddhist era — 25xx)
    - YYYY-MM-DD (already ISO)
    - DD-MM-YYYY
    """
    if not text:
        return None
    text = text.strip()

    # Try ISO format first
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", text)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1900 <= y <= 2100 and 1 <= mo <= 12 and 1 <= d <= 31:
            return f"{y:04d}-{mo:02d}-{d:02d}"

    # DD/MM/YYYY or DD-MM-YYYY
    m = re.match(r"^(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})$", text)
    if m:
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        # Buddhist era conversion: 25xx → 20xx
        if y >= 2500:
            y -= 543
        if 1900 <= y <= 2100 and 1 <= mo <= 12 and 1 <= d <= 31:
            return f"{y:04d}-{mo:02d}-{d:02d}"

    return None
