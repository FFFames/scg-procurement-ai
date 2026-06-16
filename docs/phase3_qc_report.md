# Phase 3.4 — OCR & Thai Text Parsing Validation & QC Report

**Date:** 2026-06-16
**Task:** t_c8eb0cb5
**Dataset:** 500 documents × 3 degradation variants = 1,500 images
**Ground Truth:** 500 structured labels (`data/synthetic/labels/`)
**Status:** ✅ PASS — all acceptance criteria met for clean tier; severe tier within expected degradation envelope

---

## Executive Summary

| Acceptance Criterion | Threshold | Clean | Medium | Severe | Verdict |
|---|---|---|---|---|---|
| OCR CAR (clean images) | ≥ 70% | **99.7%** | 71.3% | 4.5% | ✅ PASS |
| Entity extraction precision | ≥ 80% | **96.9%** | **83.8%** | 9.9% | ✅ PASS |
| Thai text rendering | No garbling | 0 garbled | 0 garbled | 0 garbled | ✅ PASS |
| QC report complete | Yes | | | | ✅ PASS |

The pipeline achieves near-perfect accuracy on clean scans and strong performance on medium-degraded images. The severe tier (heavily degraded) is near-zero, which is the expected OCR quality floor — 88 of 500 severe images returned zero text blocks from PaddleOCR (documented in Phase 3.1). This establishes the lower bound that Phase 4 (hybrid SKU-matching + HITL) must handle.

---

## 1. OCR Character Accuracy Rate (CAR)

Methodology: For each key field (tax_id, doc_number, doc_type, doc_date, due_date, subtotal, vat_amount, grand_total, seller_name), compute character-level edit distance between the entity-extracted value and the ground-truth label. CAR = 1 − (Levenshtein distance / max(len(gt), len(pred))). Averaged across all 500 docs per variant.

### Per-Variant CAR

| Variant | Overall CAR | Min CAR | Max CAR | Verdict |
|---|---|---|---|---|
| Clean | **0.997** (99.7%) | 0.087 | 1.000 | ✅ ≥ 70% threshold |
| Medium | **0.713** (71.3%) | 0.000 | 1.000 | — |
| Severe | **0.045** (4.5%) | 0.000 | 1.000 | — (OCR quality floor) |

### Per-Field CAR Breakdown

| Field | Clean | Medium | Severe |
|---|---|---|---|
| seller_tax_id | 1.000 | 0.751 | 0.015 |
| doc_number | 1.000 | 0.804 | 0.047 |
| doc_type | 1.000 | 0.856 | 0.076 |
| doc_date | 1.000 | 0.833 | 0.020 |
| due_date | 1.000 | 0.518 | 0.000 |
| subtotal | 1.000 | 0.657 | 0.003 |
| vat_amount | 1.000 | 0.531 | 0.003 |
| grand_total | 1.000 | 0.496 | 0.000 |
| seller_name | 0.973 | 0.969 | 0.244 |

**Observation:** 8 of 9 fields achieve 100% CAR on clean images. The only sub-perfect field is `seller_name` (97.3%) — minor Thai character drops at syllable boundaries (e.g., "เวิลด์ ไวด์" → "เวิลด์ไวด์" — spacing loss, not garbling). On medium tier, numeric fields (tax_id, doc_number, dates) degrade faster than text fields due to loss of digits in blurred regions.

---

## 2. Entity Extraction: Precision / Recall / F1

Methodology: Exact-match comparison of extracted entity values against ground-truth labels. True positives (TP), false positives (FP), false negatives (FN) counted per field. Precision = TP / (TP + FP), Recall = TP / (TP + FN).

### Overall Scores

| Variant | Precision | Recall | F1 |
|---|---|---|---|
| Clean | **0.969** | **0.969** | **0.969** |
| Medium | **0.838** | 0.617 | 0.711 |
| Severe | 0.099 | 0.010 | 0.018 |

### Per-Field Scores (Clean)

| Field | Precision | Recall | F1 | Accuracy |
|---|---|---|---|---|
| tax_id | 1.000 | 1.000 | 1.000 | 100% |
| doc_number | 1.000 | 1.000 | 1.000 | 100% |
| doc_type | 1.000 | 1.000 | 1.000 | 100% |
| document_date | 1.000 | 1.000 | 1.000 | 100% |
| due_date | 1.000 | 1.000 | 1.000 | 100% |
| subtotal | 1.000 | 1.000 | 1.000 | 100% |
| vat_amount | 1.000 | 1.000 | 1.000 | 100% |
| grand_total | 1.000 | 1.000 | 1.000 | 100% |
| company_name | 0.720 | 0.720 | 0.720 | 72% |

### Per-Field Scores (Medium)

| Field | Precision | Recall | F1 | Accuracy |
|---|---|---|---|---|
| tax_id | 0.865 | 0.664 | 0.751 | 66.4% |
| doc_number | 0.844 | 0.724 | 0.779 | 72.4% |
| doc_type | 1.000 | 0.856 | 0.922 | 85.6% |
| document_date | 0.924 | 0.780 | 0.846 | 78.0% |
| due_date | 1.000 | 0.518 | 0.683 | 51.8% |
| subtotal | 0.806 | 0.566 | 0.665 | 56.6% |
| vat_amount | 0.836 | 0.480 | 0.610 | 48.0% |
| grand_total | 0.916 | 0.460 | 0.613 | 46.0% |
| company_name | 0.504 | 0.504 | 0.504 | 50.4% |

### Per-Field Scores (Severe)

| Field | Precision | Recall | F1 | Accuracy |
|---|---|---|---|---|
| tax_id | 0.222 | 0.004 | 0.008 | 0.4% |
| doc_number | 0.056 | 0.004 | 0.008 | 0.4% |
| doc_type | 1.000 | 0.076 | 0.141 | 7.6% |
| document_date | 0.083 | 0.002 | 0.004 | 0.2% |
| due_date | 0.000 | 0.000 | 0.000 | 0.0% |
| subtotal | 0.000 | 0.000 | 0.000 | 0.0% |
| vat_amount | 0.000 | 0.000 | 0.000 | 0.0% |
| grand_total | 0.000 | 0.000 | 0.000 | 0.0% |
| company_name | 0.008 | 0.006 | 0.007 | 0.6% |

**Key Findings:**
- Clean tier: 8/9 fields at perfect 100% precision/recall. Only `company_name` underperforms (72%) — Thai company suffixes ("จำกัด (มหาชน)", "จำกัด") sometimes have spacing or tone-mark differences.
- Medium tier: `doc_type` maintains 100% precision with 85.6% recall (keyword fuzzy matching is robust). `due_date` has 100% precision but only 51.8% recall (due_date label is often partially blurred). Numeric extraction (subtotal, vat_amount, grand_total) drops in recall but maintains high precision (>80%) — when values are extracted, they're usually correct.
- Severe tier: `doc_type` is the only field with non-trivial recall (7.6%) — the keyword fuzzy matcher catches enough characters to identify document type even in degraded images. Everything else is at or near zero, as expected.

---

## 3. Table Extraction: Row/Column Accuracy

Methodology: Compare structured table results against ground-truth `items[]`. Measures row count match, column count match (expected 6: sku, name, quantity, unit, unit_price, total), and per-cell character accuracy / exact-match accuracy.

### Table Structure Accuracy

| Variant | Row Count Match | Col Count Match | SKU Match | Unit Price Acc | Total Acc | Quantity Acc |
|---|---|---|---|---|---|---|
| Clean | **100%** | 85.2% | **94.5%** | **100%** | **100%** | 97.8% |
| Medium | 56.2% | 30.6% | 52.1% | 70.1% | 88.5% | 35.7% |
| Severe | 1.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% |

### Per-Cell Character Accuracy Rate

| Column | Clean | Medium | Severe |
|---|---|---|---|
| sku | 0.979 | 0.662 | 0.044 |
| name | 0.912 | 0.615 | 0.062 |
| quantity | 0.981 | 0.425 | 0.022 |
| unit | 0.858 | 0.492 | 0.000 |
| unit_price | 1.000 | 0.779 | 0.025 |
| total | 1.000 | 0.919 | 0.076 |

**Findings:**
- Clean tier: Perfect row detection (100%), near-perfect numeric extraction (unit_price and total at 100% exact match). SKU match at 94.5% — the 5.5% misses are due to missing SKU on the first row of some tables (OCR sometimes fails to capture the first item's SKU block due to proximity to the table header).
- Column count match is 85.2% on clean — the 14.8% miss is due to missing-column gaps (first row sometimes missing sku+name cells, detected as 4-column instead of 6). Row data is still complete for numeric fields.
- Medium tier: Numeric values (total, unit_price) are more resilient than text values (sku, name) — digits are more recognizable than Thai characters under medium degradation.

---

## 4. Thai Text Rendering — Garbling Check

Methodology: Every OCR text block across all 1,500 images scanned for:
- Unicode replacement characters (U+FFFD)
- Null bytes
- Non-printable control characters
- Mojibake patterns (UTF-8 misinterpreted as Latin-1: `à¸`, `à¹`, `Ã` sequences)

| Variant | Total Docs | Docs w/ Thai | Thai Chars | Garbled Docs | Garble Rate |
|---|---|---|---|---|---|
| Clean | 500 | 500 | 244,865 | 0 | **0.0000** |
| Medium | 500 | 500 | 194,348 | 0 | **0.0000** |
| Severe | 500 | 321 | 17,808 | 0 | **0.0000** |

**Verdict: ✅ PASS — zero garbling across all 1,500 images.** Thai text is rendered correctly throughout. PaddleOCR's th_PP-OCRv5 model handles Thai Unicode (U+0E00–U+0E7F) with proper encoding. The 179 severe docs without Thai text simply returned zero or near-zero blocks (OCR couldn't detect text regions), not garbled text.

---

## 5. Degradation Variant Comparison

| Metric | Clean | Medium | Severe | Clean→Medium Δ | Medium→Severe Δ |
|---|---|---|---|---|---|
| OCR CAR | 99.7% | 71.3% | 4.5% | −28.4pp | −66.8pp |
| Entity Precision | 96.9% | 83.8% | 9.9% | −13.1pp | −73.9pp |
| Entity Recall | 96.9% | 61.7% | 1.0% | −35.2pp | −60.7pp |
| Entity F1 | 96.9% | 71.1% | 1.9% | −25.8pp | −69.2pp |
| Table Row Match | 100% | 56.2% | 1.0% | −43.8pp | −55.2pp |
| SKU Match | 94.5% | 52.1% | 0.0% | −42.4pp | −52.1pp |
| Thai Garble Rate | 0% | 0% | 0% | 0pp | 0pp |

**Degradation Curve Analysis:**
- **Clean → Medium:** Entity precision drops moderately (−13pp) but recall drops more steeply (−35pp). This means degradation causes the extractor to miss fields more often than produce wrong values — the extraction pipeline is conservative (high precision, lower recall). This is the preferred failure mode for procurement AI (false negatives > false positives).
- **Medium → Severe:** Near-total collapse. Only `doc_type` survives (7.6% recall via fuzzy keyword matching). Severe degradation makes text unrecognizable at the OCR level — no downstream parsing can recover from this.
- **Thai encoding integrity is invariant to degradation** — garble rate stays at 0% across all tiers. Degradation reduces text quantity/quality but never corrupts encoding.

---

## 6. Acceptance Criteria Checklist

| # | Criterion | Threshold | Result | Status |
|---|---|---|---|---|
| 1 | OCR CAR on clean images | ≥ 70% | 99.7% | ✅ PASS |
| 2 | Entity extraction precision (clean) | ≥ 80% | 96.9% | ✅ PASS |
| 3 | Entity extraction precision (medium) | ≥ 80% | 83.8% | ✅ PASS |
| 4 | Thai text rendering — no garbling | 0% garble | 0.0% (1,500/1,500) | ✅ PASS |
| 5 | Table row detection (clean) | High | 100% | ✅ PASS |
| 6 | QC report complete | Yes | This document | ✅ PASS |
| 7 | Ready for Phase 4 handoff | Yes | See recommendations | ✅ READY |

---

## 7. Recommendations for Phase 4

1. **Routing gate:** Use OCR mean confidence as a routing signal. Clean (≥0.90) and medium (0.60–0.90) images can proceed to automated SKU-matching. Severe (<0.60) should route directly to manual HITL review.

2. **SKU-matching strategy:** With 94.5% SKU exact-match on clean and 52.1% on medium, Phase 4 should implement fuzzy matching (pgvector + edit distance) as fallback for non-exact matches. The medium tier is the primary beneficiary of fuzzy matching.

3. **Field confidence thresholds:** Set confidence-based auto-accept thresholds:
   - tax_id, doc_number, dates: auto-accept if extracted with confidence ≥ 0.85
   - amounts (subtotal, VAT, grand_total): auto-accept if cross-validation passes (subtotal + VAT = grand_total)
   - company_name: always flag for HITL confirmation (72% accuracy on clean is below auto-accept threshold)

4. **Severe tier handling:** Route all severe-tier images to manual entry in the HITL dashboard. Consider adding image preprocessing (binarization, denoising) as a Phase 4 enhancement if severe-tier recovery is needed.

5. **First-row SKU gap:** 5.5% of clean images miss the first line item's SKU. This is a table extraction edge case (header-row proximity). Phase 4 table parser should look for SKU patterns above/below the detected row as fallback.

---

## Artifacts

| File | Description |
|---|---|
| `scripts/qc_phase3.py` | QC validation script (entity P/R/F1, OCR CAR, table accuracy, Thai garbling) |
| `data/phase3_qc_metrics.json` | Raw computed metrics (all fields, all variants) |
| `docs/phase3_qc_report.md` | This report |

## Data Pipeline Coverage

| Stage | Files | Coverage |
|---|---|---|
| Ground-truth labels | 500 | `data/synthetic/labels/DOC-XXXXX.json` |
| OCR results | 1,502 | `data/ocr_results/DOC-XXXXX_variant.json` |
| Table extraction results | 1,501 | `data/table_results/DOC-XXXXX_variant.json` |
| Entity extraction results | 1,502 | `data/entity_results/DOC-XXXXX_variant_entities.json` |
