"""
PDF builder for Thai procurement documents using fpdf2.

Renders a structured ``ProcurementDocument`` into a formatted PDF that
mimics real Thai tax-invoices (header / address block / items table /
totals / signature area).
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from fpdf import FPDF

from .fonts import FontManager
from .models import ProcurementDocument


class ProcurementPDFBuilder:
    """Render a single ``ProcurementDocument`` to a PDF file."""

    def __init__(
        self,
        font_manager: Optional[FontManager] = None,
        font_family: str = "Sarabun",
        page_size: str = "A4",
    ):
        self.font_manager = font_manager or FontManager()
        self.font_manager.discover()
        self.font_family = self.font_manager.get_family(font_family)
        self.page_size = page_size

    # -- public API ------------------------------------------------

    def build(self, doc: ProcurementDocument, output_path: Path) -> Path:
        """Render *doc* to *output_path* and return the path."""
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        pdf = self._new_pdf()
        self._draw_header(pdf, doc)
        self._draw_parties(pdf, doc)
        self._draw_items_table(pdf, doc)
        self._draw_totals(pdf, doc)
        self._draw_signature(pdf, doc)

        pdf.output(str(output_path))
        return output_path

    # -- internal helpers ------------------------------------------

    def _new_pdf(self) -> FPDF:
        pdf = FPDF(orientation="P", unit="mm", format=self.page_size)
        pdf.set_auto_page_break(auto=True, margin=20)
        self.font_manager.register(pdf, self.font_family)
        pdf.add_page()
        pdf.set_margins(15, 15, 15)
        return pdf

    def _set_font(self, pdf: FPDF, size: float = 12, style: str = ""):
        pdf.set_font(self.font_family, style=style, size=size)

    # ---- header --------------------------------------------------

    def _draw_header(self, pdf: FPDF, doc: ProcurementDocument) -> None:
        # Company name (bold, large)
        self._set_font(pdf, size=16, style="B")
        pdf.cell(0, 8, doc.seller_name, new_x="LMARGIN", new_y="NEXT", align="L")

        # Address (small)
        self._set_font(pdf, size=10)
        pdf.multi_cell(0, 5, doc.seller_address, align="L")
        if doc.seller_phone:
            pdf.cell(0, 5, f"โทร: {doc.seller_phone}", new_x="LMARGIN", new_y="NEXT", align="L")

        # Tax ID
        pdf.cell(0, 5, f"เลขประจำตัวผู้เสียภาษี: {doc.seller_tax_id}",
                 new_x="LMARGIN", new_y="NEXT", align="L")

        # Horizontal rule
        pdf.ln(2)
        pdf.set_draw_color(200)
        pdf.line(15, pdf.get_y(), 195, pdf.get_y())
        pdf.ln(3)

        # Document type + number
        self._set_font(pdf, size=14, style="B")
        pdf.cell(0, 8, doc.doc_type, new_x="LMARGIN", new_y="NEXT", align="C")
        self._set_font(pdf, size=11)
        pdf.cell(0, 6, f"เลขที่: {doc.doc_number}", new_x="LMARGIN", new_y="NEXT", align="C")
        pdf.ln(3)

    # ---- buyer / seller ------------------------------------------

    def _draw_parties(self, pdf: FPDF, doc: ProcurementDocument) -> None:
        self._set_font(pdf, size=10)
        y_start = pdf.get_y()

        # Left column: buyer (ลูกค้า)
        pdf.set_xy(15, y_start)
        self._set_font(pdf, size=10, style="B")
        pdf.cell(90, 5, "ลูกค้า / ผู้ซื้อ", new_x="LMARGIN", new_y="NEXT")
        self._set_font(pdf, size=10)
        pdf.multi_cell(90, 5,
                       f"ชื่อ: {doc.buyer_name}\nที่อยู่: {doc.buyer_address}\n"
                       f"เลขประจำตัวผู้เสียภาษี: {doc.buyer_tax_id}",
                       align="L")

        # Right column: date
        date_str = doc.doc_date.strftime("%d/%m/%Y")
        due_str = doc.due_date.strftime("%d/%m/%Y") if doc.due_date else "-"
        pdf.set_xy(110, y_start)
        self._set_font(pdf, size=10)
        pdf.cell(85, 5, f"วันที่: {date_str}", new_x="LMARGIN", new_y="NEXT", align="R")
        pdf.set_x(110)
        pdf.cell(85, 5, f"กำหนดชำระ: {due_str}", new_x="LMARGIN", new_y="NEXT", align="R")
        pdf.ln(5)

    # ---- items table ---------------------------------------------

    def _draw_items_table(self, pdf: FPDF, doc: ProcurementDocument) -> None:
        col_w = [20, 65, 18, 20, 25, 27]  # mm  (sku, name, qty, unit, unit_price, total)
        headers = ["รหัสสินค้า", "รายการ", "จำนวน", "หน่วย", "ราคา/หน่วย", "จำนวนเงิน"]

        # Header row
        self._set_font(pdf, size=9, style="B")
        pdf.set_fill_color(240, 240, 240)
        for w, h in zip(col_w, headers):
            pdf.cell(w, 7, h, border=1, fill=True, align="C")
        pdf.ln()

        # Data rows
        self._set_font(pdf, size=9)
        for item in doc.items:
            row_h = 6
            pdf.cell(col_w[0], row_h, item.sku, border=1, align="C")
            pdf.cell(col_w[1], row_h, item.name[:45], border=1, align="L")
            pdf.cell(col_w[2], row_h, f"{item.quantity:g}", border=1, align="R")
            pdf.cell(col_w[3], row_h, item.unit, border=1, align="C")
            pdf.cell(col_w[4], row_h, f"{item.unit_price:,.2f}", border=1, align="R")
            pdf.cell(col_w[5], row_h, f"{item.total:,.2f}", border=1, align="R")
            pdf.ln()

        # Bottom border line
        pdf.ln(2)

    # ---- totals --------------------------------------------------

    def _draw_totals(self, pdf: FPDF, doc: ProcurementDocument) -> None:
        right_x = 130
        label_w = 40
        value_w = 40

        self._set_font(pdf, size=10)
        pdf.set_x(right_x)
        pdf.cell(label_w, 6, "รวมเป็นเงิน (฿)", border=1, align="L")
        pdf.cell(value_w, 6, f"{doc.subtotal:,.2f}", border=1, align="R")
        pdf.ln()

        pdf.set_x(right_x)
        pdf.cell(label_w, 6, f"ภาษีมูลค่าเพิ่ม {doc.vat_rate*100:.0f}% (฿)", border=1, align="L")
        pdf.cell(value_w, 6, f"{doc.vat_amount:,.2f}", border=1, align="R")
        pdf.ln()

        self._set_font(pdf, size=10, style="B")
        pdf.set_x(right_x)
        pdf.set_fill_color(245, 245, 245)
        pdf.cell(label_w, 7, "รวมทั้งสิ้น (฿)", border=1, fill=True, align="L")
        pdf.cell(value_w, 7, f"{doc.grand_total:,.2f}", border=1, fill=True, align="R")
        pdf.ln(8)

    # ---- signature -----------------------------------------------

    def _draw_signature(self, pdf: FPDF, doc: ProcurementDocument) -> None:
        self._set_font(pdf, size=10)
        y = pdf.get_y()
        pdf.set_x(120)
        pdf.cell(75, 5, "ขอแสดงความนับถือ", new_x="LMARGIN", new_y="NEXT", align="C")
        pdf.ln(12)
        pdf.set_x(120)
        pdf.cell(75, 5, f"({doc.signatory_name})", new_x="LMARGIN", new_y="NEXT", align="C")
        pdf.set_x(120)
        pdf.cell(75, 5, doc.signatory_position, new_x="LMARGIN", new_y="NEXT", align="C")
