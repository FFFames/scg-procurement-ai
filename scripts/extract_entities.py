#!/usr/bin/env python3
"""
Batch entity extraction for Thai procurement documents.

Processes all OCR results in data/ocr_results/, extracts structured entities
(company name, tax ID, dates, amounts, line items), and evaluates accuracy
against ground-truth labels in data/synthetic/labels/.

Usage
-----
    # Full batch (all 1500 files)
    python scripts/extract_entities.py

    # Single variant
    python scripts/extract_entities.py --variant clean

    # Specific files (glob)
    python scripts/extract_entities.py --pattern "DOC-0000*"

    # Skip evaluation
    python scripts/extract_entities.py --no-eval
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

# Ensure project root on sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from ml_tools.ocr.entity_extractor import EntityExtractor
from ml_tools.ocr.entity_models import ProcessedDocument


def main():
    parser = argparse.ArgumentParser(
        description="Batch entity extraction for Thai procurement documents"
    )
    parser.add_argument(
        "--ocr-dir",
        default=str(PROJECT_ROOT / "data" / "ocr_results"),
        help="Directory containing OCR result JSON files",
    )
    parser.add_argument(
        "--table-dir",
        default=str(PROJECT_ROOT / "data" / "table_results"),
        help="Directory containing table result JSON files",
    )
    parser.add_argument(
        "--labels-dir",
        default=str(PROJECT_ROOT / "data" / "synthetic" / "labels"),
        help="Directory containing ground-truth label JSON files",
    )
    parser.add_argument(
        "--output-dir",
        default=str(PROJECT_ROOT / "data" / "entity_results"),
        help="Output directory for entity result JSON files",
    )
    parser.add_argument(
        "--variant",
        choices=["clean", "medium", "severe"],
        default=None,
        help="Process only a specific degradation variant",
    )
    parser.add_argument(
        "--pattern",
        default=None,
        help="Glob pattern for file selection (e.g. 'DOC-0000*')",
    )
    parser.add_argument(
        "--no-eval",
        action="store_true",
        help="Skip evaluation against ground-truth labels",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Print per-document results",
    )
    args = parser.parse_args()

    ocr_dir = args.ocr_dir
    table_dir = args.table_dir
    labels_dir = args.labels_dir
    output_dir = args.output_dir

    print("=" * 70)
    print("Phase 3.3: Entity Extraction Batch Runner")
    print("=" * 70)
    print(f"  OCR dir:     {ocr_dir}")
    print(f"  Table dir:   {table_dir}")
    print(f"  Labels dir:  {labels_dir}")
    print(f"  Output dir:  {output_dir}")
    if args.variant:
        print(f"  Variant:     {args.variant}")
    print()

    # Collect files
    all_files = sorted(
        f for f in os.listdir(ocr_dir)
        if f.endswith(".json") and not f.startswith("_")
    )

    if args.variant:
        all_files = [f for f in all_files if args.variant in f]

    if args.pattern:
        import fnmatch
        all_files = [f for f in all_files if fnmatch.fnmatch(f, args.pattern + ".json")]

    print(f"Files to process: {len(all_files)}")
    print()

    if not all_files:
        print("No files found. Check your filters.")
        return

    # Initialize extractor
    extractor = EntityExtractor()

    # Create output dir
    os.makedirs(output_dir, exist_ok=True)

    # Process files
    start_time = time.time()
    results: list[ProcessedDocument] = []
    errors = 0

    for idx, fname in enumerate(all_files):
        ocr_path = os.path.join(ocr_dir, fname)
        table_path = os.path.join(table_dir, fname)
        if not os.path.exists(table_path):
            table_path = None

        try:
            result = extractor.extract(ocr_path, table_path)
            results.append(result)

            if result.error:
                errors += 1

            if args.verbose:
                print(f"  [{idx+1}/{len(all_files)}] {fname}")
                print(f"    company:  {result.get_value('company_name', '-')}")
                print(f"    tax_id:   {result.get_value('tax_id', '-')}")
                print(f"    doc_date: {result.get_value('document_date', '-')}")
                print(f"    subtotal: {result.get_value('subtotal', '-')}")
                print(f"    vat:      {result.get_value('vat_amount', '-')}")
                print(f"    total:    {result.get_value('grand_total', '-')}")
                print(f"    items:    {len(result.line_items)}")
                if result.validation_issues:
                    for issue in result.validation_issues:
                        print(f"    [{issue.severity}] {issue.message}")
                print()

        except Exception as e:
            errors += 1
            print(f"  [{idx+1}] ERROR: {fname}: {e}")
            results.append(ProcessedDocument(source_name=fname, error=str(e)))

        # Progress every 200 files
        if (idx + 1) % 200 == 0:
            elapsed = time.time() - start_time
            rate = (idx + 1) / elapsed
            print(f"  [{idx+1}/{len(all_files)}] {rate:.0f} files/sec")

    elapsed = time.time() - start_time
    print()
    print(f"Processing complete: {len(results)} files in {elapsed:.2f}s "
          f"({len(results)/elapsed:.0f} files/sec)")
    print(f"  Errors: {errors}")

    # Save individual results
    print()
    print("Saving entity results...")
    for result in results:
        # Normalize: DOC-00001_clean.png → DOC-00001_clean_entities.json
        base = result.source_name
        for ext in (".png", ".jpg", ".jpeg", ".json"):
            if base.endswith(ext):
                base = base[: -len(ext)]
                break
        out_name = f"{base}_entities.json"
        out_path = os.path.join(output_dir, out_name)
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(result.model_dump_json(indent=2, exclude_none=True))

    print(f"  Saved {len(results)} files to {output_dir}")

    # Evaluate
    if not args.no_eval and os.path.isdir(labels_dir):
        print()
        print("=" * 70)
        print("Evaluation against ground-truth labels")
        print("=" * 70)

        stats = extractor._evaluate(results, labels_dir)
        stats.total_files = len(results)
        stats.processed = len(results) - errors
        stats.errors = errors
        stats.elapsed_seconds = round(elapsed, 2)

        _print_stats(stats)

        # Save summary
        summary_path = os.path.join(output_dir, "_summary.json")
        with open(summary_path, "w", encoding="utf-8") as f:
            json.dump(stats.model_dump(), f, indent=2, ensure_ascii=False)
        print(f"\nSummary saved to: {summary_path}")

    print()
    print("Done.")


def _print_stats(stats):
    """Print human-readable evaluation statistics."""
    print()
    print(f"Total files:    {stats.total_files}")
    print(f"Processed:      {stats.processed}")
    print(f"Errors:         {stats.errors}")
    print(f"Success rate:   {stats.success_rate:.1%}")
    print(f"Elapsed:        {stats.elapsed_seconds:.2f}s")
    print()

    print("Field Accuracy (exact match):")
    print("-" * 50)
    for field, acc in sorted(stats.field_accuracy.items()):
        bar = "█" * int(acc * 30)
        print(f"  {field:20s} {acc:6.1%}  {bar}")

    print()
    print("Numeric Accuracy (within 2% tolerance):")
    print("-" * 50)
    for field, acc in sorted(stats.numeric_accuracy.items()):
        bar = "█" * int(acc * 30)
        print(f"  {field:20s} {acc:6.1%}  {bar}")

    print()
    print("Line Items:")
    print("-" * 50)
    print(f"  Count match:        {stats.line_item_count_match:6.1%}")
    for field, acc in sorted(stats.line_item_field_accuracy.items()):
        bar = "█" * int(acc * 30)
        print(f"  {field:20s} {acc:6.1%}  {bar}")

    print()
    print("Per-Variant Breakdown:")
    print("-" * 50)
    for variant in ["clean", "medium", "severe"]:
        if variant in stats.by_variant:
            vs = stats.by_variant[variant]
            print(f"  [{variant.upper()}] ({vs['count']} files)")
            for field, acc in sorted(vs["field_accuracy"].items()):
                bar = "█" * int(acc * 20)
                print(f"    {field:20s} {acc:6.1%}  {bar}")
            print()


if __name__ == "__main__":
    main()
