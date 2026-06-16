"""
Orchestrator: generate N synthetic procurement documents.

Usage
-----
    gen = SyntheticDocumentGenerator(output_dir="data/synthetic", count=500)
    gen.run()
"""
from __future__ import annotations

import csv
import json
import logging
import random
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Optional

from .data_providers import ThaiDataProvider
from .fonts import FontManager
from .models import (
    DocumentLabel,
    LineItem,
    ProcurementDocument,
)
from .pdf_builder import ProcurementPDFBuilder

logger = logging.getLogger(__name__)


class SyntheticDocumentGenerator:
    """Top-level orchestrator for batch document generation."""

    def __init__(
        self,
        output_dir: str | Path = "data/synthetic",
        count: int = 500,
        seed: int = 42,
        font_family: str = "Sarabun",
    ):
        self.output_dir = Path(output_dir)
        self.count = count
        self.seed = seed
        self.font_family = font_family

        self.pdf_dir = self.output_dir / "raw_pdfs"
        self.label_dir = self.output_dir / "labels"
        self.log_path = self.output_dir / "generation_log.csv"

        self.provider = ThaiDataProvider(seed=seed)
        self.font_manager = FontManager()
        self.font_manager.discover()
        self.builder = ProcurementPDFBuilder(
            font_manager=self.font_manager,
            font_family=font_family,
        )

    # -- public ----------------------------------------------------

    def run(self) -> dict:
        """Generate *count* documents. Returns a summary dict."""
        self._ensure_dirs()
        self._write_log_header()

        success, failed = 0, 0
        rng = random.Random(self.seed)

        for i in range(1, self.count + 1):
            doc_id = f"DOC-{i:05d}"
            try:
                doc = self._generate_document(doc_id, rng)
                pdf_name = f"{doc_id}.pdf"
                pdf_path = self.pdf_dir / pdf_name
                label_path = self.label_dir / f"{doc_id}.json"

                # Render PDF
                self.builder.build(doc, pdf_path)

                # Write JSON label
                label = DocumentLabel(
                    doc_id=doc_id,
                    pdf_filename=pdf_name,
                    document=doc,
                )
                label_path.write_text(
                    label.model_dump_json(indent=2, by_alias=False),
                    encoding="utf-8",
                )

                # Log row
                self._log_row(doc, pdf_name, "success")
                success += 1

                if i % 50 == 0:
                    logger.info("Generated %d/%d documents", i, self.count)

            except Exception as exc:
                failed += 1
                self._log_row_raw(doc_id, str(exc), "failed")
                logger.error("Failed to generate %s: %s", doc_id, exc)

        summary = {
            "total_requested": self.count,
            "success": success,
            "failed": failed,
            "pdf_dir": str(self.pdf_dir),
            "label_dir": str(self.label_dir),
            "log_path": str(self.log_path),
        }
        logger.info("Done: %s", json.dumps(summary, ensure_ascii=False))
        return summary

    # -- internal --------------------------------------------------

    def _ensure_dirs(self) -> None:
        self.pdf_dir.mkdir(parents=True, exist_ok=True)
        self.label_dir.mkdir(parents=True, exist_ok=True)

    def _write_log_header(self) -> None:
        with open(self.log_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([
                "doc_id", "pdf_filename", "status",
                "doc_number", "doc_type",
                "seller_name", "seller_tax_id",
                "buyer_name", "buyer_tax_id",
                "num_items", "subtotal", "vat_amount", "grand_total",
                "error",
            ])

    def _log_row(self, doc: ProcurementDocument, pdf_name: str, status: str) -> None:
        with open(self.log_path, "a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([
                doc.doc_id, pdf_name, status,
                doc.doc_number, doc.doc_type,
                doc.seller_name, doc.seller_tax_id,
                doc.buyer_name, doc.buyer_tax_id,
                len(doc.items), doc.subtotal, doc.vat_amount, doc.grand_total,
                "",
            ])

    def _log_row_raw(self, doc_id: str, error: str, status: str) -> None:
        with open(self.log_path, "a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([doc_id, "", status, "", "", "", "", "", "", "", "", "", "", error])

    def _generate_document(
        self, doc_id: str, rng: random.Random
    ) -> ProcurementDocument:
        """Build and validate a single ``ProcurementDocument``."""
        p = self.provider

        # Line items
        raw_items = p.line_items()
        items = [
            LineItem(
                sku=sku, name=name, unit=unit,
                quantity=qty, unit_price=price, total=total,
            )
            for sku, name, unit, qty, price, total in raw_items
        ]

        subtotal = round(sum(i.total for i in items), 2)
        vat_rate = rng.choice([0.07, 0.07, 0.07, 0.0])  # mostly VAT, some exempt
        vat_amount = round(subtotal * vat_rate, 2)
        grand_total = round(subtotal + vat_amount, 2)

        doc_date = date.today() - timedelta(days=rng.randint(0, 720))
        due_date = doc_date + timedelta(days=rng.choice([0, 15, 30, 60]))

        signatory_name, signatory_position = p.signatory()

        doc = ProcurementDocument(
            doc_id=doc_id,
            doc_type=p.doc_type(),
            doc_number=p.doc_number(),
            seller_name=p.company_name(),
            seller_address=p.address(),
            seller_tax_id=p.tax_id(),
            seller_phone=p.phone(),
            buyer_name=p.company_name(),
            buyer_address=p.address(),
            buyer_tax_id=p.tax_id(),
            doc_date=doc_date,
            due_date=due_date,
            items=items,
            subtotal=subtotal,
            vat_rate=vat_rate,
            vat_amount=vat_amount,
            grand_total=grand_total,
            signatory_name=signatory_name,
            signatory_position=signatory_position,
        )
        # Pydantic validation happens on construction; if it fails, the
        # exception propagates and is logged as a failure.
        return doc
