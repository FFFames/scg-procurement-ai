"""
Font registry for Thai-aware PDF rendering.

Bundled fonts live under ``assets/fonts/`` next to this module.
The manager auto-discovers any TTF it finds and registers a font family
so that fpdf2 can use bold / italic variants transparently.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, Optional

from fpdf import FPDF


_ASSETS = Path(__file__).resolve().parent / "assets" / "fonts"


class FontManager:
    """Discover, register, and select Thai-capable TTF fonts for fpdf2."""

    def __init__(self, font_dir: Optional[Path] = None):
        self.font_dir = Path(font_dir) if font_dir else _ASSETS
        self._families: Dict[str, Dict[str, Path]] = {}

    # -- discovery -------------------------------------------------

    def discover(self) -> None:
        """Scan *font_dir* and group files into font families.

        A "family" is derived from the file stem with the weight / style
        suffix stripped (e.g. ``Sarabun-Bold.ttf`` -> family ``Sarabun``).
        """
        self._families.clear()
        if not self.font_dir.exists():
            return

        suffix_map = {
            "-BoldItalic": "BI",
            "-Bold": "B",
            "-Italic": "I",
            "-Regular": "",
        }

        for fp in sorted(self.font_dir.glob("*.ttf")):
            stem = fp.stem
            style = ""
            family = stem
            for suffix, s_key in suffix_map.items():
                if stem.endswith(suffix):
                    family = stem[: -len(suffix)]
                    style = s_key
                    break

            fam = self._families.setdefault(
                family,
                {"": None, "B": None, "I": None, "BI": None},
            )
            if fam.get(style) is None:
                fam[style] = fp

        # Ensure every family has at least a Regular fallback
        for fam in self._families.values():
            if fam[""] is None:
                # Use the first available file as regular
                for v in fam.values():
                    if v is not None:
                        fam[""] = v
                        break

    @property
    def families(self) -> list[str]:
        return list(self._families.keys())

    def get_family(self, name: Optional[str] = None) -> str:
        """Return a registered family name.

        If *name* is None or not found, fall back to the first available.
        """
        if name and name in self._families:
            return name
        if self._families:
            return next(iter(self._families))
        raise FileNotFoundError(f"No TTF fonts found in {self.font_dir}")

    # -- registration ----------------------------------------------

    def register(self, pdf: FPDF, family_name: Optional[str] = None) -> str:
        """Register a font family on an FPDF instance.

        Parameters
        ----------
        pdf : FPDF
            The PDF object to add fonts to.
        family_name : str, optional
            Which family to register. Defaults to the first discovered.

        Returns
        -------
        str
            The family name that was registered (safe to pass to
            ``pdf.set_font``).
        """
        if not self._families:
            self.discover()
        if not self._families:
            raise FileNotFoundError(f"No TTF fonts found in {self.font_dir}")

        family = family_name or self.get_family()
        paths = self._families[family]

        for style, fp in paths.items():
            if fp is not None:
                # fpdf2 expects a string style ("" for regular, "B", "I", "BI")
                pdf.add_font(family, style=style, fname=str(fp))

        # For styles we couldn't map to a dedicated file, alias to regular
        for style in ("B", "I", "BI"):
            if paths.get(style) is None:
                try:
                    pdf.add_font(family, style=style, fname=str(paths[""]))
                except Exception:
                    pass  # fpdf2 may raise if already added

        return family
