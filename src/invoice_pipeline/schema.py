from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field


class Charge(BaseModel):
    type: Literal["tax", "deposit", "freight", "discount", "other"] | None = Field(
        default=None,
        description=(
            "tax; deposit (e.g. bottle deposit); freight (delivery, fuel surcharge); "
            "discount (invoice-level); other."
        ),
    )
    description: str | None = None
    amount: Decimal | None = None


class LineItem(BaseModel):
    upc: str | None = Field(
        default=None,
        description="UPC/PLU barcode number (~12 digits), not the item code.",
    )
    item_code: str | None = Field(
        default=None,
        description="Vendor's internal item code (often shorter or with letters).",
    )
    brand: str | None = None
    description: str | None = None
    quantity_ordered: Decimal | None = None
    quantity_delivered: Decimal | None = Field(
        default=None,
        description=(
            "Delivered/shipped quantity; if only one quantity is printed, put it here."
        ),
    )
    unit_price_before_discount: Decimal | None = None
    discount: str | None = Field(default=None, description="Exactly as printed.")
    unit_price: Decimal | None = Field(
        default=None,
        description=(
            "Final unit price after discount; "
            "if only one price is printed, put it here."
        ),
    )
    line_total: Decimal | None = None


class Invoice(BaseModel):
    currency: Literal["CAD", "USD"] = Field(
        default="CAD",
        description='"USD" only if the invoice explicitly says USD.',
    )
    vendor_name: str | None = Field(
        default=None, description="Often shown only in the logo."
    )
    invoice_number: str | None = None
    invoice_date: date | None = Field(
        default=None,
        description="The invoice date; if only one date is printed, use it.",
    )
    order_date: date | None = Field(
        default=None, description="Only if a separate order date is printed."
    )
    page_numbers: list[int] = Field(
        default_factory=list,
        description="Printed page numbers of this invoice found in the file.",
    )
    page_count: int | None = Field(
        default=None,
        description='Total pages printed (e.g. "Page 1 of 2" -> 2).',
    )
    line_items: list[LineItem] = Field(default_factory=list)
    subtotal: Decimal | None = None
    charges: list[Charge] = Field(default_factory=list)
    total: Decimal | None = None
