from datetime import date
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field



def decimal_string(value):
    if not isinstance(value, (str, Decimal)):
        raise ValueError("Use a decimal string")
    return value


Quantity = Annotated[Decimal, BeforeValidator(decimal_string), Field(gt=0, max_digits=20, decimal_places=6, allow_inf_nan=False)]
Nonnegative = Annotated[Decimal, BeforeValidator(decimal_string), Field(ge=0, max_digits=20, decimal_places=6, allow_inf_nan=False)]
Reference = Annotated[str, Field(min_length=1, max_length=100)]
Reason = Annotated[str, Field(min_length=1, max_length=500)]
BatchStatus = Literal["eligible", "quarantined", "rejected"]


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Item(Payload):
    product_id: UUID
    unit_id: UUID
    quantity: Quantity
    batch_id: UUID | None = None


class LocationItem(Item):
    warehouse_id: UUID


class Document(Payload):
    reference: Reference
    reason: Reason
    accounting_date: date


class Opening(Document, LocationItem):
    unit_cost: Nonnegative


class Adjustment(Opening):
    unit_cost: Nonnegative | None = None
    kind: Literal["stock_in", "stock_out", "increase", "decrease", "damage", "customer_return", "supplier_return"]
    reservation_id: UUID | None = None
    original_movement_id: UUID | None = None


class Transfer(Document):
    source_warehouse_id: UUID
    destination_warehouse_id: UUID
    lines: list[Item] = Field(min_length=1, max_length=100)


class CountLine(Payload):
    product_id: UUID
    batch_id: UUID | None = None
    counted: Nonnegative
    unit_cost: Nonnegative | None = None


class Count(Document):
    warehouse_id: UUID
    lines: list[CountLine] = Field(min_length=1, max_length=100)


class Reservation(LocationItem):
    reference: Reference


class BatchCreate(Payload):
    product_id: UUID
    code: Annotated[str, Field(min_length=1, max_length=80)]
    received_date: date
    expiry_date: date | None = None
    status: BatchStatus = "eligible"


class BatchUpdate(Payload):
    status: BatchStatus


class Policy(Payload):
    asset_account_id: UUID
    raw_material_account_id: UUID | None = None
    finished_goods_account_id: UUID | None = None
    opening_account_id: UUID
    adjustment_account_id: UUID
    allocation: Literal["FIFO", "FEFO"] = "FEFO"


class Rule(Payload):
    product_id: UUID
    warehouse_id: UUID
    threshold: Nonnegative


class Filters(Payload):
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=25, ge=1, le=100)
    product_id: UUID | None = None
    warehouse_id: UUID | None = None
    batch_id: UUID | None = None

class PostDate(Payload):
    accounting_date: date | None = None


class AccountCreate(Payload):
    code: Annotated[str, Field(min_length=1, max_length=40)]
    name: Annotated[str, Field(min_length=1, max_length=160)]
    kind: Literal["asset", "liability", "equity", "income", "expense"]
