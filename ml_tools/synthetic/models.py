"""
Pydantic models for procurement-document schema validation.

Every generated document is validated through these models before it is
written to disk, so downstream consumers (OCR trainers, label checkers)
can rely on the JSON ground-truth shape.
"""
from __future__ import annotations

from datetime import date
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator


class LineItem(BaseModel):
    """One row in the goods / services table."""

    sku: str = Field(..., description="Stock-keeping unit code, e.g. SKU-00042")
    name: str = Field(..., description="Item name (Thai or mixed)")
    quantity: float = Field(..., gt=0, description="Number of units")
    unit: str = Field("ชิ้น", description="Unit of measure (ชิ้น, กล่อง, แผ่น...)")
    unit_price: float = Field(..., gt=0, description="Price per unit in THB")
    total: float = Field(..., ge=0, description="quantity * unit_price")

    @field_validator("total")
    @classmethod
    def _check_total(cls, v, info):
        qty = info.data.get("quantity")
        price = info.data.get("unit_price")
        if qty is not None and price is not None:
            expected = round(qty * price, 2)
            if abs(v - expected) > 0.02:
                raise ValueError(
                    f"total {v} does not match qty*price {expected}"
                )
        return round(v, 2)


class ProcurementDocument(BaseModel):
    """Full structured content of one procurement / tax-invoice document."""

    doc_id: str = Field(..., description="Unique document identifier")
    doc_type: str = Field("ใบกำกับภาษี", description="Document type label")
    doc_number: str = Field(..., description="Invoice / receipt number")

    # Seller (right side header in Thai invoices)
    seller_name: str
    seller_address: str
    seller_tax_id: str = Field(..., min_length=13, max_length=13)
    seller_phone: str = ""

    # Buyer
    buyer_name: str
    buyer_address: str
    buyer_tax_id: str = Field(..., min_length=13, max_length=13)

    # Dates
    doc_date: date
    due_date: Optional[date] = None

    # Line items
    items: List[LineItem] = Field(..., min_length=1)

    # Monetary summary
    subtotal: float = Field(..., ge=0)
    vat_rate: float = Field(0.07, description="VAT rate (fraction, e.g. 0.07)")
    vat_amount: float = Field(..., ge=0)
    grand_total: float = Field(..., ge=0)

    # Signatory
    signatory_name: str = ""
    signatory_position: str = ""

    @field_validator("grand_total")
    @classmethod
    def _check_grand_total(cls, v, info):
        sub = info.data.get("subtotal")
        vat = info.data.get("vat_amount")
        if sub is not None and vat is not None:
            expected = round(sub + vat, 2)
            if abs(v - expected) > 0.02:
                raise ValueError(
                    f"grand_total {v} != subtotal+vat {expected}"
                )
        return round(v, 2)

    @field_validator("vat_amount")
    @classmethod
    def _check_vat(cls, v, info):
        sub = info.data.get("subtotal")
        rate = info.data.get("vat_rate")
        if sub is not None and rate is not None:
            expected = round(sub * rate, 2)
            if abs(v - expected) > 0.02:
                raise ValueError(
                    f"vat_amount {v} != subtotal*rate {expected}"
                )
        return round(v, 2)


class DocumentLabel(BaseModel):
    """JSON ground-truth label written alongside each PDF."""

    doc_id: str
    pdf_filename: str
    document: ProcurementDocument
    label_version: str = "1.0"
