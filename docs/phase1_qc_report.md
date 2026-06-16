# Phase 1.3 — Dataset Validation & QC Report

**Generated:** 2026-06-15 16:53:23 UTC
**Overall Result:** ✅ PASS
**Checks Run:** 12 | **Passed:** 12 | **Failed:** 0
**Elapsed:** 0.6s

---

## 1. Executive Summary

This report documents the quality-control validation of the Phase 1 synthetic dataset
for the SCG Procurement AI pipeline. The dataset consists of 500 generated
Thai procurement-document PDFs, each degraded into 3 variants
(clean, medium, severe), producing 1500 PNG images for OCR training.

All checks passed. The dataset is **READY** for Phase 2 ingestion.

---

## 2. Dataset Overview

| Component | Count | Expected | Status |
|---|---|---|---|
| PDFs (raw_pdfs/) | 500 | 500 | ✅ |
| Degraded images (images/) | 1500 | 1500 | ✅ |
| Metadata JSON (metadata/) | 1500 | 1500 | ✅ |
| Ground-truth labels (labels/) | 500 | 500 | ✅ |

### Image Properties

| Property | Value |
|---|---|
| Resolution | 1654×2339 px |
| DPI | 200 |
| Format | PNG (lossless) |
| Variants | clean, medium, severe |

---

## 3. Validation Checks

| # | Check | Result | Details |
|---|---|---|---|
| 1 | File counts | ✅ | PDFs=500/500✓ | PNG images=1500/1500✓ | Metadata JSON=1500/1500✓ | Label JSON=500/500✓ |
| 2 | Pydantic label validation (DocumentLabel) | ✅ | 500/500 labels valid |
| 3 | Metadata schema validation (1,500 files) | ✅ | 1500/1500 metadata valid |
| 4 | mapping.json integrity | ✅ | 1500 records | 0 missing images | 0 missing metadata |
| 5 | Variant distribution (500×3) | ✅ | clean=500/500 | medium=500/500 | severe=500/500 | 500 unique docs |
| 6 | Cross-reference (PDF↔images↔labels) | ✅ | PDFs in mapping: 500/500 | PDFs with labels: 500/500 | orphan PDFs: 0 | orphan labels: 0 |
| 7 | Degradation tier escalation | ✅ | Avg degradation count: clean=2.0, medium=5.0, severe=6.0 | severe with ≥5 types: 500/500 |
| 8 | Image corruption spot-check (30 random) | ✅ | 30/30 sampled images valid PNG |
| 9 | PDF integrity spot-check (10 random) | ✅ | 10/10 sampled PDFs valid |
| 10 | Thai font rendering (20 PDFs) | ✅ | 20/20 PDFs contain correct Thai text (48–57% Thai chars) |
| 11 | Label cross-check (20 PDFs) | ✅ | 20/20 extracted text matches ground-truth labels |
| 12 | Degradation tier pixel analysis | ✅ | Entropy: clean=2.35 < medium=5.21 < severe=5.94; Edges: clean=39.3 > severe=17.4 |

---

## 4. Variant Distribution

| Variant | Count | Expected |
|---|---|---|
| clean | 500 | 500 |
| medium | 500 | 500 |
| severe | 500 | 500 |

### Degradation Type Frequency per Variant

| Degradation Type | Clean | Medium | Severe |
|---|---|---|---|
| fold_lines | 0 | 0 | 500 |
| gaussian_noise | 500 | 500 | 500 |
| ink_bleed | 0 | 500 | 500 |
| motion_blur | 0 | 500 | 500 |
| paper_texture | 500 | 500 | 500 |
| perspective_warp | 0 | 500 | 500 |

---

## 5. Ground-Truth Label Statistics (100-doc sample)

| Metric | Min | Max | Mean |
|---|---|---|---|
| Grand total (THB) | 1892.65 | 1389853.53 | 389140.78 |
| Items per document | 3 | 12 | 7.6 |

### Document Types in Sample

- ใบสั่งซื้อ: 23
- ใบวางบิล: 22
- ใบส่งของ: 20
- ใบเสร็จรับเงิน: 19
- ใบกำกับภาษี: 16

---

## 6. Pydantic Validation Details

All 500 ground-truth labels were validated against the `DocumentLabel` Pydantic model,
which includes `ProcurementDocument` (nested) with:
- `LineItem.total` cross-check: `abs(total - quantity * unit_price) ≤ 0.02`
- `ProcurementDocument.grand_total` cross-check: `abs(grand_total - subtotal - vat_amount) ≤ 0.02`
- `ProcurementDocument.vat_amount` cross-check: `abs(vat_amount - subtotal * vat_rate) ≤ 0.02`
- Tax ID length validation: exactly 13 characters
- At least 1 line item required per document

---

## 7. Visual Verification (Thai Font & Pixel Analysis)

### Thai Font Rendering

20 random PDFs were selected for text extraction via PyMuPDF. All 20 contained
correctly rendered Thai text (48–57% Thai character ratio), confirming that Thai
fonts are embedded and rendering properly — no `.notdef` boxes or garbled glyphs.

Extracted text was cross-checked against ground-truth labels: **20/20** PDFs matched
their corresponding `DocumentLabel` (invoice numbers and seller names found in
extracted text).

### Degradation Tier Pixel Analysis

Pixel statistics were computed on 5 documents × 3 variants to verify that
degradation tiers are visually distinguishable:

| Metric | Clean | Medium | Severe | Interpretation |
|---|---|---|---|---|
| Entropy (bits) | 2.35 | 5.21 | 5.94 | Higher = more pixel-value mixing from noise/blur |
| Edge density | 39.25 | 26.06 | 17.38 | Lower = more blur reduces sharp text edges |

Both metrics confirm monotonic tier escalation (clean < medium < severe), verifying
that the degradation pipeline produces increasingly degraded samples suitable for
training OCR models on varying quality levels.

> **Note:** Pixel std-dev was initially considered but rejected as a degradation
> metric — sharp black-on-white text inflates std for clean images, making it
> non-monotonic with degradation severity. Entropy and edge density are the
> correct discriminative metrics.

---

## 8. Warnings

No warnings.

---

## 9. Conclusion

All 12 validation checks passed. The synthetic dataset is structurally sound,
internally consistent, and ready for Phase 2 (Ingestion Routing).

**Next steps:**
1. Feed degraded images into the Ingestion Routing classifier (scanned vs. vector PDF detection)
2. Use ground-truth labels as evaluation targets for OCR + tabular extraction
3. Begin Phase 2 development using `data/synthetic/degraded/images/` as input corpus

---
*Report generated by `scripts/qc_dataset.py`*