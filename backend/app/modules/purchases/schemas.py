from datetime import date
from uuid import UUID

from pydantic import Field

from app.modules.inventory.schemas import Nonnegative, Payload, Quantity, Reference


class OrderLine(Payload):
    product_id: UUID
    unit_id: UUID
    quantity: Quantity
    unit_cost: Nonnegative


class Order(Payload):
    supplier_id: UUID
    warehouse_id: UUID
    reference: Reference
    lines: list[OrderLine] = Field(min_length=1, max_length=100)


class ReceiptLine(Payload):
    order_line_id: UUID
    quantity: Quantity
    batch_id: UUID | None = None


class Receipt(Payload):
    order_id: UUID
    reference: Reference
    accounting_date: date
    lines: list[ReceiptLine] = Field(min_length=1, max_length=100)


class InvoiceLine(Payload):
    receipt_line_id: UUID
    base_quantity: Quantity


class Invoice(Payload):
    supplier_id: UUID
    reference: Reference
    accounting_date: date
    lines: list[InvoiceLine] = Field(min_length=1, max_length=100)


class Policy(Payload):
    clearing_account_id: UUID
    payable_account_id: UUID
