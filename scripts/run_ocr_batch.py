#!/usr/bin/env python3
"""
Phase 3.1 — OCR Batch Runner
=============================
CLI script for running PaddleOCR Thai-text recognition across the full
set of degraded procurement document images.

Features
--------
- Reads OCR queue metadata from ``data/routing_results/ocr_queue/``.
- Processes all 1,500 images (or a configurable subset for testing).
- Uses multiprocessing Pool for parallel OCR (2 workers on 16 GB).
- Writes per-image JSON results to ``data/ocr_results/``.
- Generates an aggregate batch summary report.

Usage
-----
    # Full batch (all 1,500 images)
    python scripts/run_ocr_batch.py

    # Test on first 100 images
    python scripts/run_ocr_batch.py --limit 100

    # Custom paths / worker count
    python scripts/run_ocr_batch.py \\
        --images-dir data/synthetic/degraded/images \\
        --ocr-queue-dir data/routing_results/ocr_queue \\
        --output-dir data/ocr_results \\
        --workers 2

    # Skip already-processed images (resume)
    python scripts/run_ocr_batch.py --skip-existing
"""
from __future__ import annotations

import argparse
import json
import logging
import multiprocessing
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# Ensure project root is importable
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from ml_tools.ocr import OCRProcessor, OCRProcessorConfig  # noqa: E402
from ml_tools.ocr.models import OCRResult  # noqa: E402
from ml_tools.ocr.processor import (  # noqa: E402
    _pool_init,
    _pool_process,
)

logger = logging.getLogger("ocr_batch")


# ────────────────────────────────────────────────────────────────────
#  Helpers
# ────────────────────────────────────────────────────────────────────

def discover_images(
    images_dir: Path,
    ocr_queue_dir: Path,
    limit: Optional[int] = None,
    skip_existing: Optional[Path] = None,
) -> List[Tuple[str, Optional[str]]]:
    """Build the list of (image_path, degradation_variant) work items.

    Reads OCR queue JSONs for metadata, falls back to filename inference.
    """
    work: List[Tuple[str, Optional[str]]] = []

    # Build variant lookup from OCR queue
    variant_map: Dict[str, str] = {}
    if ocr_queue_dir.exists():
        for qf in sorted(ocr_queue_dir.glob("*.json")):
            try:
                meta = json.loads(qf.read_text(encoding="utf-8"))
                name = Path(meta.get("image_path", qf.stem)).stem
                variant_map[name] = meta.get("degradation_variant")
            except Exception:
                pass

    # Existing results for skip
    done: set = set()
    if skip_existing and skip_existing.exists():
        done = {f.stem for f in skip_existing.glob("*.json")}

    images = sorted(images_dir.glob("*.png"))
    for img_path in images:
        if img_path.stem in done:
            continue
        variant = variant_map.get(img_path.stem)
        if variant is None:
            # Infer from filename: DOC-00001_severe.png -> "severe"
            for v in ("clean", "medium", "severe"):
                if v in img_path.stem:
                    variant = v
                    break
        work.append((str(img_path), variant))

    if limit:
        work = work[:limit]
    return work


def run_sequential(
    work: List[Tuple[str, Optional[str]]],
    config: OCRProcessorConfig,
    output_dir: Path,
) -> List[Dict]:
    """Process images sequentially (single worker)."""
    proc = OCRProcessor(config=config)
    _ = proc.engine  # pre-init
    results: List[Dict] = []
    total = len(work)
    for i, (path, variant) in enumerate(work):
        result = proc.process(path, degradation_variant=variant)
        OCRProcessor.save_result(result, output_dir)
        results.append({
            "source_name": result.source_name,
            "total_blocks": result.total_blocks,
            "mean_confidence": result.mean_confidence,
            "processing_time_ms": result.processing_time_ms,
            "error": result.error,
        })
        if (i + 1) % 10 == 0 or (i + 1) == total:
            ok = sum(1 for r in results if r["error"] is None)
            logger.info(
                "  [%d/%d] ok=%d err=%d", i + 1, total, ok, len(results) - ok,
            )
    return results


def run_parallel(
    work: List[Tuple[str, Optional[str]]],
    config: OCRProcessorConfig,
    output_dir: Path,
    num_workers: int,
) -> List[Dict]:
    """Process images in parallel using multiprocessing.Pool."""
    with multiprocessing.Pool(
        processes=num_workers,
        initializer=_pool_init,
        initargs=(config, str(output_dir)),
    ) as pool:
        total = len(work)
        results: List[Dict] = []
        for i, res in enumerate(pool.imap_unordered(_pool_process, work)):
            results.append(res)
            if (len(results)) % 10 == 0 or len(results) == total:
                ok = sum(1 for r in results if r["error"] is None)
                logger.info(
                    "  [%d/%d] ok=%d err=%d",
                    len(results), total, ok, len(results) - ok,
                )
        return results


def write_summary(
    results: List[Dict],
    output_dir: Path,
    elapsed_s: float,
) -> Path:
    """Write an aggregate JSON + Markdown summary."""
    total = len(results)
    ok = [r for r in results if r["error"] is None]
    err = [r for r in results if r["error"] is not None]
    confidences = [r["mean_confidence"] for r in ok if r["total_blocks"] > 0]
    blocks = [r["total_blocks"] for r in ok]
    times = [r["processing_time_ms"] for r in ok]

    avg_conf = sum(confidences) / len(confidences) if confidences else 0.0
    avg_blocks = sum(blocks) / len(blocks) if blocks else 0.0
    avg_time = sum(times) / len(times) if times else 0.0

    summary = {
        "total_images": total,
        "successful": len(ok),
        "failed": len(err),
        "total_blocks_extracted": sum(blocks),
        "avg_blocks_per_image": round(avg_blocks, 1),
        "avg_confidence": round(avg_conf, 4),
        "min_confidence": round(min(confidences), 4) if confidences else 0.0,
        "max_confidence": round(max(confidences), 4) if confidences else 0.0,
        "avg_processing_time_ms": round(avg_time, 1),
        "total_wall_time_s": round(elapsed_s, 1),
        "throughput_imgs_per_min": round(total / elapsed_s * 60, 1) if elapsed_s else 0,
        "errors": [
            {"source_name": r["source_name"], "error": r["error"]} for r in err[:20]
        ],
    }

    summary_path = output_dir / "batch_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    # Markdown report
    md_path = output_dir / "batch_summary.md"
    md_lines = [
        "# OCR Batch Summary",
        "",
        f"- **Images processed:** {total}",
        f"- **Successful:** {len(ok)}",
        f"- **Failed:** {len(err)}",
        f"- **Total text blocks:** {summary['total_blocks_extracted']}",
        f"- **Avg blocks/image:** {summary['avg_blocks_per_image']}",
        f"- **Avg confidence:** {summary['avg_confidence']:.4f}",
        f"- **Confidence range:** {summary['min_confidence']:.4f} – {summary['max_confidence']:.4f}",
        f"- **Avg processing time:** {summary['avg_processing_time_ms']:.0f} ms/image",
        f"- **Wall time:** {summary['total_wall_time_s']:.1f}s ({summary['throughput_imgs_per_min']:.1f} imgs/min)",
        "",
    ]
    if err:
        md_lines.append("## Errors")
        for e in err[:20]:
            md_lines.append(f"- `{e['source_name']}`: {e['error']}")
    md_path.write_text("\n".join(md_lines), encoding="utf-8")

    return summary_path


# ────────────────────────────────────────────────────────────────────
#  Main
# ────────────────────────────────────────────────────────────────────

def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run PaddleOCR Thai-text recognition batch on degraded images.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--images-dir", type=Path,
        default=PROJECT_ROOT / "data" / "synthetic" / "degraded" / "images",
        help="Directory of degraded PNG images to OCR.",
    )
    parser.add_argument(
        "--ocr-queue-dir", type=Path,
        default=PROJECT_ROOT / "data" / "routing_results" / "ocr_queue",
        help="Directory of OCR queue JSON metadata.",
    )
    parser.add_argument(
        "--output-dir", type=Path,
        default=PROJECT_ROOT / "data" / "ocr_results",
        help="Output directory for per-image OCR JSON results.",
    )
    parser.add_argument(
        "--limit", type=int, default=None,
        help="Process only the first N images (for testing).",
    )
    parser.add_argument(
        "--workers", type=int, default=2,
        help="Number of parallel worker processes (default: 2).",
    )
    parser.add_argument(
        "--sequential", action="store_true",
        help="Run in single-process mode (no multiprocessing).",
    )
    parser.add_argument(
        "--skip-existing", action="store_true",
        help="Skip images that already have a result JSON.",
    )
    parser.add_argument(
        "--score-thresh", type=float, default=0.5,
        help="Minimum recognition confidence to keep a block (default: 0.5).",
    )
    parser.add_argument(
        "--verbose", "-v", action="store_true",
        help="Enable debug logging.",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%H:%M:%S",
    )

    # Validate paths
    if not args.images_dir.exists():
        logger.error("Images dir not found: %s", args.images_dir)
        return 1

    args.output_dir.mkdir(parents=True, exist_ok=True)

    # Discover work
    work = discover_images(
        args.images_dir,
        args.ocr_queue_dir,
        limit=args.limit,
        skip_existing=args.output_dir if args.skip_existing else None,
    )
    if not work:
        logger.warning("No images to process.")
        return 0

    logger.info("OCR Batch: %d images → %s", len(work), args.output_dir)
    logger.info("  workers=%d mode=%s", args.workers, "sequential" if args.sequential else "parallel")

    # Config
    config = OCRProcessorConfig(
        num_workers=args.workers,
        text_rec_score_thresh=args.score_thresh,
    )

    # Run
    t0 = time.time()
    if args.sequential or args.workers <= 1:
        results = run_sequential(work, config, args.output_dir)
    else:
        results = run_parallel(work, config, args.output_dir, args.workers)
    elapsed = time.time() - t0

    # Summary
    summary_path = write_summary(results, args.output_dir, elapsed)
    ok = sum(1 for r in results if r["error"] is None)
    err = len(results) - ok
    logger.info(
        "DONE: %d ok, %d err in %.1fs (%.1f imgs/min) — summary: %s",
        ok, err, elapsed, len(results) / elapsed * 60, summary_path,
    )
    return 0 if err == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
