#!/usr/bin/env python3
"""
Batch Document Classification CLI
=================================
Classifies all documents in one or more directories, writes per-document
JSON results, and generates a classification report (accuracy, confusion
matrix, confidence statistics).

Usage
-----
    python scripts/classify_documents.py \\
        --pdf-dir data/synthetic/raw_pdfs \\
        --image-dir data/synthetic/degraded/images \\
        --output-dir data/routing_results \\
        --workers 8

Ground-truth labels
-------------------
Files in ``--pdf-dir``        are expected to be VECTOR.
Files in ``--image-dir``      are expected to be SCANNED.
These expectations drive the accuracy / confusion-matrix report.

Outputs
-------
- ``data/routing_results/per_doc/``  — one JSON per document
- ``data/routing_results/classification_report.json``
- ``data/routing_results/classification_report.md``
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# Ensure project root is importable
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ml_tools.routing import (  # noqa: E402
    ClassifierConfig,
    ClassificationResult,
    DocType,
    DocumentClassifier,
)

# ── Multiprocessing worker ──────────────────────────────────────────

# Module-level classifier instance — created lazily per process to avoid
# pickling the PyMuPDF/OpenCV state across process boundaries.
_classifier: Optional[DocumentClassifier] = None


def _get_classifier() -> DocumentClassifier:
    global _classifier
    if _classifier is None:
        _classifier = DocumentClassifier()
    return _classifier


def _classify_one(args: Tuple[str, str]) -> Dict:
    """Classify a single file. ``args`` = (file_path, expected_doc_type)."""
    file_path, expected = args
    clf = _get_classifier()
    result = clf.classify(file_path)
    data = json.loads(result.model_dump_json())
    data["expected_doc_type"] = expected
    data["correct"] = data["doc_type"] == expected
    return data


# ── Report generation ───────────────────────────────────────────────


def build_confusion_matrix(
    results: List[Dict],
) -> Dict[str, Dict[str, int]]:
    """Build a confusion matrix: matrix[actual][predicted] = count."""
    labels = [t.value for t in DocType]
    matrix: Dict[str, Dict[str, int]] = {
        actual: {pred: 0 for pred in labels} for actual in labels
    }
    for r in results:
        actual = r["expected_doc_type"]
        pred = r["doc_type"]
        if actual in matrix and pred in matrix.get(actual, {}):
            matrix[actual][pred] += 1
    return matrix


def compute_metrics(
    results: List[Dict], matrix: Dict[str, Dict[str, int]]
) -> Dict:
    """Compute overall accuracy + per-class precision/recall/F1."""
    total = len(results)
    correct = sum(1 for r in results if r["correct"])
    accuracy = correct / total if total > 0 else 0.0

    labels = [t.value for t in DocType]
    per_class: Dict[str, Dict] = {}

    for label in labels:
        tp = matrix.get(label, {}).get(label, 0)
        fp = sum(matrix.get(other, {}).get(label, 0) for other in labels if other != label)
        fn = sum(matrix.get(label, {}).get(other, 0) for other in labels if other != label)
        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (
            2 * precision * recall / (precision + recall)
            if (precision + recall) > 0
            else 0.0
        )
        per_class[label] = {
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
            "support": tp + fn,
        }

    # Confidence statistics
    confidences = [r["confidence"] for r in results]
    conf_stats = {
        "mean": round(sum(confidences) / len(confidences), 4) if confidences else 0,
        "min": round(min(confidences), 4) if confidences else 0,
        "max": round(max(confidences), 4) if confidences else 0,
        "below_0.9": sum(1 for c in confidences if c < 0.9),
    }

    # Per-expected-type breakdown
    type_breakdown: Dict[str, Dict] = {}
    for label in labels:
        subset = [r for r in results if r["expected_doc_type"] == label]
        if subset:
            type_breakdown[label] = {
                "count": len(subset),
                "correct": sum(1 for r in subset if r["correct"]),
                "accuracy": round(
                    sum(1 for r in subset if r["correct"]) / len(subset), 4
                ),
                "mean_confidence": round(
                    sum(r["confidence"] for r in subset) / len(subset), 4
                ),
            }

    # Error examples
    errors = [
        {
            "file": r["file_name"],
            "expected": r["expected_doc_type"],
            "predicted": r["doc_type"],
            "confidence": r["confidence"],
        }
        for r in results
        if not r["correct"]
    ][:20]

    return {
        "total_documents": total,
        "correct": correct,
        "accuracy": round(accuracy, 4),
        "per_class": per_class,
        "confidence_stats": conf_stats,
        "type_breakdown": type_breakdown,
        "error_examples": errors,
    }


def generate_markdown_report(
    metrics: Dict,
    matrix: Dict[str, Dict[str, int]],
    elapsed: float,
    workers: int,
) -> str:
    """Render a human-readable Markdown report."""
    lines: List[str] = []
    lines.append("# Phase 2.1 — Document Type Classification Report\n")
    lines.append(f"**Generated:** {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
    lines.append(f"**Processing time:** {elapsed:.1f}s ({workers} workers)\n")
    lines.append(f"**Total documents:** {metrics['total_documents']}\n\n")

    # Summary
    lines.append("## Summary\n")
    lines.append(f"- **Overall accuracy:** {metrics['accuracy']:.2%}")
    lines.append(f"- **Correct:** {metrics['correct']} / {metrics['total_documents']}")
    cs = metrics["confidence_stats"]
    lines.append(
        f"- **Confidence:** mean={cs['mean']:.4f}, "
        f"min={cs['min']:.4f}, max={cs['max']:.4f}"
    )
    lines.append(f"- **Below 0.9 confidence:** {cs['below_0.9']}\n")

    # Per-type breakdown
    lines.append("## Per-Expected-Type Breakdown\n")
    lines.append("| Expected | Count | Correct | Accuracy | Mean Conf |")
    lines.append("|----------|-------|---------|----------|-----------|")
    for label, info in metrics["type_breakdown"].items():
        lines.append(
            f"| {label} | {info['count']} | {info['correct']} | "
            f"{info['accuracy']:.2%} | {info['mean_confidence']:.4f} |"
        )
    lines.append("")

    # Confusion matrix
    labels = [t.value for t in DocType]
    lines.append("## Confusion Matrix\n")
    lines.append("Rows = **expected (actual)**, Columns = **predicted**\n")
    header = "| | " + " | ".join(labels) + " |"
    sep = "|---|" + "|".join(["---" for _ in labels]) + "|"
    lines.append(header)
    lines.append(sep)
    for actual in labels:
        row = f"| **{actual}** |"
        for pred in labels:
            val = matrix.get(actual, {}).get(pred, 0)
            row += f" {val} |"
        lines.append(row)
    lines.append("")

    # Per-class metrics
    lines.append("## Per-Class Metrics\n")
    lines.append("| Class | Precision | Recall | F1 | Support |")
    lines.append("|-------|-----------|--------|----|---------|")
    for label, m in metrics["per_class"].items():
        lines.append(
            f"| {label} | {m['precision']:.4f} | {m['recall']:.4f} | "
            f"{m['f1']:.4f} | {m['support']} |"
        )
    lines.append("")

    # Errors
    if metrics["error_examples"]:
        lines.append("## Misclassified Documents (up to 20)\n")
        lines.append("| File | Expected | Predicted | Confidence |")
        lines.append("|------|----------|-----------|------------|")
        for e in metrics["error_examples"]:
            lines.append(
                f"| {e['file']} | {e['expected']} | {e['predicted']} | "
                f"{e['confidence']:.4f} |"
            )
    else:
        lines.append("## Misclassified Documents\n\n**None** — perfect classification!\n")

    lines.append("\n---\n")
    lines.append("*Generated by `scripts/classify_documents.py`*\n")

    return "\n".join(lines)


# ── Main ────────────────────────────────────────────────────────────


def collect_files(
    pdf_dir: Optional[Path],
    image_dir: Optional[Path],
) -> List[Tuple[str, str]]:
    """Collect (file_path, expected_doc_type) pairs from input directories."""
    tasks: List[Tuple[str, str]] = []

    if pdf_dir and pdf_dir.is_dir():
        for p in sorted(pdf_dir.glob("*.pdf")):
            tasks.append((str(p), DocType.VECTOR.value))

    if image_dir and image_dir.is_dir():
        exts = {".png", ".jpg", ".jpeg", ".tiff", ".tif", ".bmp"}
        for p in sorted(image_dir.iterdir()):
            if p.suffix.lower() in exts:
                tasks.append((str(p), DocType.SCANNED.value))

    return tasks


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Batch classify documents as scanned / vector / mixed"
    )
    ap.add_argument(
        "--pdf-dir",
        type=Path,
        default=Path("data/synthetic/raw_pdfs"),
        help="Directory of vector PDFs (expected: vector)",
    )
    ap.add_argument(
        "--image-dir",
        type=Path,
        default=Path("data/synthetic/degraded/images"),
        help="Directory of degraded images (expected: scanned)",
    )
    ap.add_argument(
        "--output-dir",
        type=Path,
        default=Path("data/routing_results"),
        help="Output directory for results + report",
    )
    ap.add_argument(
        "--workers",
        type=int,
        default=8,
        help="Number of parallel worker processes",
    )
    ap.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Limit number of files (for quick testing)",
    )
    args = ap.parse_args()

    # ── Collect files ──
    tasks = collect_files(args.pdf_dir, args.image_dir)
    if args.limit:
        tasks = tasks[: args.limit]

    if not tasks:
        print("ERROR: No files found to classify.", file=sys.stderr)
        return 1

    print(f"Classifying {len(tasks)} documents with {args.workers} workers…")

    # ── Output dirs ──
    per_doc_dir = args.output_dir / "per_doc"
    per_doc_dir.mkdir(parents=True, exist_ok=True)

    # ── Classify ──
    start = time.time()
    results: List[Dict] = []

    if args.workers <= 1:
        for i, task in enumerate(tasks):
            result = _classify_one(task)
            results.append(result)
            if (i + 1) % 200 == 0:
                print(f"  …{i + 1}/{len(tasks)} done")
    else:
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            futures = {pool.submit(_classify_one, t): t for t in tasks}
            done = 0
            for future in as_completed(futures):
                results.append(future.result())
                done += 1
                if done % 200 == 0:
                    print(f"  …{done}/{len(tasks)} done")

    elapsed = time.time() - start
    print(f"Done in {elapsed:.1f}s")

    # Sort results for deterministic output
    results.sort(key=lambda r: r["file_name"])

    # ── Write per-document JSON ──
    for r in results:
        out_path = per_doc_dir / (Path(r["file_name"]).stem + ".json")
        out_path.write_text(json.dumps(r, indent=2, ensure_ascii=False))

    # ── Build report ──
    matrix = build_confusion_matrix(results)
    metrics = compute_metrics(results, matrix)
    metrics["processing_time_s"] = round(elapsed, 2)
    metrics["workers"] = args.workers

    # JSON report
    report_json = {
        "metrics": metrics,
        "confusion_matrix": matrix,
    }
    (args.output_dir / "classification_report.json").write_text(
        json.dumps(report_json, indent=2, ensure_ascii=False)
    )

    # Markdown report
    md = generate_markdown_report(metrics, matrix, elapsed, args.workers)
    (args.output_dir / "classification_report.md").write_text(md)

    # ── Console summary ──
    print("\n" + "=" * 60)
    print(f"  Total documents : {metrics['total_documents']}")
    print(f"  Accuracy        : {metrics['accuracy']:.2%}")
    print(f"  Confidence      : mean={metrics['confidence_stats']['mean']:.4f}, "
          f"min={metrics['confidence_stats']['min']:.4f}")
    print(f"  Below 0.9 conf  : {metrics['confidence_stats']['below_0.9']}")
    print()
    print("  Confusion Matrix (rows=expected, cols=predicted):")
    labels = [t.value for t in DocType]
    hdr = f"    {'':>10s}" + "".join(f"{l:>10s}" for l in labels)
    print(hdr)
    for actual in labels:
        row = f"    {actual:>10s}"
        for pred in labels:
            row += f"{matrix.get(actual, {}).get(pred, 0):>10d}"
        print(row)
    print()
    print(f"  Report written to: {args.output_dir}/classification_report.md")
    print(f"  Per-doc JSONs in : {per_doc_dir}/")
    print("=" * 60)

    return 0


if __name__ == "__main__":
    sys.exit(main())
