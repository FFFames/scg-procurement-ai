#!/usr/bin/env python3
"""
Batch table extraction + validation.

Reads OCR results from ``data/ocr_results/``, reconstructs tabular structure
via :class:`~ml_tools.ocr.table_detector.TableDetector`, validates against
ground-truth labels in ``data/synthetic/labels/``, and writes per-document
structured JSON to ``data/table_results/`` plus an aggregate summary.

Usage
-----
    python scripts/extract_tables.py                    # full run
    python scripts/extract_tables.py --variant clean    # one variant
    python scripts/extract_tables.py --limit 50         # first 50 files
    python scripts/extract_tables.py --workers 4        # parallel
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# Ensure project root is importable
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from ml_tools.ocr import TableDetector, TableExtractionResult

logger = logging.getLogger("extract_tables")

OCR_DIR = PROJECT_ROOT / "data" / "ocr_results"
LABEL_DIR = PROJECT_ROOT / "data" / "synthetic" / "labels"
OUT_DIR = PROJECT_ROOT / "data" / "table_results"

DOC_RE = re.compile(r"(DOC-\d+)_(clean|medium|severe)\.json$")


# ────────────────────────────────────────────────────────────────────
#  Per-document processing (picklable for multiprocessing)
# ────────────────────────────────────────────────────────────────────

def process_one(args: Tuple[str, str, str]) -> Dict[str, Any]:
    """Process a single OCR result file.

    Returns a dict with extraction result + validation metrics.
    ``args`` is ``(ocr_path, label_path, out_dir)``.
    """
    ocr_path, label_path, out_dir = args
    fname = Path(ocr_path).name
    det = TableDetector()

    # ── detect ──
    try:
        result = det.detect_file(ocr_path)
    except Exception as exc:
        logger.error("detect failed for %s: %s", fname, exc)
        return {"file": fname, "error": str(exc)}

    # ── load ground truth ──
    gt_items: List[Dict] = []
    if os.path.exists(label_path):
        try:
            with open(label_path, encoding="utf-8") as fh:
                gt_items = json.load(fh)["document"]["items"]
        except Exception:
            pass

    # ── write structured output ──
    out_data = result.model_dump()
    out_path = Path(out_dir) / fname
    try:
        with open(out_path, "w", encoding="utf-8") as fh:
            json.dump(out_data, fh, ensure_ascii=False, indent=2)
    except Exception as exc:
        logger.error("write failed for %s: %s", fname, exc)

    # ── validate ──
    table = result.primary_table
    metrics: Dict[str, Any] = {
        "file": fname,
        "doc_id": result.doc_id,
        "variant": result.degradation_variant,
        "ocr_confidence": result.ocr_mean_confidence,
        "has_table": table is not None,
        "table_confidence": table.confidence if table else 0.0,
        "detection_method": table.detection_method if table else "none",
        "col_count": table.col_count if table else 0,
        "extracted_items": table.item_count if table else 0,
        "gt_items": len(gt_items),
        "item_count_match": (table is not None and table.item_count == len(gt_items)),
        "numeric_correct": 0,
        "numeric_total": 0,
        "field_correct": defaultdict(int),
        "field_total": defaultdict(int),
    }

    if table and gt_items:
        items = table.to_items()
        for i in range(min(len(items), len(gt_items))):
            gt = gt_items[i]
            ex = items[i]
            for field in ("sku", "quantity", "unit_price", "total"):
                metrics["field_total"][field] += 1
                gt_val = gt.get(field)
                ex_val = ex.get(field)
                if _values_match(gt_val, ex_val, field):
                    metrics["field_correct"][field] += 1
        # aggregate numeric
        for f in ("quantity", "unit_price", "total"):
            metrics["numeric_total"] += metrics["field_total"][f]
            metrics["numeric_correct"] += metrics["field_correct"][f]

    # convert defaultdicts for JSON
    metrics["field_correct"] = dict(metrics["field_correct"])
    metrics["field_total"] = dict(metrics["field_total"])
    return metrics


def _values_match(gt: Any, ex: Any, field: str) -> bool:
    """Compare a ground-truth value against an extracted value."""
    if gt is None or ex is None:
        return False
    if field in ("quantity", "unit_price", "total"):
        try:
            return abs(float(gt) - float(ex)) < 0.01
        except (ValueError, TypeError):
            return False
    # sku — string match (normalised)
    gt_s = str(gt).strip()
    ex_s = str(ex).strip()
    return gt_s == ex_s or gt_s in ex_s or ex_s in gt_s


# ────────────────────────────────────────────────────────────────────
#  Main
# ────────────────────────────────────────────────────────────────────

def main() -> None:
    ap = argparse.ArgumentParser(description="Batch table extraction + validation")
    ap.add_argument("--variant", choices=["clean", "medium", "severe"], help="Process only one degradation variant")
    ap.add_argument("--limit", type=int, help="Process only the first N files")
    ap.add_argument("--workers", type=int, default=1, help="Parallel workers")
    ap.add_argument("--out-dir", default=str(OUT_DIR), help="Output directory")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)-5s %(message)s",
        datefmt="%H:%M:%S",
    )

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # ── collect input files ──
    files = sorted(str(p) for p in OCR_DIR.glob("*.json") if DOC_RE.search(p.name))
    if args.variant:
        files = [f for f in files if f"_{args.variant}." in f]
    if args.limit:
        files = files[: args.limit]
    logger.info("Processing %d files with %d worker(s)", len(files), args.workers)

    # build (ocr_path, label_path, out_dir) triples
    tasks: List[Tuple[str, str, str]] = []
    for f in files:
        m = DOC_RE.search(f)
        doc_id = m.group(1) if m else Path(f).stem
        label = str(LABEL_DIR / f"{doc_id}.json")
        tasks.append((f, label, str(out_dir)))

    # ── run ──
    t0 = time.time()
    all_metrics: List[Dict[str, Any]] = []
    if args.workers <= 1:
        for i, task in enumerate(tasks):
            m = process_one(task)
            all_metrics.append(m)
            if (i + 1) % 100 == 0:
                logger.info("  %d/%d (%.1fs)", i + 1, len(tasks), time.time() - t0)
    else:
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            futures = {pool.submit(process_one, t): t for t in tasks}
            done = 0
            for fut in as_completed(futures):
                m = fut.result()
                all_metrics.append(m)
                done += 1
                if done % 100 == 0:
                    logger.info("  %d/%d (%.1fs)", done, len(tasks), time.time() - t0)
    elapsed = time.time() - t0
    logger.info("Processed %d files in %.1fs", len(all_metrics), elapsed)

    # ── aggregate ──
    summary = _aggregate(all_metrics)
    summary["total_files"] = len(all_metrics)
    summary["elapsed_seconds"] = round(elapsed, 2)
    summary["files_per_second"] = round(len(all_metrics) / max(elapsed, 0.01), 1)

    summary_path = out_dir / "_summary.json"
    with open(summary_path, "w", encoding="utf-8") as fh:
        json.dump(summary, fh, ensure_ascii=False, indent=2)
    logger.info("Summary written to %s", summary_path)

    # ── print summary table ──
    _print_summary(summary)


def _aggregate(metrics: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Aggregate per-file metrics into variant-level + overall summaries."""
    variants = ["clean", "medium", "severe"]
    result: Dict[str, Any] = {"by_variant": {}, "overall": {}}

    for v in variants:
        vm = [m for m in metrics if m.get("variant") == v]
        if not vm:
            continue
        agg = _agg_one(vm)
        result["by_variant"][v] = agg

    result["overall"] = _agg_one(metrics)
    return result


def _agg_one(vm: List[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(vm)
    tables = sum(1 for m in vm if m.get("has_table"))
    headers = sum(1 for m in vm if m.get("detection_method") == "header")
    col6 = sum(1 for m in vm if m.get("col_count") == 6)
    item_match = sum(1 for m in vm if m.get("item_count_match"))

    num_c = sum(m.get("numeric_correct", 0) for m in vm)
    num_t = sum(m.get("numeric_total", 0) for m in vm)

    field_c: Dict[str, int] = defaultdict(int)
    field_t: Dict[str, int] = defaultdict(int)
    for m in vm:
        for k, v in m.get("field_correct", {}).items():
            field_c[k] += v
        for k, v in m.get("field_total", {}).items():
            field_t[k] += v

    return {
        "total": n,
        "tables_detected": tables,
        "table_rate": round(tables / n, 4) if n else 0,
        "header_detected": headers,
        "header_rate": round(headers / n, 4) if n else 0,
        "col_count_eq_6": col6,
        "col6_rate": round(col6 / n, 4) if n else 0,
        "item_count_match": item_match,
        "item_match_rate": round(item_match / n, 4) if n else 0,
        "numeric_correct": num_c,
        "numeric_total": num_t,
        "numeric_accuracy": round(num_c / num_t, 4) if num_t else 0,
        "field_accuracy": {
            f: {
                "correct": field_c.get(f, 0),
                "total": field_t.get(f, 0),
                "rate": round(field_c.get(f, 0) / max(field_t.get(f, 1), 1), 4),
            }
            for f in ("sku", "quantity", "unit_price", "total")
        },
        "mean_table_confidence": round(
            sum(m.get("table_confidence", 0) for m in vm) / max(n, 1), 4
        ),
    }


def _print_summary(summary: Dict[str, Any]) -> None:
    print()
    print("=" * 72)
    print("TABLE EXTRACTION RESULTS")
    print(f"  Files: {summary['total_files']}  |  Time: {summary['elapsed_seconds']}s  |  "
          f"Speed: {summary['files_per_second']} files/s")
    print("=" * 72)
    hdr = f"{'variant':<10} {'N':>5} {'tbl':>5} {'hdr':>5} {'col6':>5} {'items':>6} {'numeric':>8}"
    print(hdr)
    print("-" * len(hdr))
    for v in ("clean", "medium", "severe"):
        if v not in summary["by_variant"]:
            continue
        s = summary["by_variant"][v]
        print(
            f"{v:<10} {s['total']:>5} "
            f"{s['table_rate']:>5.1%} {s['header_rate']:>5.1%} "
            f"{s['col6_rate']:>5.1%} {s['item_match_rate']:>6.1%} "
            f"{s['numeric_correct']:>3}/{s['numeric_total']:<3}"
        )
    print("-" * len(hdr))
    o = summary["overall"]
    print(
        f"{'OVERALL':<10} {o['total']:>5} "
        f"{o['table_rate']:>5.1%} {o['header_rate']:>5.1%} "
        f"{o['col6_rate']:>5.1%} {o['item_match_rate']:>6.1%} "
        f"{o['numeric_correct']:>3}/{o['numeric_total']:<3}"
    )
    print("=" * 72)
    print("Field accuracy (overall):")
    for f in ("sku", "quantity", "unit_price", "total"):
        fa = o["field_accuracy"].get(f, {})
        c, t, r = fa.get("correct", 0), fa.get("total", 0), fa.get("rate", 0)
        print(f"  {f:<14} {c:>5}/{t:<5} = {r:.1%}")
    print("=" * 72)


if __name__ == "__main__":
    main()
