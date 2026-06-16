# Phase 3.1 — PaddleOCR Integration & Thai Text Recognition

## QC Report

**Date:** 2026-06-16
**Task:** t_4f9a20a8
**Status:** PASS

---

## Deliverables

| File | Description |
|---|---|
| `ml_tools/ocr/models.py` | Pydantic models: `BBox`, `TextBlock`, `OCRPageResult`, `OCRResult`, `OCRProcessorConfig` |
| `ml_tools/ocr/processor.py` | `OCRProcessor` class wrapping PaddleOCR 3.x + `_OCRWorker` multiprocessing singleton |
| `ml_tools/ocr/__init__.py` | Package exports |
| `scripts/run_ocr_batch.py` | CLI batch runner with `--skip-existing`, `--workers`, `--limit`, `--score-thresh` |
| `scripts/ocr_comprehensive_summary.py` | Aggregate stats generator across all result files |
| `data/ocr_results/` | 1,500 per-image JSON results + 2 summary files |

## Results Summary (1,500/1,500 images — 100% success, 0 errors)

| Metric | Value |
|---|---|
| Total images processed | 1,500 |
| Successful | 1,500 (100%) |
| Errors | 0 |
| Zero-block images | 88 (all severe) |
| Total text blocks extracted | 70,103 |
| Avg blocks per image | 46.7 |
| Avg confidence | 0.7513 |
| Confidence range | 0.3021 – 0.9860 |
| Avg processing time | 7,190 ms/image |
| Total Thai characters extracted | 457,021 |
| Throughput | ~16.6 imgs/min (2 workers) |

## Quality by Degradation Variant

| Variant | Images | Blocks | Avg Conf | Zero-Block | Thai Chars |
|---|---|---|---|---|---|
| clean | 500 | 37,071 | 0.9522 | 0 | 244,865 |
| medium | 500 | 27,803 | 0.8114 | 0 | 194,348 |
| severe | 500 | 5,229 | 0.4346 | 88 | 17,808 |

### Confidence Gradient (as expected)
- **Clean** (0.95): Near-perfect Thai recognition — vendor names, tax IDs, addresses, line items all extracted accurately.
- **Medium** (0.81): Good recognition with minor character-level errors (e.g., สีลม→รือม, เมือง→เมื่อง). Most procurement fields still parseable.
- **Severe** (0.43): Degraded but partially usable. 88 images returned zero blocks (OCR could not detect text regions). This is expected for heavily degraded scans and is the target for Phase 3.2 spelling correction.

## Model Configuration
- Detection: `PP-OCRv5_mobile_det` (mobile variant — avoids OOM on 16 GB macOS)
- Recognition: `th_PP-OCRv5_mobile_rec` (Thai PP-OCRv5 mobile)
- Score threshold: 0.3 (relaxed to maximize recall on degraded images)
- Doc orientation/unwarping: disabled (memory conservation)
- Workers: 2 (CPU-only multiprocessing pool)

## Schema Validation
Each OCR result JSON contains:
- `source_path`, `source_name`, `degradation_variant`
- `pages[]` with `blocks[]` — each block has `text`, `confidence` (0–1), `bbox` (x1–x4, y1–y4 quadrilateral), `block_index`
- `full_text`, `total_blocks`, `mean_confidence`, `processing_time_ms`
- `error` (null on success)

All fields are Pydantic-validated with range constraints.

## Acceptance Criteria Checklist

- [x] PaddleOCR works with Thai text
- [x] OCR results have bounding boxes + confidence scores
- [x] At least 100 images for testing (full 1,500 completed)
- [x] OOP design, Pydantic validated

## Notes
- Previous run (run 17) built the pipeline and processed ~700 images before hitting the 1-hour timeout.
- This run (run 18) monitored the surviving background batch process to completion, then generated the comprehensive summary.
- The 88 zero-block severe images are candidates for Phase 3.2 preprocessing/heuristic correction.
