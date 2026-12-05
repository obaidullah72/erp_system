from datetime import date
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BeforeValidator, Field

from app.modules.inventory.schemas import Document, Item, Payload, Quantity, Reference, decimal_string

Money = Annotated[Decimal, BeforeValidator(decimal_string), Field(ge=0, lt=100000000000000, decimal_places=2)]
PositiveMoney = Annotated[Money, Field(gt=0)]


class InvoiceLine(Item):
    discount: Money = Decimal(0)


class Invoice(Payload):
    reference: Reference
    accounting_date: date
    customer_id: UUID | None = None
    warehouse_id: UUID
    price_type: Literal["retail", "wholesale"] = "retail"
    lines: list[InvoiceLine] = Field(min_length=1, max_length=100)


class Settlement(Payload):
    method_id: UUID
    amount: PositiveMoney
    reference: Reference


class Checkout(Invoice):
    payment: Settlement | None = None


class Payment(Settlement):
    invoice_type: Literal["sale", "purchase"]
    invoice_id: UUID
    accounting_date: date


class Policy(Payload):
    receivable_account_id: UUID
    revenue_account_id: UUID
    cost_account_id: UUID
    tax_account_id: UUID | None = None
    tax_rate: Annotated[Decimal, Field(ge=0, le=100, decimal_places=6)] = Decimal(0)


class Method(Payload):
    name: Annotated[str, Field(min_length=1, max_length=80)]
    account_id: UUID
    active: bool = True


class ReturnLine(Payload):
    allocation_id: UUID
    quantity: Quantity
    disposition: Literal["resalable", "damaged", "quarantined"]


class Return(Document):
    invoice_id: UUID
    refund_payment_id: UUID | None = None
    lines: list[ReturnLine] = Field(min_length=1, max_length=100)
