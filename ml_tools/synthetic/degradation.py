"""
Image Degradation Pipeline
==========================
Convert synthetic PDF documents into physically-degraded images that
look like real-world scanned / photographed documents.

Design (composable OOP):
  - Each degradation type is a standalone class inheriting BaseDegradation.
  - A DegradationPipeline chains any number of degradation instances.
  - Pydantic config models validate every parameter.
  - VariantProfile presets define severity tiers (clean / medium / severe).
  - DegradationOrchestrator drives the batch: PDF -> rasterize -> pipeline -> save.

Degradation types implemented:
  Gaussian noise, Motion blur, Perspective warp, Ink bleed,
  Paper texture, Fold lines.

Dependencies: OpenCV, NumPy, PyMuPDF, Augraphy, Pydantic, Pillow.
"""
from __future__ import annotations

import json
import logging
import os
import time
from abc import ABC, abstractmethod
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import cv2
import fitz  # PyMuPDF
import numpy as np
from augraphy import (
    BleedThrough,
    Folding,
    InkBleed,
    NoiseTexturize,
    SubtleNoise,
)
from PIL import Image
from pydantic import BaseModel, Field, field_validator

logger = logging.getLogger(__name__)

# --------------------------------------------------------------------------- #
#  Pydantic config models
# --------------------------------------------------------------------------- #


class DegradationConfig(BaseModel):
    """Base config for every degradation operation."""

    enabled: bool = Field(True, description="Whether this degradation is active")
    p: float = Field(1.0, ge=0.0, le=1.0, description="Probability of applying (per image)")


class GaussianNoiseConfig(DegradationConfig):
    mean: float = Field(0.0, description="Mean of Gaussian distribution")
    sigma_range: tuple[float, float] = Field(
        (5.0, 15.0), description="Range to sample sigma from (std-dev of noise)"
    )


class MotionBlurConfig(DegradationConfig):
    kernel_size_range: tuple[int, int] = Field(
        (5, 15), description="Range for the blur kernel size (odd values)"
    )
    angle_range: tuple[float, float] = Field(
        (0.0, 180.0), description="Range for the blur direction angle in degrees"
    )


class PerspectiveWarpConfig(DegradationConfig):
    max_offset_ratio: float = Field(
        0.04, ge=0.0, le=0.3, description="Max corner displacement as fraction of width/height"
    )


class InkBleedConfig(DegradationConfig):
    intensity_range: tuple[float, float] = Field((0.3, 0.6))
    kernel_size: tuple[int, int] = Field((3, 5))
    severity_range: tuple[float, float] = Field((0.2, 0.4))


class PaperTextureConfig(DegradationConfig):
    sigma_range: tuple[float, float] = Field(
        (3.0, 8.0), description="NoiseTexturize sigma range (higher = more texture)"
    )
    subtle_range: int = Field(
        10, ge=1, le=50, description="SubtleNoise range (higher = more visible grain)"
    )


class FoldLinesConfig(DegradationConfig):
    fold_count_range: tuple[int, int] = Field((1, 2))
    fold_angle_range: tuple[float, float] = Field((-15.0, 15.0))
    gradient_width_range: tuple[float, float] = Field((0.1, 0.2))


class VariantType(str, Enum):
    CLEAN = "clean"
    MEDIUM = "medium"
    SEVERE = "severe"


class VariantConfig(BaseModel):
    """Full configuration for one degradation-variant preset."""

    variant: VariantType
    gaussian_noise: GaussianNoiseConfig = Field(default_factory=GaussianNoiseConfig)
    motion_blur: MotionBlurConfig = Field(default_factory=MotionBlurConfig)
    perspective_warp: PerspectiveWarpConfig = Field(default_factory=PerspectiveWarpConfig)
    ink_bleed: InkBleedConfig = Field(default_factory=InkBleedConfig)
    paper_texture: PaperTextureConfig = Field(default_factory=PaperTextureConfig)
    fold_lines: FoldLinesConfig = Field(default_factory=FoldLinesConfig)

    def to_flat_metadata(self) -> Dict[str, Any]:
        """Flatten config tree into a single dict suitable for JSON metadata."""
        out: Dict[str, Any] = {}
        for fname, fval in self.model_dump().items():
            if isinstance(fval, dict):
                for k, v in fval.items():
                    out[f"{fname}.{k}"] = v
            else:
                out[fname] = fval
        return out


# --------------------------------------------------------------------------- #
#  Degradation base + concrete classes
# --------------------------------------------------------------------------- #


class BaseDegradation(ABC):
    """
    Abstract base for a single degradation operation.

    Subclasses implement :meth:`apply`.  Calling the instance applies the
    degradation if ``config.enabled`` is True and the random gate (``p``)
    passes.
    """

    name: str = "base"

    def __init__(self, config: DegradationConfig):
        self.config = config

    @abstractmethod
    def apply(self, image: np.ndarray, rng: np.random.RandomState) -> np.ndarray:
        """Apply the degradation to *image* and return the result."""
        ...

    def __call__(self, image: np.ndarray, rng: np.random.RandomState) -> np.ndarray:
        if not self.config.enabled:
            return image
        if rng.random() > self.config.p:
            return image
        return self.apply(image, rng)

    def to_metadata(self) -> Dict[str, Any]:
        return {self.name: self.config.model_dump()}


class GaussianNoiseDegradation(BaseDegradation):
    """Additive Gaussian (sensor-like) noise via OpenCV."""

    name = "gaussian_noise"

    def __init__(self, config: GaussianNoiseConfig):
        super().__init__(config)

    def apply(self, image: np.ndarray, rng: np.random.RandomState) -> np.ndarray:
        cfg: GaussianNoiseConfig = self.config  # type: ignore[assignment]
        sigma = rng.uniform(*cfg.sigma_range)
        noise = rng.normal(cfg.mean, sigma, image.shape).astype(np.float32)
        out = np.clip(image.astype(np.float32) + noise, 0, 255).astype(np.uint8)
        return out


class MotionBlurDegradation(BaseDegradation):
    """Directional (motion) blur via a rotated linear kernel."""

    name = "motion_blur"

    def __init__(self, config: MotionBlurConfig):
        super().__init__(config)

    def _build_kernel(self, size: int, angle: float) -> np.ndarray:
        kernel = np.zeros((size, size), dtype=np.float32)
        kernel[size // 2, :] = 1.0
        center = (size / 2.0, size / 2.0)
        rot = cv2.getRotationMatrix2D(center, angle, 1.0)
        kernel = cv2.warpAffine(kernel, rot, (size, size), flags=cv2.INTER_LINEAR)
        s = kernel.sum()
        if s > 0:
            kernel /= s
        return kernel

    def apply(self, image: np.ndarray, rng: np.random.RandomState) -> np.ndarray:
        cfg: MotionBlurConfig = self.config  # type: ignore[assignment]
        ksize = rng.randint(cfg.kernel_size_range[0], cfg.kernel_size_range[1] + 1)
        if ksize % 2 == 0:
            ksize += 1  # ensure odd
        angle = rng.uniform(*cfg.angle_range)
        kernel = self._build_kernel(ksize, angle)
        return cv2.filter2D(image, -1, kernel)


class PerspectiveWarpDegradation(BaseDegradation):
    """Simulate a slight perspective / skew as if photographed at an angle."""

    name = "perspective_warp"

    def __init__(self, config: PerspectiveWarpConfig):
        super().__init__(config)

    def apply(self, image: np.ndarray, rng: np.random.RandomState) -> np.ndarray:
        cfg: PerspectiveWarpConfig = self.config  # type: ignore[assignment]
        h, w = image.shape[:2]
        max_dx = int(w * cfg.max_offset_ratio)
        max_dy = int(h * cfg.max_offset_ratio)

        src = np.array(
            [[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]], dtype=np.float32
        )
        dst = src + np.array(
            [
                [rng.randint(-max_dx, max_dx + 1), rng.randint(-max_dy, max_dy + 1)],
                [rng.randint(-max_dx, max_dx + 1), rng.randint(-max_dy, max_dy + 1)],
                [rng.randint(-max_dx, max_dx + 1), rng.randint(-max_dy, max_dy + 1)],
                [rng.randint(-max_dx, max_dx + 1), rng.randint(-max_dy, max_dy + 1)],
            ],
            dtype=np.float32,
        )
        matrix = cv2.getPerspectiveTransform(src, dst)
        return cv2.warpPerspective(
            image, matrix, (w, h), borderMode=cv2.BORDER_REPLICATE
        )


class InkBleedDegradation(BaseDegradation):
    """Simulate ink bleeding through paper fibres (Augraphy)."""

    name = "ink_bleed"

    def __init__(self, config: InkBleedConfig):
        super().__init__(config)

    def apply(self, image: np.ndarray, rng: np.random.RandomState) -> np.ndarray:
        cfg: InkBleedConfig = self.config  # type: ignore[assignment]
        intensity = rng.uniform(*cfg.intensity_range)
        severity = rng.uniform(*cfg.severity_range)
        aug = InkBleed(
            intensity_range=(intensity, intensity),
            kernel_size=cfg.kernel_size,
            severity=(severity, severity),
            p=1.0,
        )
        result = aug(image)
        return result.result if hasattr(result, "result") else result


class PaperTextureDegradation(BaseDegradation):
    """Overlay subtle paper-grain texture and uneven lighting (Augraphy)."""

    name = "paper_texture"

    def __init__(self, config: PaperTextureConfig):
        super().__init__(config)

    def apply(self, image: np.ndarray, rng: np.random.RandomState) -> np.ndarray:
        cfg: PaperTextureConfig = self.config  # type: ignore[assignment]
        sigma = int(rng.uniform(*cfg.sigma_range))
        aug = NoiseTexturize(
            sigma_range=(sigma, sigma),
            turbulence_range=(2, 4),
            p=1.0,
        )
        out = aug(image)
        out = out.result if hasattr(out, "result") else out

        subtle = SubtleNoise(subtle_range=cfg.subtle_range, p=1.0)
        res2 = subtle(out)
        out = res2.result if hasattr(res2, "result") else res2
        return out


class FoldLinesDegradation(BaseDegradation):
    """Add visible fold / crease lines as from a folded document (Augraphy)."""

    name = "fold_lines"

    def __init__(self, config: FoldLinesConfig):
        super().__init__(config)

    def apply(self, image: np.ndarray, rng: np.random.RandomState) -> np.ndarray:
        cfg: FoldLinesConfig = self.config  # type: ignore[assignment]
        fold_count = int(rng.randint(cfg.fold_count_range[0], cfg.fold_count_range[1] + 1))
        angle = int(rng.uniform(*cfg.fold_angle_range))
        gw = rng.uniform(*cfg.gradient_width_range)
        aug = Folding(
            fold_count=fold_count,
            fold_angle_range=(angle, angle),
            gradient_width=(gw, gw),
            p=1.0,
        )
        result = aug(image)
        return result.result if hasattr(result, "result") else result


# --------------------------------------------------------------------------- #
#  Pipeline
# --------------------------------------------------------------------------- #


class DegradationPipeline:
    """
    Composable pipeline that applies a sequence of degradation operations.

    Usage::

        pipe = DegradationPipeline([noise, blur, ink_bleed])
        degraded = pipe(image, seed=42)
    """

    def __init__(self, degradations: Sequence[BaseDegradation], name: str = ""):
        self.degradations: List[BaseDegradation] = list(degradations)
        self.name = name

    def __call__(self, image: np.ndarray, seed: Optional[int] = None) -> np.ndarray:
        rng = np.random.RandomState(seed)
        out = image
        for d in self.degradations:
            try:
                out = d(out, rng)
            except Exception:
                logger.warning("Degradation '%s' failed — skipping", d.name, exc_info=True)
        return out

    def to_metadata(self) -> Dict[str, Any]:
        meta: Dict[str, Any] = {}
        for d in self.degradations:
            meta.update(d.to_metadata())
        return meta

    def __add__(self, other: "DegradationPipeline") -> "DegradationPipeline":
        """Compose two pipelines into one."""
        return DegradationPipeline(
            self.degradations + other.degradations,
            name=f"{self.name}+{other.name}",
        )


# --------------------------------------------------------------------------- #
#  Variant presets
# --------------------------------------------------------------------------- #


class VariantFactory:
    """Build a DegradationPipeline + config for each severity tier."""

    PRESETS: Dict[VariantType, VariantConfig] = {}

    @classmethod
    def _build_presets(cls) -> None:
        # --- clean: barely degraded, as if from a high-quality scanner ---
        cls.PRESETS[VariantType.CLEAN] = VariantConfig(
            variant=VariantType.CLEAN,
            gaussian_noise=GaussianNoiseConfig(enabled=True, p=1.0, sigma_range=(1.0, 3.0)),
            motion_blur=MotionBlurConfig(enabled=False),
            perspective_warp=PerspectiveWarpConfig(enabled=False),
            ink_bleed=InkBleedConfig(enabled=False),
            paper_texture=PaperTextureConfig(enabled=True, p=0.5, sigma_range=(2.0, 4.0), subtle_range=5),
            fold_lines=FoldLinesConfig(enabled=False),
        )

        # --- medium: moderately degraded ---
        cls.PRESETS[VariantType.MEDIUM] = VariantConfig(
            variant=VariantType.MEDIUM,
            gaussian_noise=GaussianNoiseConfig(enabled=True, p=1.0, sigma_range=(8.0, 18.0)),
            motion_blur=MotionBlurConfig(enabled=True, p=0.7, kernel_size_range=(5, 11), angle_range=(0.0, 180.0)),
            perspective_warp=PerspectiveWarpConfig(enabled=True, p=0.5, max_offset_ratio=0.02),
            ink_bleed=InkBleedConfig(enabled=True, p=0.8, intensity_range=(0.3, 0.5), severity_range=(0.2, 0.35)),
            paper_texture=PaperTextureConfig(enabled=True, p=1.0, sigma_range=(5.0, 10.0), subtle_range=10),
            fold_lines=FoldLinesConfig(enabled=False),
        )

        # --- severe: heavily degraded, as from a bad photocopy or phone photo ---
        cls.PRESETS[VariantType.SEVERE] = VariantConfig(
            variant=VariantType.SEVERE,
            gaussian_noise=GaussianNoiseConfig(enabled=True, p=1.0, sigma_range=(15.0, 35.0)),
            motion_blur=MotionBlurConfig(enabled=True, p=1.0, kernel_size_range=(9, 21), angle_range=(0.0, 360.0)),
            perspective_warp=PerspectiveWarpConfig(enabled=True, p=1.0, max_offset_ratio=0.05),
            ink_bleed=InkBleedConfig(enabled=True, p=1.0, intensity_range=(0.5, 0.8), severity_range=(0.35, 0.5)),
            paper_texture=PaperTextureConfig(enabled=True, p=1.0, sigma_range=(8.0, 15.0), subtle_range=20),
            fold_lines=FoldLinesConfig(enabled=True, p=1.0, fold_count_range=(1, 3), fold_angle_range=(-20.0, 20.0)),
        )

    @classmethod
    def get_config(cls, variant: VariantType) -> VariantConfig:
        if not cls.PRESETS:
            cls._build_presets()
        return cls.PRESETS[variant]

    @classmethod
    def build_pipeline(cls, variant: VariantType) -> tuple[DegradationPipeline, VariantConfig]:
        """Build a ready-to-use pipeline for the given variant tier."""
        cfg = cls.get_config(variant)
        degradations: List[BaseDegradation] = [
            GaussianNoiseDegradation(cfg.gaussian_noise),
            MotionBlurDegradation(cfg.motion_blur),
            PerspectiveWarpDegradation(cfg.perspective_warp),
            InkBleedDegradation(cfg.ink_bleed),
            PaperTextureDegradation(cfg.paper_texture),
            FoldLinesDegradation(cfg.fold_lines),
        ]
        return DegradationPipeline(degradations, name=variant.value), cfg


# --------------------------------------------------------------------------- #
#  PDF rasterizer
# --------------------------------------------------------------------------- #


class PDFRasterizer:
    """Convert PDF pages to high-DPI numpy images via PyMuPDF."""

    def __init__(self, dpi: int = 200):
        self.dpi = dpi

    def rasterize(self, pdf_path: str | Path, page_index: int = 0) -> np.ndarray:
        """Return a BGR uint8 numpy array of the given page."""
        doc = fitz.open(str(pdf_path))
        try:
            page = doc[page_index]
            scale = self.dpi / 72.0
            matrix = fitz.Matrix(scale, scale)
            pix = page.get_pixmap(matrix=matrix, alpha=False)
            img = np.frombuffer(pix.samples, dtype=np.uint8)
            img = img.reshape(pix.h, pix.w, pix.n)
            if pix.n == 4:
                img = cv2.cvtColor(img, cv2.COLOR_RGBA2BGR)
            elif pix.n == 3:
                img = cv2.cvtColor(img, cv2.COLOR_RGB2BGR)
            elif pix.n == 1:
                img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
            return img
        finally:
            doc.close()


# --------------------------------------------------------------------------- #
#  Orchestrator
# --------------------------------------------------------------------------- #


# --------------------------------------------------------------------------- #
#  Worker function (module-level for multiprocessing pickling)
# --------------------------------------------------------------------------- #


def _worker_process_pdf(
    pdf_path_str: str,
    images_dir: str,
    metadata_dir: str,
    dpi: int,
    variant_values: List[str],
    image_format: str,
    seeds: Dict[str, int],
) -> List[Dict[str, Any]]:
    """
    Process one PDF through all variants.  Must be module-level so it can be
    pickled for ProcessPoolExecutor.

    Returns a list of record dicts.
    """
    pdf_path = Path(pdf_path_str)
    doc_id = pdf_path.stem

    rasterizer = PDFRasterizer(dpi=dpi)
    try:
        base_image = rasterizer.rasterize(pdf_path)
    except Exception:
        return []

    images_p = Path(images_dir)
    metadata_p = Path(metadata_dir)
    results: List[Dict[str, Any]] = []

    for vval in variant_values:
        variant = VariantType(vval)
        pipeline, vcfg = VariantFactory.build_pipeline(variant)
        seed = seeds[vval]

        degraded = pipeline(base_image, seed=seed)

        applied = [
            d.name
            for d in pipeline.degradations
            if d.config.enabled and d.config.p > 0
        ]

        stem = f"{doc_id}_{vval}"
        img_name = f"{stem}.{image_format}"
        meta_name = f"{stem}.json"
        img_path = images_p / img_name
        meta_path = metadata_p / meta_name

        if image_format == "png":
            cv2.imwrite(str(img_path), degraded, [cv2.IMWRITE_PNG_COMPRESSION, 6])
        elif image_format in ("jpg", "jpeg"):
            cv2.imwrite(str(img_path), degraded, [cv2.IMWRITE_JPEG_QUALITY, 90])
        else:
            cv2.imwrite(str(img_path), degraded)

        h, w = degraded.shape[:2]

        meta = {
            "doc_id": doc_id,
            "source_pdf": pdf_path.name,
            "variant": vval,
            "image_filename": img_name,
            "image_width": w,
            "image_height": h,
            "dpi": dpi,
            "seed": seed,
            "applied_degradations": applied,
            "degradation_config": vcfg.to_flat_metadata(),
            "pipeline_name": pipeline.name,
        }
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=2)

        results.append(
            {
                "doc_id": doc_id,
                "source_pdf": pdf_path.name,
                "variant": vval,
                "image_filename": img_name,
                "metadata_filename": meta_name,
                "dpi": dpi,
                "image_width": w,
                "image_height": h,
                "seed": seed,
                "applied_degradations": applied,
            }
        )

    return results


# --------------------------------------------------------------------------- #
#  Orchestrator
# --------------------------------------------------------------------------- #


class DegradationOrchestrator:
    """
    Batch-process all PDFs in a directory, producing *n_variants* degraded
    images per PDF plus per-image metadata and a master mapping file.

    Supports multiprocessing via ``num_workers`` for large batches.
    """

    def __init__(
        self,
        input_dir: str | Path,
        output_dir: str | Path,
        dpi: int = 200,
        seed: int = 42,
        variants: Optional[Sequence[VariantType]] = None,
        image_format: str = "png",
        num_workers: int = 1,
    ):
        self.input_dir = Path(input_dir)
        self.output_dir = Path(output_dir)
        self.dpi = dpi
        self.master_seed = seed
        self.variants: List[VariantType] = (
            list(variants)
            if variants
            else [VariantType.CLEAN, VariantType.MEDIUM, VariantType.SEVERE]
        )
        self.image_format = image_format
        self.num_workers = max(1, num_workers)

        self.images_dir = self.output_dir / "images"
        self.metadata_dir = self.output_dir / "metadata"

    def setup_directories(self) -> None:
        self.images_dir.mkdir(parents=True, exist_ok=True)
        self.metadata_dir.mkdir(parents=True, exist_ok=True)

    def _discover_pdfs(self) -> List[Path]:
        return sorted(self.input_dir.glob("*.pdf"))

    def process_all(self) -> List[Dict[str, Any]]:
        """Process every PDF, returning the list of output record dicts."""
        self.setup_directories()
        pdfs = self._discover_pdfs()
        if not pdfs:
            raise FileNotFoundError(f"No PDFs found in {self.input_dir}")

        logger.info("Found %d PDFs, using %d workers", len(pdfs), self.num_workers)

        variant_values = [v.value for v in self.variants]
        master_rng = np.random.RandomState(self.master_seed)

        # Pre-generate deterministic seeds for every (pdf, variant) pair
        work_items: List[tuple[str, Dict[str, int]]] = []
        for pdf_path in pdfs:
            seeds = {v: int(master_rng.randint(0, 2**31 - 1)) for v in variant_values}
            work_items.append((str(pdf_path), seeds))

        all_records: List[Dict[str, Any]] = []

        if self.num_workers <= 1:
            # ---- Sequential ----
            for idx, (pdf_str, seeds) in enumerate(work_items, 1):
                recs = _worker_process_pdf(
                    pdf_str,
                    str(self.images_dir),
                    str(self.metadata_dir),
                    self.dpi,
                    variant_values,
                    self.image_format,
                    seeds,
                )
                all_records.extend(recs)
                if idx % 50 == 0:
                    logger.info(
                        "Processed %d/%d PDFs (%d images)", idx, len(pdfs), len(all_records)
                    )
        else:
            # ---- Multiprocessing ----
            with ProcessPoolExecutor(max_workers=self.num_workers) as pool:
                futures = {}
                for pdf_str, seeds in work_items:
                    fut = pool.submit(
                        _worker_process_pdf,
                        pdf_str,
                        str(self.images_dir),
                        str(self.metadata_dir),
                        self.dpi,
                        variant_values,
                        self.image_format,
                        seeds,
                    )
                    futures[fut] = pdf_str

                done = 0
                for fut in as_completed(futures):
                    done += 1
                    try:
                        recs = fut.result()
                        all_records.extend(recs)
                    except Exception:
                        logger.error(
                            "Worker failed for %s", futures[fut], exc_info=True
                        )
                    if done % 50 == 0:
                        logger.info(
                            "Completed %d/%d PDFs (%d images)",
                            done,
                            len(work_items),
                            len(all_records),
                        )

        # Write master mapping
        mapping_path = self.output_dir / "mapping.json"
        with open(mapping_path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "total_pdfs": len(pdfs),
                    "total_images": len(all_records),
                    "variants": variant_values,
                    "dpi": self.dpi,
                    "num_workers": self.num_workers,
                    "records": all_records,
                },
                f,
                ensure_ascii=False,
                indent=2,
            )
        logger.info("Wrote mapping to %s (%d records)", mapping_path, len(all_records))
        return all_records
