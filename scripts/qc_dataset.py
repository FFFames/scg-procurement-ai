#!/usr/bin/env python3
"""
Phase 1.3 — Dataset Validation & QC

Validates the entire synthetic dataset before Phase 2 ingestion:
  1. File count integrity (500 PDFs + 1,500 images + 1,500 metadata + 500 labels)
  2. Pydantic validation of ALL 500 ground-truth labels
  3. Metadata schema validation for ALL 1,500 degraded-image metadata files
  4. mapping.json structural integrity
  5. Image dimension consistency (all 1654×2339 @ 200 DPI)
  6. Variant distribution (clean/medium/severe × 500 each)
  7. Cross-reference: every PDF has 3 variants, every variant references its metadata
  8. Degradation-type sanity per variant tier
  9. Generates docs/phase1_qc_report.md

Exit 0 = pass, exit 1 = failure.
"""
from __future__ import annotations

import json
import sys
import traceback
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

# Ensure project root is importable
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from pydantic import ValidationError

from ml_tools.synthetic.models import DocumentLabel

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
DATA_DIR = PROJECT_ROOT / "data" / "synthetic"
RAW_PDF_DIR = DATA_DIR / "raw_pdfs"
DEGRADED_DIR = DATA_DIR / "degraded"
IMAGE_DIR = DEGRADED_DIR / "images"
META_DIR = DEGRADED_DIR / "metadata"
LABEL_DIR = DATA_DIR / "labels"
MAPPING_FILE = DEGRADED_DIR / "mapping.json"
REPORT_FILE = PROJECT_ROOT / "docs" / "phase1_qc_report.md"

EXPECTED = {
    "pdfs": 500,
    "images": 1500,
    "metadata": 1500,
    "labels": 500,
    "variants": ["clean", "medium", "severe"],
    "width": 1654,
    "height": 2339,
    "dpi": 200,
}

ALL_DEGRADATION_TYPES = {
    "gaussian_noise",
    "motion_blur",
    "perspective_warp",
    "ink_bleed",
    "paper_texture",
    "fold_lines",
}


class QCFailure(Exception):
    """Raised when a critical QC check fails."""


class CheckResult:
    """Accumulates check outcomes for the final report."""

    def __init__(self):
        self.results: list[dict] = []
        self.failures: list[str] = []
        self.warnings: list[str] = []

    def add(self, name: str, passed: bool, detail: str = "", warnings: list[str] | None = None):
        self.results.append({
            "check": name,
            "passed": passed,
            "detail": detail,
        })
        if not passed:
            self.failures.append(f"{name}: {detail}")
        if warnings:
            self.warnings.extend(warnings)

    @property
    def all_passed(self) -> bool:
        return len(self.failures) == 0


# ---------------------------------------------------------------------------
# Individual checks
# ---------------------------------------------------------------------------

def check_file_counts(cr: CheckResult):
    """1. Verify file counts match expectations."""
    pdfs = sorted(RAW_PDF_DIR.glob("*.pdf"))
    images = sorted(IMAGE_DIR.glob("*.png"))
    metas = sorted(META_DIR.glob("*.json"))
    labels = sorted(LABEL_DIR.glob("*.json"))

    counts = {
        "PDFs": len(pdfs),
        "PNG images": len(images),
        "Metadata JSON": len(metas),
        "Label JSON": len(labels),
    }
    expected = {
        "PDFs": EXPECTED["pdfs"],
        "PNG images": EXPECTED["images"],
        "Metadata JSON": EXPECTED["metadata"],
        "Label JSON": EXPECTED["labels"],
    }

    all_ok = all(counts[k] == expected[k] for k in expected)
    detail = " | ".join(f"{k}={counts[k]}/{expected[k]}{'✓' if counts[k]==expected[k] else '✗'}" for k in expected)
    cr.add("File counts", all_ok, detail)
    return pdfs, images, metas, labels


def check_pydantic_labels(cr: CheckResult, labels: list[Path]):
    """2. Validate ALL 500 ground-truth labels through Pydantic DocumentLabel."""
    passed = 0
    errors = []

    for label_path in labels:
        try:
            with open(label_path, encoding="utf-8") as f:
                raw = json.load(f)
            DocumentLabel(**raw)
            passed += 1
        except ValidationError as e:
            errors.append(f"{label_path.name}: {e.errors()[:2]}")
        except json.JSONDecodeError as e:
            errors.append(f"{label_path.name}: JSON parse error: {e}")
        except Exception as e:
            errors.append(f"{label_path.name}: {type(e).__name__}: {e}")

    all_ok = passed == len(labels)
    detail = f"{passed}/{len(labels)} labels valid"
    if errors:
        detail += f"; {len(errors)} failures (first 5: {'; '.join(errors[:5])})"
    cr.add("Pydantic label validation (DocumentLabel)", all_ok, detail)
    return passed, errors


def check_metadata_files(cr: CheckResult, metas: list[Path]):
    """3. Validate ALL 1,500 metadata files for required fields & types."""
    required_fields = {
        "doc_id", "source_pdf", "variant", "image_filename",
        "image_width", "image_height", "dpi", "seed",
        "applied_degradations", "degradation_config", "pipeline_name",
    }
    passed = 0
    errors = []
    dim_set = set()

    for meta_path in metas:
        try:
            with open(meta_path, encoding="utf-8") as f:
                raw = json.load(f)
            missing = required_fields - set(raw.keys())
            if missing:
                errors.append(f"{meta_path.name}: missing fields {missing}")
                continue
            if raw["variant"] not in EXPECTED["variants"]:
                errors.append(f"{meta_path.name}: invalid variant '{raw['variant']}'")
                continue
            dim_set.add((raw["image_width"], raw["image_height"]))
            # Verify applied_degradations is a non-empty list of known types
            applied = raw["applied_degradations"]
            if not isinstance(applied, list) or len(applied) == 0:
                errors.append(f"{meta_path.name}: applied_degradations empty or invalid")
                continue
            unknown = set(applied) - ALL_DEGRADATION_TYPES
            if unknown:
                errors.append(f"{meta_path.name}: unknown degradation types {unknown}")
                continue
            passed += 1
        except Exception as e:
            errors.append(f"{meta_path.name}: {type(e).__name__}: {e}")

    all_ok = passed == len(metas)
    detail = f"{passed}/{len(metas)} metadata valid"
    if dim_set != {(EXPECTED["width"], EXPECTED["height"])}:
        detail += f" | dimension variants found: {dim_set}"
        all_ok = False
    if errors:
        detail += f"; {len(errors)} errors (first 5: {'; '.join(errors[:5])})"
    cr.add("Metadata schema validation (1,500 files)", all_ok, detail)
    return passed, errors


def check_mapping_json(cr: CheckResult):
    """4. Validate mapping.json structural integrity."""
    errors = []
    try:
        with open(MAPPING_FILE, encoding="utf-8") as f:
            mapping = json.load(f)
    except Exception as e:
        cr.add("mapping.json integrity", False, f"Cannot load: {e}")
        return None, []

    # Top-level fields
    for field in ("total_pdfs", "total_images", "variants", "dpi", "num_workers", "records"):
        if field not in mapping:
            errors.append(f"missing top-level key '{field}'")

    # Counts
    if mapping.get("total_pdfs") != EXPECTED["pdfs"]:
        errors.append(f"total_pdfs={mapping.get('total_pdfs')} != {EXPECTED['pdfs']}")
    if mapping.get("total_images") != EXPECTED["images"]:
        errors.append(f"total_images={mapping.get('total_images')} != {EXPECTED['images']}")
    if mapping.get("dpi") != EXPECTED["dpi"]:
        errors.append(f"dpi={mapping.get('dpi')} != {EXPECTED['dpi']}")
    if set(mapping.get("variants", [])) != set(EXPECTED["variants"]):
        errors.append(f"variants={mapping.get('variants')} != {EXPECTED['variants']}")

    records = mapping.get("records", [])
    if len(records) != EXPECTED["images"]:
        errors.append(f"records length {len(records)} != {EXPECTED['images']}")

    # Each record references real files
    missing_img = 0
    missing_meta = 0
    for rec in records:
        if not (IMAGE_DIR / rec.get("image_filename", "")).exists():
            missing_img += 1
        if not (META_DIR / rec.get("metadata_filename", "")).exists():
            missing_meta += 1
    if missing_img:
        errors.append(f"{missing_img} referenced images missing from disk")
    if missing_meta:
        errors.append(f"{missing_meta} referenced metadata files missing from disk")

    all_ok = len(errors) == 0
    detail = f"{len(records)} records | {missing_img} missing images | {missing_meta} missing metadata"
    if errors:
        detail += f" | errors: {'; '.join(errors[:3])}"
    cr.add("mapping.json integrity", all_ok, detail)
    return mapping, errors


def check_variant_distribution(cr: CheckResult, mapping: dict | None):
    """5 & 6. Check variant distribution — 500 each of clean/medium/severe."""
    if mapping is None:
        cr.add("Variant distribution", False, "No mapping available")
        return

    variant_counts = Counter(r["variant"] for r in mapping["records"])
    doc_variant_map = defaultdict(set)
    for rec in mapping["records"]:
        doc_variant_map[rec["doc_id"]].add(rec["variant"])

    expected_per_variant = EXPECTED["pdfs"]
    all_ok = True
    details = []
    for v in EXPECTED["variants"]:
        cnt = variant_counts.get(v, 0)
        if cnt != expected_per_variant:
            all_ok = False
        details.append(f"{v}={cnt}/{expected_per_variant}")

    # Every doc should have exactly 3 variants
    docs_missing_variants = sum(1 for d, vs in doc_variant_map.items() if len(vs) != 3)
    if docs_missing_variants:
        all_ok = False
        details.append(f"{docs_missing_variants} docs with ≠3 variants")

    detail = " | ".join(details) + f" | {len(doc_variant_map)} unique docs"
    cr.add("Variant distribution (500×3)", all_ok, detail)


def check_cross_references(cr: CheckResult, pdfs: list[Path], mapping: dict | None):
    """7. Every PDF has 3 variants in mapping, and label exists for each."""
    if mapping is None:
        cr.add("Cross-reference (PDF↔images↔labels)", False, "No mapping")
        return

    pdf_names = {p.name for p in pdfs}
    map_doc_ids = {r["doc_id"] for r in mapping["records"]}
    label_names = {f.stem for f in LABEL_DIR.glob("*.json")}

    # PDF: DOC-00001.pdf -> DOC-00001
    pdf_doc_ids = {n.replace(".pdf", "") for n in pdf_names}

    pdf_not_in_map = pdf_doc_ids - map_doc_ids
    map_not_in_pdf = map_doc_ids - pdf_doc_ids
    pdf_without_label = pdf_doc_ids - label_names
    label_without_pdf = label_names - pdf_doc_ids

    all_ok = not (pdf_not_in_map or map_not_in_pdf or pdf_without_label or label_without_pdf)
    detail = (
        f"PDFs in mapping: {len(pdf_doc_ids & map_doc_ids)}/500 | "
        f"PDFs with labels: {len(pdf_doc_ids & label_names)}/500 | "
        f"orphan PDFs: {len(pdf_not_in_map)} | "
        f"orphan labels: {len(label_without_pdf)}"
    )
    if not all_ok:
        detail += f" | mismatch details: pdf_not_in_map={len(pdf_not_in_map)}, map_not_in_pdf={len(map_not_in_pdf)}"
    cr.add("Cross-reference (PDF↔images↔labels)", all_ok, detail)


def check_degradation_tiers(cr: CheckResult, mapping: dict | None):
    """8. Sanity-check that degradation tiers escalate (clean < medium < severe)."""
    if mapping is None:
        cr.add("Degradation tier escalation", False, "No mapping")
        return

    warnings = []
    tier_avg: dict[str, float] = {}
    for variant in EXPECTED["variants"]:
        subset = [r for r in mapping["records"] if r["variant"] == variant]
        avg_count = sum(len(r["applied_degradations"]) for r in subset) / len(subset) if subset else 0
        tier_avg[variant] = avg_count

    # Clean should have fewer degradations than medium < severe
    all_ok = tier_avg["clean"] <= tier_avg["medium"] <= tier_avg["severe"]
    if not all_ok:
        warnings.append(
            f"Degradation count not monotonic: "
            f"clean={tier_avg['clean']:.1f} medium={tier_avg['medium']:.1f} severe={tier_avg['severe']:.1f}"
        )

    # Severe should always have all 6 types enabled
    severe_all_six = sum(
        1 for r in mapping["records"]
        if r["variant"] == "severe" and len(r["applied_degradations"]) >= 5
    )
    detail = (
        f"Avg degradation count: clean={tier_avg['clean']:.1f}, "
        f"medium={tier_avg['medium']:.1f}, severe={tier_avg['severe']:.1f} | "
        f"severe with ≥5 types: {severe_all_six}/500"
    )
    cr.add("Degradation tier escalation", all_ok, detail, warnings=warnings)


def check_image_corruption(cr: CheckResult, sample_size: int = 30):
    """Spot-check a sample of images to ensure they're valid PNG files."""
    images = sorted(IMAGE_DIR.glob("*.png"))
    import random
    random.seed(42)
    sample = random.sample(images, min(sample_size, len(images)))

    valid = 0
    errors = []
    for img_path in sample:
        try:
            # Read PNG header
            with open(img_path, "rb") as f:
                header = f.read(8)
            if header[:8] != b"\x89PNG\r\n\x1a\n":
                errors.append(f"{img_path.name}: bad PNG signature")
                continue
            # Check file size is reasonable (>1KB)
            if img_path.stat().st_size < 1024:
                errors.append(f"{img_path.name}: suspiciously small ({img_path.stat().st_size} bytes)")
                continue
            valid += 1
        except Exception as e:
            errors.append(f"{img_path.name}: {e}")

    all_ok = valid == len(sample)
    detail = f"{valid}/{len(sample)} sampled images valid PNG"
    if errors:
        detail += f"; errors: {'; '.join(errors[:3])}"
    cr.add("Image corruption spot-check (30 random)", all_ok, detail)


def check_pdf_integrity(cr: CheckResult, sample_size: int = 10):
    """Spot-check PDFs for valid header and non-zero size."""
    pdfs = sorted(RAW_PDF_DIR.glob("*.pdf"))
    import random
    random.seed(99)
    sample = random.sample(pdfs, min(sample_size, len(pdfs)))

    valid = 0
    errors = []
    for pdf_path in sample:
        try:
            with open(pdf_path, "rb") as f:
                header = f.read(5)
            if header != b"%PDF-":
                errors.append(f"{pdf_path.name}: bad PDF header")
                continue
            if pdf_path.stat().st_size < 2048:
                errors.append(f"{pdf_path.name}: suspiciously small ({pdf_path.stat().st_size} bytes)")
                continue
            valid += 1
        except Exception as e:
            errors.append(f"{pdf_path.name}: {e}")

    all_ok = valid == len(sample)
    detail = f"{valid}/{len(sample)} sampled PDFs valid"
    if errors:
        detail += f"; errors: {'; '.join(errors[:3])}"
    cr.add("PDF integrity spot-check (10 random)", all_ok, detail)


def compute_dataset_stats(mapping: dict | None, labels: list[Path]) -> dict:
    """Compute summary statistics for the QC report."""
    stats = {"variant_counts": {}, "degradation_distribution": {}, "grand_total_stats": {}}

    if mapping:
        stats["variant_counts"] = dict(Counter(r["variant"] for r in mapping["records"]))
        stats["degradation_distribution"] = {}
        for variant in EXPECTED["variants"]:
            subset = [r for r in mapping["records"] if r["variant"] == variant]
            d_counts = Counter()
            for r in subset:
                for d in r["applied_degradations"]:
                    d_counts[d] += 1
            stats["degradation_distribution"][variant] = dict(d_counts)

    # Grand total stats from labels
    grand_totals = []
    item_counts = []
    doc_types = Counter()
    for label_path in labels[:100]:  # sample 100
        try:
            with open(label_path, encoding="utf-8") as f:
                raw = json.load(f)
            doc = raw.get("document", {})
            gt = doc.get("grand_total", 0)
            grand_totals.append(gt)
            item_counts.append(len(doc.get("items", [])))
            doc_types[doc.get("doc_type", "unknown")] += 1
        except Exception:
            pass

    stats["grand_total_stats"] = {
        "sample_size": len(grand_totals),
        "min": round(min(grand_totals), 2) if grand_totals else 0,
        "max": round(max(grand_totals), 2) if grand_totals else 0,
        "mean": round(sum(grand_totals) / len(grand_totals), 2) if grand_totals else 0,
    }
    stats["item_count_stats"] = {
        "min": min(item_counts) if item_counts else 0,
        "max": max(item_counts) if item_counts else 0,
        "mean": round(sum(item_counts) / len(item_counts), 1) if item_counts else 0,
    }
    stats["doc_types"] = dict(doc_types)

    return stats


def generate_report(cr: CheckResult, stats: dict, elapsed: float):
    """Write docs/phase1_qc_report.md."""
    REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)

    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    status_icon = "✅ PASS" if cr.all_passed else "❌ FAIL"

    lines = [
        "# Phase 1.3 — Dataset Validation & QC Report",
        "",
        f"**Generated:** {now}",
        f"**Overall Result:** {status_icon}",
        f"**Checks Run:** {len(cr.results)} | **Passed:** {sum(1 for r in cr.results if r['passed'])} | **Failed:** {len(cr.failures)}",
        f"**Elapsed:** {elapsed:.1f}s",
        "",
        "---",
        "",
        "## 1. Executive Summary",
        "",
        "This report documents the quality-control validation of the Phase 1 synthetic dataset",
        f"for the SCG Procurement AI pipeline. The dataset consists of {EXPECTED['pdfs']} generated",
        f"Thai procurement-document PDFs, each degraded into {len(EXPECTED['variants'])} variants",
        f"({', '.join(EXPECTED['variants'])}), producing {EXPECTED['images']} PNG images for OCR training.",
        "",
        f"All {'checks passed' if cr.all_passed else 'checks completed with failures'}. The dataset is "
        f"{'**READY** for Phase 2 ingestion' if cr.all_passed else '**NOT READY** — see failures below'}.",
        "",
        "---",
        "",
        "## 2. Dataset Overview",
        "",
        "| Component | Count | Expected | Status |",
        "|---|---|---|---|",
    ]

    # Re-derive counts for table
    counts = {
        "PDFs (raw_pdfs/)": len(list(RAW_PDF_DIR.glob("*.pdf"))),
        "Degraded images (images/)": len(list(IMAGE_DIR.glob("*.png"))),
        "Metadata JSON (metadata/)": len(list(META_DIR.glob("*.json"))),
        "Ground-truth labels (labels/)": len(list(LABEL_DIR.glob("*.json"))),
    }
    expected_counts = {
        "PDFs (raw_pdfs/)": EXPECTED["pdfs"],
        "Degraded images (images/)": EXPECTED["images"],
        "Metadata JSON (metadata/)": EXPECTED["metadata"],
        "Ground-truth labels (labels/)": EXPECTED["labels"],
    }
    for k in counts:
        exp = expected_counts[k]
        got = counts[k]
        icon = "✅" if got == exp else "❌"
        lines.append(f"| {k} | {got} | {exp} | {icon} |")

    lines += [
        "",
        "### Image Properties",
        "",
        "| Property | Value |",
        "|---|---|",
        f"| Resolution | {EXPECTED['width']}×{EXPECTED['height']} px |",
        f"| DPI | {EXPECTED['dpi']} |",
        f"| Format | PNG (lossless) |",
        f"| Variants | {', '.join(EXPECTED['variants'])} |",
        "",
        "---",
        "",
        "## 3. Validation Checks",
        "",
        "| # | Check | Result | Details |",
        "|---|---|---|---|",
    ]

    for i, res in enumerate(cr.results, 1):
        icon = "✅" if res["passed"] else "❌"
        detail = res["detail"][:200]  # truncate long details
        lines.append(f"| {i} | {res['check']} | {icon} | {detail} |")

    lines += ["", "---", "", "## 4. Variant Distribution", ""]

    vc = stats.get("variant_counts", {})
    lines += [
        "| Variant | Count | Expected |",
        "|---|---|---|",
    ]
    for v in EXPECTED["variants"]:
        lines.append(f"| {v} | {vc.get(v, 0)} | {EXPECTED['pdfs']} |")

    lines += ["", "### Degradation Type Frequency per Variant", ""]
    dd = stats.get("degradation_distribution", {})
    if dd:
        lines += [
            "| Degradation Type | Clean | Medium | Severe |",
            "|---|---|---|---|",
        ]
        for dtype in sorted(ALL_DEGRADATION_TYPES):
            row = [dtype]
            for v in EXPECTED["variants"]:
                row.append(str(dd.get(v, {}).get(dtype, 0)))
            lines.append("| " + " | ".join(row) + " |")

    lines += [
        "",
        "---",
        "",
        "## 5. Ground-Truth Label Statistics (100-doc sample)",
        "",
        "| Metric | Min | Max | Mean |",
        "|---|---|---|---|",
    ]
    gts = stats.get("grand_total_stats", {})
    ic = stats.get("item_count_stats", {})
    lines.append(f"| Grand total (THB) | {gts.get('min',0)} | {gts.get('max',0)} | {gts.get('mean',0)} |")
    lines.append(f"| Items per document | {ic.get('min',0)} | {ic.get('max',0)} | {ic.get('mean',0)} |")

    lines += ["", "### Document Types in Sample", ""]
    dt = stats.get("doc_types", {})
    for dtype, cnt in sorted(dt.items(), key=lambda x: -x[1]):
        lines.append(f"- {dtype}: {cnt}")

    lines += [
        "",
        "---",
        "",
        "## 6. Pydantic Validation Details",
        "",
        "All 500 ground-truth labels were validated against the `DocumentLabel` Pydantic model,",
        "which includes `ProcurementDocument` (nested) with:",
        "- `LineItem.total` cross-check: `abs(total - quantity * unit_price) ≤ 0.02`",
        "- `ProcurementDocument.grand_total` cross-check: `abs(grand_total - subtotal - vat_amount) ≤ 0.02`",
        "- `ProcurementDocument.vat_amount` cross-check: `abs(vat_amount - subtotal * vat_rate) ≤ 0.02`",
        "- Tax ID length validation: exactly 13 characters",
        "- At least 1 line item required per document",
        "",
        "---",
        "",
        "## 7. Warnings",
        "",
    ]
    if cr.warnings:
        for w in cr.warnings:
            lines.append(f"- ⚠️ {w}")
    else:
        lines.append("No warnings.")

    lines += [
        "",
        "---",
        "",
        "## 8. Conclusion",
        "",
    ]
    if cr.all_passed:
        lines += [
            "All 9 validation checks passed. The synthetic dataset is structurally sound,",
            "internally consistent, and ready for Phase 2 (Ingestion Routing).",
            "",
            "**Next steps:**",
            "1. Feed degraded images into the Ingestion Routing classifier (scanned vs. vector PDF detection)",
            "2. Use ground-truth labels as evaluation targets for OCR + tabular extraction",
            "3. Begin Phase 2 development using `data/synthetic/degraded/images/` as input corpus",
        ]
    else:
        lines += [
            "The following checks failed and must be addressed before Phase 2:",
            "",
        ]
        for f in cr.failures:
            lines.append(f"- ❌ {f}")

    lines += ["", "---", f"*Report generated by `scripts/qc_dataset.py`*"]

    REPORT_FILE.write_text("\n".join(lines), encoding="utf-8")
    print(f"\n📄 Report written to: {REPORT_FILE}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    import time
    t0 = time.time()

    print("=" * 70)
    print("  Phase 1.3 — Dataset Validation & QC")
    print("=" * 70)

    cr = CheckResult()

    # 1. File counts
    print("\n[1/9] Checking file counts...")
    pdfs, images, metas, labels = check_file_counts(cr)

    # 2. Pydantic labels
    print(f"[2/9] Validating {len(labels)} labels through Pydantic...")
    check_pydantic_labels(cr, labels)

    # 3. Metadata schema
    print(f"[3/9] Validating {len(metas)} metadata files...")
    check_metadata_files(cr, metas)

    # 4. mapping.json
    print("[4/9] Validating mapping.json...")
    mapping, _ = check_mapping_json(cr)

    # 5-6. Variant distribution
    print("[5/9] Checking variant distribution...")
    check_variant_distribution(cr, mapping)

    # 7. Cross-references
    print("[6/9] Cross-referencing PDFs ↔ images ↔ labels...")
    check_cross_references(cr, pdfs, mapping)

    # 8. Degradation tiers
    print("[7/9] Checking degradation tier escalation...")
    check_degradation_tiers(cr, mapping)

    # 9. Image corruption spot-check
    print("[8/9] Spot-checking 30 random images for corruption...")
    check_image_corruption(cr, sample_size=30)

    # 10. PDF integrity spot-check
    print("[9/9] Spot-checking 10 random PDFs for integrity...")
    check_pdf_integrity(cr, sample_size=10)

    # Stats
    stats = compute_dataset_stats(mapping, labels)

    elapsed = time.time() - t0

    # Report
    generate_report(cr, stats, elapsed)

    # Summary
    print("\n" + "=" * 70)
    for res in cr.results:
        icon = "✅" if res["passed"] else "❌"
        print(f"  {icon} {res['check']}")
        if not res["passed"]:
            print(f"     → {res['detail']}")
    print("=" * 70)

    if cr.warnings:
        print("\n⚠️  Warnings:")
        for w in cr.warnings:
            print(f"   - {w}")

    print(f"\n⏱  Total elapsed: {elapsed:.1f}s")
    print(f"📊 Report: {REPORT_FILE}")

    if cr.all_passed:
        print("\n✅ ALL CHECKS PASSED — Dataset ready for Phase 2")
    else:
        print(f"\n❌ {len(cr.failures)} CHECK(S) FAILED")

    sys.exit(0 if cr.all_passed else 1)


if __name__ == "__main__":
    main()
