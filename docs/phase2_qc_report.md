# Phase 2.3: Ingestion Routing Validation & QC Report

**Generated:** 2026-06-15 17:23:47 UTC
**Project:** SCG Procurement AI
**Phase:** 2 — Ingestion Routing (Scanned vs. Vector)

---

## Executive Summary

| Metric | Value |
|--------|-------|
| Total checks | 24 |
| Passed | 24 |
| Failed | 0 |
| Classifier accuracy | 100.0% |
| False positive rate | 0.00% |
| False negative rate | 0.00% |
| Manifest completeness | 2000/2000 |
| Overall verdict | PASS ✅ |

---

## Detailed Check Results

| # | Check | Result | Detail |
|---|-------|--------|--------|
| 1 | Classifier: PDFs → vector | ✅ PASS | 500/500 (100.0%) |
| 2 | Classifier: images → scanned | ✅ PASS | 1500/1500 (100.0%) |
| 3 | Classifier: overall accuracy ≥95% | ✅ PASS | 100.0% |
| 4 | Classifier: misclassification count | ✅ PASS | 0 misclassified |
| 5 | False positive rate ≤5% | ✅ PASS | 0 FPs (0.00%) |
| 6 | False negative rate ≤5% | ✅ PASS | 0 FNs (0.00%) |
| 7 | Manifest: entry count = 2000 | ✅ PASS | 2000/2000 |
| 8 | Manifest: all entries have required fields | ✅ PASS | 2000/2000 complete |
| 9 | Manifest: per_doc files exist for all entries | ✅ PASS | 2000/2000 have per_doc files |
| 10 | Vector: all 500 text files extracted | ✅ PASS | 500/500 |
| 11 | Vector: no empty text files | ✅ PASS | 500/500 non-empty |
| 12 | Vector: no garbled text | ✅ PASS | 500/500 clean |
| 13 | Vector: Thai text present | ✅ PASS | 258,704 Thai chars across 500 docs (avg 517/doc) |
| 14 | Scanned: all 1500 OCR queue files exist | ✅ PASS | 1500/1500 |
| 15 | Scanned: all OCR queue metadata valid | ✅ PASS | 1500/1500 valid |
| 16 | Scanned: degradation variants balanced (500 each) | ✅ PASS | clean=500, medium=500, severe=500 |
| 17 | Edge case: corrupt PDF handled gracefully | ✅ PASS | doc_type=mixed, error=Failed to open file '/var/folders/t6/rn_kjrl5411bf8fy7px873l00000gn/T/tmpfpnxwj9a.pdf'. |
| 18 | Edge case: corrupt PNG handled gracefully | ✅ PASS | doc_type=mixed, error=OpenCV cannot read image: /var/folders/t6/rn_kjrl5411bf8fy7px873l00000gn/T/tmpfu8_4pdb.png |
| 19 | Edge case: unsupported .docx rejected properly | ✅ PASS | file_type=unknown, error=unsupported_file_type |
| 20 | Edge case: empty file handled gracefully | ✅ PASS | doc_type=mixed, error=Cannot open empty file: filename='/var/folders/t6/rn_kjrl5411bf8fy7px873l00000gn/T/tmps7emll9o.pdf'. |
| 21 | Edge case: non-existent file handled gracefully | ✅ PASS | error=no such file: '/tmp/nonexistent_file_12345.pdf' |
| 22 | Integrity: all source files exist on disk | ✅ PASS | 2000/2000 exist |
| 23 | Confidence: mean ≥0.95 | ✅ PASS | mean=0.9725, min=0.9700, max=0.9800 |
| 24 | Confidence: no entries below 0.90 | ✅ PASS | all ≥0.90 |

---

## 1. Classifier Accuracy

Validates that the DocumentClassifier correctly routes:
- **Raw PDFs** → `vector` (text directly extractable)
- **Degraded images** → `scanned` (requires OCR)

| Source | Total | Correctly Routed | Accuracy |
|--------|-------|-----------------|----------|
| Raw PDFs → vector | 500 | 500 | 100.0% |
| Degraded images → scanned | 1500 | 1500 | 100.0% |
| **Overall** | **2000** | **2000** | **100.0%** |

---

## 2. False Positive / Negative Rates

| Metric | Count | Rate | Threshold | Pass |
|--------|-------|------|-----------|------|
| False positives | 0 | 0.00% | ≤5% | ✅ |
| False negatives | 0 | 0.00% | ≤5% | ✅ |

### Confusion Matrix

| Actual \ Predicted | vector | scanned | mixed |
|---------------------|--------|---------|-------|
| **vector** | 500 | 0 | 0 |
| **scanned** | 0 | 1500 | 0 |
| **mixed** | 0 | 0 | 0 |

---

## 3. Manifest JSON Completeness

- Total entries: **2000/2000**
- Required fields present: **2000/2000**
- Per-doc files: **2000/2000**


---

## 4. Vector Route: Text Extraction Quality

- Text files extracted: **500/500**
- Empty text files: **0**
- Garbled text files: **0**
- Too-short files (<20 chars): **0**
- Total characters extracted: **492,265**
- Thai characters: **258,704**
- Average chars/doc: **984**

### Sample Extracted Text (DOC-00001, first 200 chars)
```
บจก. เวิลด์ ไวด์ ออฟฟิศ จำกัด (มหาชน)
778 ถนนสีลม ซอย55 เมืองปทุมธานี ปทุมธานี 12000
โทร: 02-7
เลขประจำตัวผู้เสียภาษี: 4235116155944
ใบวางบิล
เลขที่: TAX256758879
ลูกค้า / ผู้ซื้อ
ชื่อ: บริษัท พรีมิยั
```

---

## 5. Scanned Route: OCR Queue Metadata

- OCR queue files: **1500/1500**
- Valid metadata: **1500/1500**

### Degradation Variant Distribution

| Variant | Count | Expected |
|---------|-------|----------|
| clean | 500 | 500 |
| medium | 500 | 500 |
| severe | 500 | 500 |

- DPI range: **200 – 200**
- Sharpness range: **251 – 2738**

### Sample OCR Queue Metadata (DOC-00001_clean.json)
```json
{
  "image_path": "/Users/boonkerdinchoi/Downloads/personal project/scg-procurement-ai/data/synthetic/degraded/images/DOC-00001_clean.png",
  "estimated_dpi": 200.0,
  "sharpness": 1491.83,
  "noise_estimate": 1.9517,
  "contrast": 30.69,
  "brightness": 248.6,
  "page_count": 1,
  "degradation_variant": "clean",
  "recommended_ocr_dpi": 300
}
```

---

## 6. Edge Case Testing

The classifier was tested against adversarial/edge-case inputs to verify graceful error handling:

| Test | doc_type | Error | Graceful? |
|------|----------|-------|-----------|
| Corrupt Pdf | mixed | Failed to open file '/var/folders/t6/rn_kjrl5411bf8fy7px873l00000gn/T/tmpfpnxwj9a.pdf'. | ✅ |
| Corrupt Png | mixed | OpenCV cannot read image: /var/folders/t6/rn_kjrl5411bf8fy7px873l00000gn/T/tmpfu8_4pdb.png | ✅ |
| Unsupported Docx | mixed | unsupported_file_type | ✅ |
| Empty Pdf | mixed | Cannot open empty file: filename='/var/folders/t6/rn_kjrl5411bf8fy7px873l00000gn/T/tmps7emll9o.pdf'. | ✅ |
| Nonexistent | mixed | no such file: '/tmp/nonexistent_file_12345.pdf' | ✅ |

All edge cases are handled without unhandled exceptions — errors are captured in `result.error` and returned gracefully.

---

## 7. Confidence Distribution

- Mean confidence: **0.9725**
- Min confidence: **0.9700**
- Max confidence: **0.9800**
- Entries below 0.90: **0**

---

## Phase 3 Readiness Assessment

**Verdict: READY ✅** for Phase 3 (Tabular OCR & Thai Text Parsing)

### Handoff Artifacts for Phase 3

| Artifact | Path | Count |
|----------|------|-------|
| OCR Queue (scanned images) | `data/routing_results/ocr_queue/` | 1,500 |
| Extracted text (vector PDFs) | `data/routing_results/extracted_text/` | 500 |
| Master manifest | `data/routing_results/manifest.json` | 1 entry |
| Per-doc routing results | `data/routing_results/per_doc/` | 2,000 |
| Classification report | `data/routing_results/classification_report.json` | 1 |

### Phase 3 Requirements Satisfied

- [x] 1,500 scanned images with OCR metadata (DPI, sharpness, noise, contrast, brightness)
- [x] Degradation variants balanced (clean/medium/severe × 500)
- [x] Recommended OCR DPI per image (300 for standard, 400 for low-DPI)
- [x] Language hint: Thai detected for all vector documents
- [x] Source image paths preserved in OCR queue for Phase 3 processing

---

*This report was generated by `scripts/qc_phase2_routing.py`.*