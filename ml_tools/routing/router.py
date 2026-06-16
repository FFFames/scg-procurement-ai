"""
Ingestion Router
================
The ``IngestionRouter`` sits between the :class:`DocumentClassifier` and the
downstream processing pipelines.  It classifies each incoming file and then
dispatches it to the appropriate :class:`RouteStrategy` (vector extraction
or scanned OCR-queue).

The :class:`RouterOrchestrator` drives batch processing across an entire
dataset directory tree, collecting results into an
:class:`IngestionManifest` that serves as the master routing manifest for
all downstream phases.

Architecture
------------
::

    file ──▶ DocumentClassifier ──▶ ClassificationResult
                                        │
                                   IngestionRouter
                                        │ select strategy by doc_type
                            ┌───────────┴───────────┐
                            ▼                       ▼
                       VectorRoute             ScannedRoute
                            │                       │
                            ▼                       ▼
                       RouteResult            RouteResult
                            └───────────┬───────────┘
                                        ▼
                            RouterOrchestrator (batch)
                                        │
                                        ▼
                            IngestionManifest (JSON)

Usage
-----
>>> from ml_tools.routing.router import IngestionRouter
>>> router = IngestionRouter()
>>> result = router.route("path/to/doc.pdf")
>>> result.route        # 'vector'
>>> result.status       # 'extracted'

For batch processing use the CLI::

    python scripts/route_documents.py \\
        --pdf-dir data/synthetic/raw_pdfs \\
        --image-dir data/synthetic/degraded/images \\
        --output data/routing_results/manifest.json
"""
from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from pydantic import BaseModel, Field

from .classifier import (
    ClassifierConfig,
    ClassificationResult,
    DocType,
    DocumentClassifier,
    FileType,
)
from .strategies import (
    OCRQueueItem,
    RouteResult,
    RouteStrategy,
    ScannedRoute,
    VectorRoute,
)

logger = logging.getLogger(__name__)


# ────────────────────────────────────────────────────────────────────
#  Configuration & Manifest models
# ────────────────────────────────────────────────────────────────────


class RouterConfig(BaseModel):
    """Configuration for the IngestionRouter and Orchestrator."""

    # ── Classifier thresholds (delegated to DocumentClassifier) ──
    classifier: ClassifierConfig = Field(
        default_factory=ClassifierConfig,
        description="Thresholds passed through to DocumentClassifier",
    )

    # ── Mixed-document routing policy ──
    mixed_route_strategy: str = Field(
        "scanned",
        description=(
            "How to route MIXED documents: 'scanned' (default, safer for "
            "OCR coverage) or 'vector' (extract text, may miss image content)"
        ),
    )

    # ── File discovery ──
    supported_extensions: Tuple[str, ...] = (
        ".pdf",
        ".png",
        ".jpg",
        ".jpeg",
        ".tiff",
        ".tif",
        ".bmp",
    )

    # ── OCR queue output ──
    ocr_queue_dir: Optional[str] = Field(
        None,
        description=(
            "Directory for OCR queue JSON files. If None, items stay only "
            "in the manifest."
        ),
    )

    # ── Text storage ──
    save_extracted_text: bool = Field(
        True,
        description="Save extracted text to per-doc .txt files alongside manifest",
    )


class IngestionManifest(BaseModel):
    """Master manifest with the routing decision for every document.

    Serialised to ``manifest.json``; downstream phases read this to know
    which files need OCR and which have pre-extracted text.
    """

    created_at: str = Field(
        ..., description="ISO-8601 timestamp of manifest creation"
    )
    total_files: int = Field(0, ge=0, description="Total documents processed")
    total_routed: int = Field(0, ge=0, description="Successfully routed documents")

    # ── Route counts ──
    vector_count: int = Field(0, ge=0, description="Documents sent to VectorRoute")
    scanned_count: int = Field(0, ge=0, description="Documents sent to ScannedRoute")
    mixed_count: int = Field(0, ge=0, description="Documents classified as MIXED")
    error_count: int = Field(0, ge=0, description="Documents with routing errors")

    # ── Extraction stats ──
    vector_text_extracted: int = Field(
        0, ge=0, description="Vector docs where text was successfully extracted"
    )
    total_chars_extracted: int = Field(
        0, ge=0, description="Total characters extracted across all vector docs"
    )

    # ── OCR queue stats ──
    ocr_queued: int = Field(0, ge=0, description="Scanned docs queued for OCR")

    # ── Timing ──
    processing_time_s: float = Field(0.0, description="Total wall-clock processing time")

    # ── Individual results ──
    results: List[RouteResult] = Field(
        default_factory=list, description="Per-document routing results"
    )

    # ── Config snapshot ──
    config: Optional[Dict[str, Any]] = Field(
        None, description="Router configuration snapshot (for reproducibility)"
    )


# ────────────────────────────────────────────────────────────────────
#  IngestionRouter — single-document router
# ────────────────────────────────────────────────────────────────────


class IngestionRouter:
    """Classify a single document and route it to the right pipeline.

    Internally owns a :class:`DocumentClassifier` and a registry of
    :class:`RouteStrategy` instances keyed by :class:`DocType`.

    Parameters
    ----------
    config : RouterConfig, optional
        Router-level configuration. If None, sensible defaults are used.
    """

    def __init__(self, config: Optional[RouterConfig] = None) -> None:
        self.config = config or RouterConfig()
        self.classifier = DocumentClassifier(self.config.classifier)

        # ── Strategy registry ──
        self._strategies: Dict[str, RouteStrategy] = {
            DocType.VECTOR.value: VectorRoute(),
            DocType.SCANNED.value: ScannedRoute(),
            # MIXED falls back to scanned or vector per config
        }
        self._vector_strategy = VectorRoute()
        self._scanned_strategy = ScannedRoute()

    def route(self, path: str | Path) -> RouteResult:
        """Classify and route a single file.

        Never raises — errors are captured in ``result.error`` /
        ``result.status == 'error'``.
        """
        p = Path(path)

        # ── 1. Classify ──
        classification = self.classifier.classify(p)

        if classification.error:
            return RouteResult(
                file_path=str(p.resolve()),
                file_name=p.name,
                route="error",
                status="error",
                doc_type=classification.doc_type.value,
                confidence=0.0,
                error=f"Classification failed: {classification.error}",
            )

        # ── 2. Select strategy ──
        doc_type = classification.doc_type

        if doc_type == DocType.VECTOR:
            return self._vector_strategy.route(classification)

        elif doc_type == DocType.SCANNED:
            return self._scanned_strategy.route(classification)

        elif doc_type == DocType.MIXED:
            # Route mixed documents per configured policy
            if self.config.mixed_route_strategy == "vector":
                return self._vector_strategy.route(classification)
            else:
                # Default: route to scanned (OCR) for maximum coverage
                return self._scanned_strategy.route(classification)

        else:
            return RouteResult(
                file_path=str(p.resolve()),
                file_name=p.name,
                route="error",
                status="error",
                doc_type=doc_type.value,
                confidence=0.0,
                error=f"Unknown doc_type: {doc_type}",
            )

    def route_batch(
        self, paths: Sequence[str | Path]
    ) -> List[RouteResult]:
        """Route a list of files sequentially."""
        return [self.route(p) for p in paths]


# ────────────────────────────────────────────────────────────────────
#  RouterOrchestrator — batch processing + manifest generation
# ────────────────────────────────────────────────────────────────────


class RouterOrchestrator:
    """Batch-process an entire dataset and produce an IngestionManifest.

    Scans one or more directories for supported files, routes each through
    an :class:`IngestionRouter`, and aggregates the results.

    Parameters
    ----------
    config : RouterConfig, optional
        Router configuration.
    workers : int
        Number of parallel workers (multiprocessing). Set to 1 for
        sequential processing.
    """

    def __init__(
        self,
        config: Optional[RouterConfig] = None,
        workers: int = 1,
    ) -> None:
        self.config = config or RouterConfig()
        self.workers = max(1, workers)

    # ── Public API ──

    def process(
        self,
        directories: Sequence[str | Path],
        output_path: Optional[str | Path] = None,
    ) -> IngestionManifest:
        """Process all supported files in *directories* and write manifest.

        Parameters
        ----------
        directories : list of paths
            Directories to scan recursively for documents.
        output_path : path, optional
            Where to write the manifest JSON. If None, manifest is
            returned but not saved.

        Returns
        -------
        IngestionManifest
        """
        # ── 1. Discover files ──
        all_files = self._discover_files(directories)
        logger.info("Discovered %d files across %d directories", len(all_files), len(directories))

        if not all_files:
            logger.warning("No supported files found in %s", directories)

        # ── 2. Route ──
        t0 = time.perf_counter()

        if self.workers > 1 and len(all_files) > 1:
            results = self._route_parallel(all_files)
        else:
            results = self._route_sequential(all_files)

        elapsed = time.perf_counter() - t0

        # ── 3. Build manifest ──
        manifest = self._build_manifest(results, elapsed)

        # ── 4. Save ──
        if output_path:
            self._save_manifest(manifest, Path(output_path))

        return manifest

    # ── File discovery ──

    def _discover_files(self, directories: Sequence[str | Path]) -> List[str]:
        """Recursively find all supported files in the given directories."""
        exts = set(e.lower() for e in self.config.supported_extensions)
        found: List[str] = []

        for d in directories:
            dp = Path(d)
            if not dp.exists():
                logger.warning("Directory does not exist: %s", dp)
                continue

            if dp.is_file() and dp.suffix.lower() in exts:
                found.append(str(dp.resolve()))
                continue

            for root, _dirs, files in os.walk(dp):
                for fname in sorted(files):
                    if Path(fname).suffix.lower() in exts:
                        found.append(str(Path(root, fname).resolve()))

        # De-duplicate and sort
        found = sorted(set(found))
        return found

    # ── Routing backends ──

    def _route_sequential(self, files: List[str]) -> List[RouteResult]:
        """Sequential single-process routing."""
        router = IngestionRouter(self.config)
        results = []
        for i, f in enumerate(files, 1):
            result = router.route(f)
            results.append(result)
            if i % 200 == 0:
                logger.info("Routed %d/%d files", i, len(files))
        return results

    def _route_parallel(self, files: List[str]) -> List[RouteResult]:
        """Multiprocessing routing across CPU cores."""
        from multiprocessing import Pool

        # Sort files for deterministic ordering after Pool reassembly
        indexed = list(enumerate(files))

        with Pool(processes=self.workers) as pool:
            raw = pool.map(_route_worker, [(idx, f, self.config.model_dump()) for idx, f in indexed])

        # Sort by original index, strip index
        raw.sort(key=lambda x: x[0])
        return [r for _, r in raw]

    # ── Manifest assembly ──

    def _build_manifest(
        self, results: List[RouteResult], elapsed: float
    ) -> IngestionManifest:
        """Aggregate RouteResults into an IngestionManifest."""
        vector_count = 0
        scanned_count = 0
        mixed_count = 0
        error_count = 0
        vector_text_extracted = 0
        total_chars = 0
        ocr_queued = 0

        for r in results:
            if r.route == "vector":
                vector_count += 1
                if r.status == "extracted" and r.extracted_text:
                    vector_text_extracted += 1
                    total_chars += r.extracted_text.char_count
            elif r.route == "scanned":
                scanned_count += 1
                if r.status == "queued_for_ocr":
                    ocr_queued += 1

            if r.doc_type == "mixed":
                mixed_count += 1

            if r.status == "error":
                error_count += 1

        total_routed = sum(
            1 for r in results if r.status in ("extracted", "queued_for_ocr")
        )

        return IngestionManifest(
            created_at=datetime.now(timezone.utc).isoformat(),
            total_files=len(results),
            total_routed=total_routed,
            vector_count=vector_count,
            scanned_count=scanned_count,
            mixed_count=mixed_count,
            error_count=error_count,
            vector_text_extracted=vector_text_extracted,
            total_chars_extracted=total_chars,
            ocr_queued=ocr_queued,
            processing_time_s=round(elapsed, 2),
            results=results,
            config={
                "mixed_route_strategy": self.config.mixed_route_strategy,
                "workers": self.workers,
                "supported_extensions": list(self.config.supported_extensions),
            },
        )

    # ── Persistence ──

    def _save_manifest(self, manifest: IngestionManifest, path: Path) -> None:
        """Write manifest JSON to *path*."""
        path.parent.mkdir(parents=True, exist_ok=True)
        data = manifest.model_dump(mode="json")
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        logger.info("Manifest written to %s (%d results)", path, manifest.total_files)

    # ── Summary report ──

    @staticmethod
    def generate_summary_report(manifest: IngestionManifest) -> str:
        """Human-readable markdown summary of the manifest."""
        lines = [
            "# Ingestion Routing Report",
            "",
            f"**Created:** {manifest.created_at}",
            f"**Processing time:** {manifest.processing_time_s:.1f}s",
            "",
            "## Summary",
            "",
            f"| Metric | Value |",
            f"|--------|-------|",
            f"| Total files | {manifest.total_files:,} |",
            f"| Successfully routed | {manifest.total_routed:,} |",
            f"| Errors | {manifest.error_count:,} |",
            "",
            "## Route Distribution",
            "",
            f"| Route | Count |",
            f"|-------|-------|",
            f"| Vector (text extracted) | {manifest.vector_count:,} |",
            f"| Scanned (queued for OCR) | {manifest.scanned_count:,} |",
            f"| Mixed | {manifest.mixed_count:,} |",
            "",
            "## Extraction Stats",
            "",
            f"- Vector docs with text extracted: {manifest.vector_text_extracted:,}/{manifest.vector_count:,}",
            f"- Total characters extracted: {manifest.total_chars_extracted:,}",
            f"- OCR queue size: {manifest.ocr_queued:,}",
            "",
        ]

        if manifest.error_count > 0:
            errors = [r for r in manifest.results if r.status == "error"]
            lines.append("## Errors")
            lines.append("")
            for e in errors[:20]:
                lines.append(f"- `{e.file_name}`: {e.error}")
            if len(errors) > 20:
                lines.append(f"- ... and {len(errors) - 20} more")
            lines.append("")

        return "\n".join(lines)


# ────────────────────────────────────────────────────────────────────
#  Multiprocessing worker (module-level for picklability)
# ────────────────────────────────────────────────────────────────────


def _route_worker(args: Tuple[int, str, Dict[str, Any]]) -> Tuple[int, RouteResult]:
    """Picklable worker function for parallel routing.

    Reconstructs the router config from a dict to avoid pickling the
    classifier's open file handles.
    """
    idx, file_path, config_dict = args
    config = RouterConfig.model_validate(config_dict)
    router = IngestionRouter(config)
    result = router.route(file_path)
    return idx, result
