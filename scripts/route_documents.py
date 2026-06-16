#!/usr/bin/env python3
"""
Batch Ingestion Routing CLI
============================
Routes all documents in one or more directories through the IngestionRouter,
producing a master manifest that tells downstream phases which files need OCR
and which have pre-extracted text.

Usage
-----
    python scripts/route_documents.py \\
        --pdf-dir data/synthetic/raw_pdfs \\
        --image-dir data/synthetic/degraded/images \\
        --output data/routing_results/manifest.json \\
        --workers 8

Outputs
-------
- ``data/routing_results/manifest.json``        — master manifest (every doc)
- ``data/routing_results/routing_report.md``     — human-readable summary
- ``data/routing_results/extracted_text/``       — .txt files for vector docs
- ``data/routing_results/ocr_queue/``            — .json queue items for scanned docs
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# Ensure project root is importable
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ml_tools.routing import (  # noqa: E402
    DocType,
    IngestionManifest,
    IngestionRouter,
    RouterConfig,
    RouterOrchestrator,
    RouteResult,
)

logger = logging.getLogger("route_documents")

# ── Multiprocessing worker ──────────────────────────────────────────

# Per-process router instance (lazy init — avoids pickling PyMuPDF state)
_router: Optional[IngestionRouter] = None


def _get_router() -> IngestionRouter:
    global _router
    if _router is None:
        _router = IngestionRouter()
    return _router


def _route_one(file_path: str) -> Dict[str, Any]:
    """Route a single file. Returns JSON-serialisable dict."""
    router = _get_router()
    result = router.route(file_path)
    return json.loads(result.model_dump_json())


# ── File discovery ──────────────────────────────────────────────────

SUPPORTED_EXTS = {".pdf", ".png", ".jpg", ".jpeg", ".tiff", ".tif", ".bmp"}


def discover_files(directories: List[Path]) -> List[str]:
    """Recursively find all supported files in the given directories."""
    found: List[str] = []
    for d in directories:
        if not d.exists():
            logger.warning("Directory does not exist: %s", d)
            continue
        if d.is_file() and d.suffix.lower() in SUPPORTED_EXTS:
            found.append(str(d.resolve()))
            continue
        for root, _dirs, files in os.walk(d):
            for fname in sorted(files):
                if Path(fname).suffix.lower() in SUPPORTED_EXTS:
                    found.append(str(Path(root, fname).resolve()))
    return sorted(set(found))


# ── Output writers ──────────────────────────────────────────────────


def write_extracted_text(
    results: List[Dict[str, Any]], output_dir: Path
) -> int:
    """Write .txt files for all vector docs with extracted text."""
    txt_dir = output_dir / "extracted_text"
    txt_dir.mkdir(parents=True, exist_ok=True)
    count = 0
    for r in results:
        if r.get("route") == "vector" and r.get("extracted_text"):
            et = r["extracted_text"]
            if et["char_count"] > 0:
                txt_path = txt_dir / (Path(r["file_name"]).stem + ".txt")
                txt_path.write_text(et["full_text"], encoding="utf-8")
                count += 1
    return count


def write_ocr_queue(
    results: List[Dict[str, Any]], output_dir: Path
) -> int:
    """Write per-doc OCR queue JSON files for all scanned docs."""
    ocr_dir = output_dir / "ocr_queue"
    ocr_dir.mkdir(parents=True, exist_ok=True)
    count = 0
    for r in results:
        if r.get("route") == "scanned" and r.get("ocr_queue"):
            ocr_path = ocr_dir / (Path(r["file_name"]).stem + ".json")
            ocr_path.write_text(
                json.dumps(r["ocr_queue"], indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            count += 1
    return count


def build_manifest(
    results: List[Dict[str, Any]], elapsed: float, workers: int
) -> Dict[str, Any]:
    """Build the master manifest dict from route results."""
    from datetime import datetime, timezone

    vector_count = sum(1 for r in results if r.get("route") == "vector")
    scanned_count = sum(1 for r in results if r.get("route") == "scanned")
    mixed_count = sum(1 for r in results if r.get("doc_type") == "mixed")
    error_count = sum(1 for r in results if r.get("status") == "error")

    vector_text_extracted = sum(
        1
        for r in results
        if r.get("route") == "vector"
        and r.get("status") == "extracted"
        and r.get("extracted_text", {}).get("char_count", 0) > 0
    )
    total_chars = sum(
        r.get("extracted_text", {}).get("char_count", 0)
        for r in results
        if r.get("route") == "vector"
    )
    ocr_queued = sum(
        1 for r in results if r.get("status") == "queued_for_ocr"
    )
    total_routed = sum(
        1
        for r in results
        if r.get("status") in ("extracted", "queued_for_ocr")
    )

    return {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "total_files": len(results),
        "total_routed": total_routed,
        "vector_count": vector_count,
        "scanned_count": scanned_count,
        "mixed_count": mixed_count,
        "error_count": error_count,
        "vector_text_extracted": vector_text_extracted,
        "total_chars_extracted": total_chars,
        "ocr_queued": ocr_queued,
        "processing_time_s": round(elapsed, 2),
        "results": results,
        "config": {
            "mixed_route_strategy": "scanned",
            "workers": workers,
            "supported_extensions": sorted(SUPPORTED_EXTS),
        },
    }


def build_report(manifest: Dict[str, Any]) -> str:
    """Generate a human-readable markdown routing report."""
    lines = [
        "# Ingestion Routing Report",
        "",
        f"**Created:** {manifest['created_at']}",
        f"**Processing time:** {manifest['processing_time_s']:.1f}s "
        f"({manifest['total_files'] / max(manifest['processing_time_s'], 0.01):.0f} docs/s)",
        f"**Workers:** {manifest['config']['workers']}",
        "",
        "## Summary",
        "",
        "| Metric | Value |",
        "|--------|-------|",
        f"| Total files | {manifest['total_files']:,} |",
        f"| Successfully routed | {manifest['total_routed']:,} |",
        f"| Errors | {manifest['error_count']:,} |",
        "",
        "## Route Distribution",
        "",
        "| Route | Count |",
        "|-------|-------|",
        f"| Vector (text extracted) | {manifest['vector_count']:,} |",
        f"| Scanned (queued for OCR) | {manifest['scanned_count']:,} |",
        f"| Mixed | {manifest['mixed_count']:,} |",
        "",
        "## Extraction Stats",
        "",
        f"- Vector docs with text extracted: "
        f"{manifest['vector_text_extracted']:,}/{manifest['vector_count']:,}",
        f"- Total characters extracted: {manifest['total_chars_extracted']:,}",
        f"- Average chars per vector doc: "
        f"{manifest['total_chars_extracted'] / max(manifest['vector_count'], 1):,.0f}",
        f"- OCR queue size: {manifest['ocr_queued']:,}",
        "",
    ]

    # ── OCR queue breakdown by degradation variant ──
    scanned_results = [
        r for r in manifest["results"] if r.get("route") == "scanned"
    ]
    if scanned_results:
        from collections import Counter

        variants = Counter()
        dpi_buckets = Counter()
        for r in scanned_results:
            ocr = r.get("ocr_queue", {})
            var = ocr.get("degradation_variant") or "unknown"
            variants[var] += 1
            dpi = ocr.get("estimated_dpi", 0)
            if dpi < 150:
                dpi_buckets["<150 DPI"] += 1
            elif dpi < 200:
                dpi_buckets["150-200 DPI"] += 1
            elif dpi < 300:
                dpi_buckets["200-300 DPI"] += 1
            else:
                dpi_buckets[">=300 DPI"] += 1

        lines.append("## OCR Queue Breakdown")
        lines.append("")
        lines.append("### By degradation variant")
        lines.append("")
        lines.append("| Variant | Count |")
        lines.append("|---------|-------|")
        for var, cnt in sorted(variants.items()):
            lines.append(f"| {var} | {cnt:,} |")
        lines.append("")

        lines.append("### By estimated DPI")
        lines.append("")
        lines.append("| DPI range | Count |")
        lines.append("|-----------|-------|")
        for bucket, cnt in sorted(dpi_buckets.items()):
            lines.append(f"| {bucket} | {cnt:,} |")
        lines.append("")

    # ── Language distribution for vector docs ──
    vector_results = [
        r for r in manifest["results"] if r.get("route") == "vector"
    ]
    if vector_results:
        from collections import Counter

        langs = Counter()
        for r in vector_results:
            lang = r.get("extracted_text", {}).get("language_hint") or "unknown"
            langs[lang] += 1

        lines.append("## Vector Document Languages")
        lines.append("")
        lines.append("| Language hint | Count |")
        lines.append("|---------------|-------|")
        for lang, cnt in sorted(langs.items(), key=lambda x: -x[1]):
            lines.append(f"| {lang} | {cnt:,} |")
        lines.append("")

    # ── Errors ──
    if manifest["error_count"] > 0:
        errors = [r for r in manifest["results"] if r.get("status") == "error"]
        lines.append("## Errors")
        lines.append("")
        for e in errors[:20]:
            lines.append(f"- `{e['file_name']}`: {e.get('error', 'unknown')}")
        if len(errors) > 20:
            lines.append(f"- ... and {len(errors) - 20} more")
        lines.append("")

    # ── Acceptance criteria check ──
    lines.append("## Acceptance Criteria")
    lines.append("")
    checks = [
        (
            "All documents routed",
            manifest["total_routed"] == manifest["total_files"],
            f"{manifest['total_routed']:,}/{manifest['total_files']:,}",
        ),
        (
            "No missing files",
            manifest["error_count"] == 0,
            f"{manifest['error_count']} errors",
        ),
        (
            "Vector text extracted",
            manifest["vector_text_extracted"] == manifest["vector_count"]
            and manifest["vector_count"] > 0,
            f"{manifest['vector_text_extracted']:,}/{manifest['vector_count']:,}",
        ),
        (
            "Scanned docs have OCR metadata",
            manifest["ocr_queued"] == manifest["scanned_count"]
            and manifest["scanned_count"] > 0,
            f"{manifest['ocr_queued']:,}/{manifest['scanned_count']:,}",
        ),
    ]
    lines.append("| Check | Pass | Detail |")
    lines.append("|-------|------|--------|")
    for name, passed, detail in checks:
        lines.append(f"| {name} | {'✅' if passed else '❌'} | {detail} |")
    lines.append("")

    return "\n".join(lines)


# ── Main ────────────────────────────────────────────────────────────


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Batch route documents through the IngestionRouter",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--pdf-dir",
        type=Path,
        default=Path("data/synthetic/raw_pdfs"),
        help="Directory containing vector PDFs",
    )
    parser.add_argument(
        "--image-dir",
        type=Path,
        default=Path("data/synthetic/degraded/images"),
        help="Directory containing scanned/degraded images",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/routing_results/manifest.json"),
        help="Path for the master manifest JSON",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=8,
        help="Number of parallel worker processes (default: 8)",
    )
    parser.add_argument(
        "--save-text",
        action="store_true",
        default=True,
        help="Save extracted text as per-doc .txt files",
    )
    parser.add_argument(
        "--save-ocr-queue",
        action="store_true",
        default=True,
        help="Save per-doc OCR queue JSON files",
    )
    parser.add_argument(
        "--mixed-route",
        choices=["scanned", "vector"],
        default="scanned",
        help="Routing policy for MIXED documents (default: scanned)",
    )
    parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="Enable debug logging",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    # ── Discover files ──
    directories = [d for d in [args.pdf_dir, args.image_dir] if d]
    files = discover_files(directories)
    logger.info("Discovered %d files in %d directories", len(files), len(directories))

    if not files:
        logger.error("No files found — check --pdf-dir and --image-dir")
        return 1

    # ── Route ──
    t0 = time.perf_counter()
    results: List[Dict[str, Any]] = []

    if args.workers > 1 and len(files) > 1:
        logger.info("Routing with %d workers ...", args.workers)
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            futures = {pool.submit(_route_one, f): f for f in files}
            done = 0
            for future in as_completed(futures):
                results.append(future.result())
                done += 1
                if done % 200 == 0:
                    logger.info("Routed %d/%d files", done, len(files))
    else:
        logger.info("Routing sequentially ...")
        router = IngestionRouter()
        for i, f in enumerate(files, 1):
            result = router.route(f)
            results.append(json.loads(result.model_dump_json()))
            if i % 200 == 0:
                logger.info("Routed %d/%d files", i, len(files))

    elapsed = time.perf_counter() - t0
    logger.info("Routing complete in %.1fs", elapsed)

    # Sort results by filename for deterministic output
    results.sort(key=lambda r: r.get("file_name", ""))

    # ── Build manifest ──
    manifest = build_manifest(results, elapsed, args.workers)

    # ── Write outputs ──
    output_dir = args.output.parent
    output_dir.mkdir(parents=True, exist_ok=True)

    # Manifest JSON
    args.output.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    logger.info("Manifest → %s", args.output)

    # Routing report
    report = build_report(manifest)
    report_path = output_dir / "routing_report.md"
    report_path.write_text(report, encoding="utf-8")
    logger.info("Report → %s", report_path)

    # Extracted text files
    if args.save_text:
        txt_count = write_extracted_text(results, output_dir)
        logger.info("Extracted text files → %s (%d files)", output_dir / "extracted_text", txt_count)

    # OCR queue files
    if args.save_ocr_queue:
        ocr_count = write_ocr_queue(results, output_dir)
        logger.info("OCR queue files → %s (%d files)", output_dir / "ocr_queue", ocr_count)

    # ── Print summary ──
    print()
    print("=" * 60)
    print("INGESTION ROUTING COMPLETE")
    print("=" * 60)
    print(f"  Total files:     {manifest['total_files']:>8,}")
    print(f"  Vector route:    {manifest['vector_count']:>8,}")
    print(f"  Scanned route:   {manifest['scanned_count']:>8,}")
    print(f"  Errors:          {manifest['error_count']:>8,}")
    print(f"  Text extracted:  {manifest['vector_text_extracted']:>8,} docs")
    print(f"  Total chars:     {manifest['total_chars_extracted']:>8,}")
    print(f"  OCR queued:      {manifest['ocr_queued']:>8,}")
    print(f"  Time:            {manifest['processing_time_s']:>8.1f}s")
    print(f"  Throughput:      {manifest['total_files'] / max(elapsed, 0.01):>8.0f} docs/s")
    print("=" * 60)

    # ── Acceptance check ──
    all_ok = (
        manifest["total_routed"] == manifest["total_files"]
        and manifest["error_count"] == 0
        and manifest["vector_text_extracted"] == manifest["vector_count"]
        and manifest["ocr_queued"] == manifest["scanned_count"]
    )

    if all_ok:
        print("\n✅ ALL ACCEPTANCE CRITERIA PASSED")
        return 0
    else:
        print("\n❌ SOME CHECKS FAILED — see report")
        return 1


if __name__ == "__main__":
    sys.exit(main())
