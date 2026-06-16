#!/usr/bin/env python3
"""
degrade_synthetic_docs.py
=========================
CLI wrapper for the Phase 1.2 image degradation pipeline.

Usage:
  python scripts/degrade_synthetic_docs.py \\
      --input data/synthetic/raw_pdfs \\
      --output data/synthetic/degraded \\
      --dpi 200 --seed 42

Options:
  --variants   Comma-separated subset of: clean,medium,severe (default: all)
  --limit      Process only the first N PDFs (for testing)
  --format     Output image format: png or jpg (default: png)
"""
from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

# Ensure project root is on sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from ml_tools.synthetic.degradation import (
    DegradationOrchestrator,
    VariantType,
)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Degrade synthetic PDF documents into realistic scanned images"
    )
    parser.add_argument(
        "--input",
        default="data/synthetic/raw_pdfs",
        help="Directory containing source PDFs",
    )
    parser.add_argument(
        "--output",
        default="data/synthetic/degraded",
        help="Output directory for degraded images + metadata",
    )
    parser.add_argument("--dpi", type=int, default=200, help="Rasterization DPI")
    parser.add_argument("--seed", type=int, default=42, help="Master RNG seed")
    parser.add_argument(
        "--variants",
        default="clean,medium,severe",
        help="Comma-separated variants: clean,medium,severe",
    )
    parser.add_argument("--limit", type=int, default=0, help="Process only N PDFs (0 = all)")
    parser.add_argument("--format", default="png", choices=["png", "jpg", "jpeg"])
    parser.add_argument(
        "--workers",
        type=int,
        default=0,
        help="Number of parallel workers (0 = auto-detect CPU count)",
    )
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%H:%M:%S",
    )

    # Parse variants
    variant_map = {
        "clean": VariantType.CLEAN,
        "medium": VariantType.MEDIUM,
        "severe": VariantType.SEVERE,
    }
    variants = [variant_map[v.strip()] for v in args.variants.split(",") if v.strip()]

    input_dir = PROJECT_ROOT / args.input
    output_dir = PROJECT_ROOT / args.output

    # Determine worker count
    import multiprocessing as mp

    num_workers = args.workers if args.workers > 0 else mp.cpu_count()
    print(f"Using {num_workers} workers (CPU count: {mp.cpu_count()})")

    orchestrator = DegradationOrchestrator(
        input_dir=input_dir,
        output_dir=output_dir,
        dpi=args.dpi,
        seed=args.seed,
        variants=variants,
        image_format=args.format,
        num_workers=num_workers,
    )

    # Handle --limit by monkey-patching discovery
    if args.limit > 0:
        original_discover = orchestrator._discover_pdfs
        orchestrator._discover_pdfs = lambda: original_discover()[: args.limit]

    t0 = time.time()
    records = orchestrator.process_all()
    elapsed = time.time() - t0

    # Summary
    print()
    print("=" * 60)
    print(f"  PDFs processed:    {len(set(r['doc_id'] for r in records))}")
    print(f"  Images generated:  {len(records)}")
    print(f"  Output directory:  {output_dir}")
    print(f"  DPI:               {args.dpi}")
    print(f"  Workers:           {num_workers}")
    print(f"  Time elapsed:      {elapsed:.1f}s")
    if elapsed > 0:
        print(f"  Throughput:        {len(records) / elapsed:.1f} img/s")
    print(f"  Variants:          {[v.value for v in variants]}")
    print("=" * 60)

    return 0


if __name__ == "__main__":
    sys.exit(main())
