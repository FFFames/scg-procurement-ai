"""
OCR Processor — PaddleOCR Integration
=====================================
Wraps PaddleOCR 3.x for Thai-text recognition on degraded procurement
document images.

Architecture
------------
::+

    Image ──▶ OCRProcessor.process(image_path)
                    │
                    ├── PaddleOCR(lang=th, mobile det + rec)
                    │
                    └── OCRResult  (Pydantic-validated)
                          ├── pages[0].blocks[]   (TextBlock: text + bbox + conf)
                          ├── full_text
                          ├── mean_confidence
                          └── processing_time_ms

Design notes
------------
- **Mobile models** — ``PP-OCRv5_mobile_det`` + ``th_PP-OCRv5_mobile_rec``.
  The server detection model causes OOM on 16 GB macOS; the mobile model
  runs in ~2.8 GB peak.
- **Doc preprocessor disabled** — orientation classify and unwarping are
  memory-heavy and unnecessary for synthetic procurement layouts.
- **Result format** — PaddleOCR 3.x returns ``OCRResult`` objects with
  dict-like access (``rec_texts``, ``rec_scores``, ``rec_polys``).

Usage
-----
>>> from ml_tools.ocr import OCRProcessor
>>> proc = OCRProcessor()
>>> result = proc.process("data/synthetic/degraded/images/DOC-00001_clean.png")
>>> result.full_text[:40]
>>> result.mean_confidence
"""
from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .models import (
    BBox,
    OCRPageResult,
    OCRProcessorConfig,
    OCRResult,
    TextBlock,
)

logger = logging.getLogger(__name__)


class OCRProcessor:
    """Thread-safe OCR processor backed by PaddleOCR 3.x.

    The PaddleOCR engine is initialised lazily on first ``process()`` call
    so the object can be pickled for multiprocessing workers.
    """

    def __init__(self, config: Optional[OCRProcessorConfig] = None) -> None:
        self.config = config or OCRProcessorConfig()
        self._engine: Any = None

    # ── public API ──────────────────────────────────────────────────

    @property
    def engine(self) -> Any:
        """Lazily-initialised PaddleOCR engine (singleton per instance)."""
        if self._engine is None:
            self._init_engine()
        return self._engine

    def process(
        self,
        image_path: str | Path,
        degradation_variant: Optional[str] = None,
    ) -> OCRResult:
        """Run OCR on a single image and return a validated :class:`OCRResult`.

        Parameters
        ----------
        image_path
            Path to the PNG/JPG image to OCR.
        degradation_variant
            Optional metadata from the OCR queue (``clean``/``medium``/``severe``).

        Returns
        -------
        OCRResult
            Structured output with text blocks, confidence, and timing.
            On error, ``result.error`` is set and blocks are empty.
        """
        image_path = str(image_path)
        if not Path(image_path).exists():
            return OCRResult(
                source_path=image_path,
                source_name=os.path.basename(image_path),
                error=f"File not found: {image_path}",
                degradation_variant=degradation_variant,
            )

        source_name = os.path.basename(image_path)
        t0 = time.time()
        try:
            raw = self.engine.ocr(image_path)
        except Exception as exc:
            logger.exception("OCR failed on %s", image_path)
            return OCRResult(
                source_path=image_path,
                source_name=source_name,
                degradation_variant=degradation_variant,
                error=f"OCR error: {exc}",
                processing_time_ms=round((time.time() - t0) * 1000, 1),
            )

        elapsed_ms = round((time.time() - t0) * 1000, 1)
        pages = self._parse_pages(raw)
        result = OCRResult(
            source_path=image_path,
            source_name=source_name,
            pages=pages,
            degradation_variant=degradation_variant,
            processing_time_ms=elapsed_ms,
        )
        result.recompute()
        return result

    def process_batch(
        self,
        image_paths: Sequence[str | Path],
        output_dir: Optional[str | Path] = None,
        degradation_variants: Optional[Dict[str, str]] = None,
    ) -> List[OCRResult]:
        """Process multiple images sequentially.

        Parameters
        ----------
        image_paths
            Sequence of image file paths.
        output_dir
            If provided, each result is written as ``<name>.json``.
        degradation_variants
            Optional mapping of ``image_name → variant`` for metadata.

        Returns
        -------
        List[OCRResult]
        """
        results: List[OCRResult] = []
        total = len(image_paths)
        for i, path in enumerate(image_paths):
            variant = None
            if degradation_variants:
                variant = degradation_variants.get(Path(str(path)).stem)
            result = self.process(path, degradation_variant=variant)
            results.append(result)

            if output_dir:
                self.save_result(result, output_dir)

            if (i + 1) % 10 == 0 or (i + 1) == total:
                ok = sum(1 for r in results if r.error is None)
                logger.info(
                    "Batch progress: %d/%d (ok=%d, err=%d)",
                    i + 1, total, ok, len(results) - ok,
                )
        return results

    @staticmethod
    def save_result(
        result: OCRResult,
        output_dir: str | Path,
    ) -> Path:
        """Write an :class:`OCRResult` as JSON to ``output_dir``.

        Returns the path to the written file.
        """
        out_dir = Path(output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        name = Path(result.source_path).stem
        out_path = out_dir / f"{name}.json"
        out_path.write_text(
            result.model_dump_json(indent=2, exclude_none=True),
            encoding="utf-8",
        )
        return out_path

    # ── internal helpers ────────────────────────────────────────────

    def _init_engine(self) -> None:
        """Instantiate the PaddleOCR engine from config."""
        os.environ.setdefault(
            "PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True"
        )
        os.environ.setdefault("CUDA_VISIBLE_DEVICES", "")

        from paddleocr import PaddleOCR as _PaddleOCR  # type: ignore
        import warnings

        cfg = self.config
        logger.info(
            "Initialising PaddleOCR (det=%s, rec=%s, lang=%s)",
            cfg.text_detection_model, cfg.text_recognition_model, cfg.lang,
        )
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            self._engine = _PaddleOCR(
            lang=cfg.lang,
            text_detection_model_name=cfg.text_detection_model,
            text_recognition_model_name=cfg.text_recognition_model,
            use_doc_orientation_classify=cfg.use_doc_orientation_classify,
            use_doc_unwarping=cfg.use_doc_unwarping,
            use_textline_orientation=cfg.use_textline_orientation,
            text_det_limit_side_len=cfg.text_det_limit_side_len,
            text_det_thresh=cfg.text_det_thresh,
            text_det_box_thresh=cfg.text_det_box_thresh,
            text_det_unclip_ratio=cfg.text_det_unclip_ratio,
            text_rec_score_thresh=cfg.text_rec_score_thresh,
        )
        logger.info("PaddleOCR engine ready.")

    def _parse_pages(self, raw: Any) -> List[OCRPageResult]:
        """Convert raw PaddleOCR 3.x output to :class:`OCRPageResult` list.

        PaddleOCR 3.x returns a list of ``OCRResult`` objects (one per page).
        Each has dict keys: ``rec_texts``, ``rec_scores``, ``rec_polys``.
        """
        pages: List[OCRPageResult] = []
        if not raw:
            return pages

        for page_idx, page in enumerate(raw):
            blocks = self._parse_page_blocks(page, page_idx)
            page_result = OCRPageResult(page_index=page_idx, blocks=blocks)
            page_result.recompute()
            pages.append(page_result)

        return pages

    def _parse_page_blocks(
        self, page: Any, page_idx: int
    ) -> List[TextBlock]:
        """Extract TextBlock list from a single OCRResult page object."""
        # PaddleOCR 3.x OCRResult — dict-like access
        texts: List[str] = []
        scores: List[float] = []
        polys: List[Any] = []

        if hasattr(page, "__getitem__") and not isinstance(page, (str, bytes)):
            # dict-like OCRResult
            texts = list(page.get("rec_texts", []) or [])
            scores = list(page.get("rec_scores", []) or [])
            polys = list(page.get("rec_polys", []) or [])
        elif isinstance(page, (list, tuple)):
            # Legacy format: [[bbox, (text, conf)], ...]
            for item in page:
                if len(item) >= 2:
                    polys.append(item[0])
                    rec = item[1]
                    if isinstance(rec, (list, tuple)) and len(rec) == 2:
                        texts.append(str(rec[0]))
                        scores.append(float(rec[1]))
                    else:
                        texts.append(str(rec))
                        scores.append(1.0)

        blocks: List[TextBlock] = []
        for i, (text, score) in enumerate(zip(texts, scores)):
            poly = polys[i] if i < len(polys) else [0, 0, 0, 0, 0, 0, 0, 0]
            try:
                bbox = BBox.from_poly(poly)
            except Exception:
                logger.warning("Bad bbox on page %d block %d: %s", page_idx, i, poly)
                continue

            blocks.append(
                TextBlock(
                    text=text,
                    confidence=round(float(score), 4),
                    bbox=bbox,
                    block_index=i,
                )
            )
        return blocks


# ────────────────────────────────────────────────────────────────────
#  Multiprocessing worker
# ────────────────────────────────────────────────────────────────────

class _OCRWorker:
    """Module-level worker for multiprocessing.Pool.

    PaddleOCR engines cannot be pickled across processes, so we use
    a module-level singleton initialised once per worker process via
    the ``initializer`` hook.
    """

    _processor: Optional[OCRProcessor] = None

    @classmethod
    def init(cls, config: OCRProcessorConfig, output_dir: Optional[str]) -> None:
        cls._processor = OCRProcessor(config=config)
        cls._output_dir = output_dir
        # Force engine init in worker so model loads before pool.map starts
        _ = cls._processor.engine

    @classmethod
    def process_one(cls, item: Tuple[str, Optional[str]]) -> Dict[str, Any]:
        """Process one image; return a summary dict (not full result).

        Full JSON is written to ``output_dir`` inside the worker.
        """
        path, variant = item
        assert cls._processor is not None
        result = cls._processor.process(path, degradation_variant=variant)
        if cls._output_dir:
            OCRProcessor.save_result(result, cls._output_dir)
        return {
            "source_name": result.source_name,
            "total_blocks": result.total_blocks,
            "mean_confidence": result.mean_confidence,
            "processing_time_ms": result.processing_time_ms,
            "error": result.error,
        }


def _pool_init(config: OCRProcessorConfig, output_dir: Optional[str]) -> None:
    """Pool initializer — sets up per-worker OCRProcessor singleton."""
    _OCRWorker.init(config, output_dir)


def _pool_process(item: Tuple[str, Optional[str]]) -> Dict[str, Any]:
    """Pool worker function — delegates to the singleton."""
    return _OCRWorker.process_one(item)
