from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, Field, WithJsonSchema

_AMOUNT_HINT = (
    "Digits with '.' decimal, '-' if negative, no currency symbols "
    "or thousands separators; empty string if not printed."
)


def _clean_amount(value):
    if isinstance(value, str):
        value = value.strip().replace("$", "").replace(",", "")
        return value or None
    return value


# Claude sees a plain string; Python gets Decimal or None (empty string -> None).
Amount = Annotated[
    Decimal | None,
    BeforeValidator(_clean_amount),
    WithJsonSchema(
        {
            "type": "string",
            "pattern": r"^(-?\d+(\.\d+)?)?$",
            "description": _AMOUNT_HINT,
        }
    ),
]


class Charge(BaseModel):
    type: Literal["tax", "deposit", "freight", "discount", "other"] | None = Field(
        description=(
            "tax; deposit (e.g. bottle deposit); freight (delivery, fuel surcharge); "
            "discount (invoice-level); other."
        ),
    )
    description: str | None
    amount: Amount


class LineItem(BaseModel):
    upc: str | None = Field(
        description="UPC/PLU barcode number (~12 digits), not the item code.",
    )
    item_code: str | None = Field(
        description="Vendor's internal item code (often shorter or with letters).",
    )
    brand: str | None
    description: str | None
    quantity_ordered: Amount
    quantity_delivered: Amount = Field(
        description=(
            "Delivered/shipped quantity; if only one quantity is printed, put it here. "
            + _AMOUNT_HINT
        ),
    )
    unit_price_before_discount: Amount
    discount: str | None = Field(description="Exactly as printed.")
    unit_price: Amount = Field(
        description=(
            "Final unit price after discount; "
            "if only one price is printed, put it here. " + _AMOUNT_HINT
        ),
    )
    line_total: Amount


class Invoice(BaseModel):
    currency: Literal["CAD", "USD"] = Field(
        description='Use "CAD" unless the invoice explicitly says USD.',
    )
    vendor_name: str | None = Field(description="Often shown only in the logo.")
    invoice_number: str | None
    invoice_date: date | None = Field(
        description="The invoice date; if only one date is printed, use it.",
    )
    order_date: date | None = Field(
        description="Only if a separate order date is printed."
    )
    page_numbers: list[int] = Field(
        description="Printed page numbers of this invoice found in the file.",
    )
    page_count: int | None = Field(
        description='Total pages printed (e.g. "Page 1 of 2" -> 2).',
    )
    line_items: list[LineItem]
    subtotal: Amount
    charges: list[Charge]
    total: Amount


class ExtractionResult(BaseModel):
    """Everything extracted from one file."""

    invoices: list[Invoice] = Field(
        description=(
            "Every invoice found in the file, in page order; empty list if none."
        ),
    )
