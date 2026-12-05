from datetime import date
from decimal import Decimal
from uuid import UUID

from pydantic import Field

from app.modules.inventory.schemas import Document, Nonnegative, Payload, Quantity, Reference
from app.modules.sales.schemas import Money, PositiveMoney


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


class ExternalFreight(Payload):
    supplier_id: UUID
    reference: Reference
    amount: PositiveMoney
    due_date: date | None = None


class Receipt(Payload):
    order_id: UUID
    reference: Reference
    accounting_date: date
    landed_charge: Money = Decimal(0)
    external_freight: ExternalFreight | None = None
    lines: list[ReceiptLine] = Field(min_length=1, max_length=100)


class InvoiceLine(Payload):
    receipt_line_id: UUID
    base_quantity: Quantity


class Invoice(Payload):
    supplier_id: UUID
    reference: Reference
    accounting_date: date
    discount: Money = Decimal(0)
    lines: list[InvoiceLine] = Field(min_length=1, max_length=100)


class Policy(Payload):
    clearing_account_id: UUID
    payable_account_id: UUID

    tax_account_id: UUID | None = None
    variance_account_id: UUID | None = None
    tax_rate: Decimal = Field(default=Decimal(0), ge=0, le=100, decimal_places=6)
    over_receipt_percent: Decimal = Field(default=Decimal(0), ge=0, le=100, decimal_places=6)


class ReturnLine(Payload):
    invoice_line_id: UUID
    quantity: Quantity


class Return(Document):
    invoice_id: UUID
    reimbursement_payment_id: UUID | None = None
    lines: list[ReturnLine] = Field(min_length=1, max_length=100)



class ReceiptReturnLine(Payload):
    receipt_line_id: UUID
    quantity: Quantity


class ReceiptReturn(Document):
    receipt_id: UUID
    lines: list[ReceiptReturnLine] = Field(min_length=1, max_length=100)
