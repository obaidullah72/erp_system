from datetime import date
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator, model_validator

from app.modules.inventory.schemas import Document, Payload, Quantity, Reason, Reference
from app.modules.sales.schemas import PositiveMoney

Code = Annotated[str, Field(min_length=1, max_length=60)]
Name = Annotated[str, Field(min_length=1, max_length=160)]
Weekday = Annotated[int, Field(ge=0, le=6)]


class PolicyInput(Payload):
    wip_account_id: UUID
    loss_account_id: UUID
    scrap_account_id: UUID | None = None


class BomInput(Payload):
    code: Code
    name: Name
    product_id: UUID


class BomMaterial(Payload):
    product_id: UUID
    unit_id: UUID
    quantity: Quantity


class BomVersionInput(Payload):
    yield_quantity: Quantity
    lines: list[BomMaterial] = Field(min_length=1, max_length=100)


class OrderInput(Payload):
    reference: Reference
    bom_version_id: UUID
    warehouse_id: UUID
    planned_date: date
    quantity: Quantity


class ExceptionInput(Payload):
    day: date
    action: Literal["skip", "run"]


class ScheduleInput(Payload):
    code: Code
    name: Name
    bom_version_id: UUID
    warehouse_id: UUID
    quantity: Quantity
    timezone: Annotated[str, Field(max_length=80)]
    starts_on: date
    ends_on: date
    weekdays: list[Weekday] = Field(min_length=1, max_length=7)
    exceptions: list[ExceptionInput] = Field(default_factory=list, max_length=365)
    enabled: bool = True

    @field_validator("timezone")
    @classmethod
    def valid_timezone(cls, value):
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("Use a valid IANA timezone") from None
        return value

    @model_validator(mode="after")
    def valid_dates(self):
        if self.ends_on < self.starts_on:
            raise ValueError("The schedule must end on or after its start")
        if len(set(self.weekdays)) != len(self.weekdays):
            raise ValueError("Weekdays must be unique")
        if len({item.day for item in self.exceptions}) != len(self.exceptions):
            raise ValueError("Exception dates must be unique")
        if any(not self.starts_on <= item.day <= self.ends_on for item in self.exceptions):
            raise ValueError("Exception dates must fall within the schedule")
        return self


class GenerateInput(Payload):
    through: date | None = None


class ConsumptionInput(Document):
    product_id: UUID
    unit_id: UUID
    quantity: Quantity
    batch_id: UUID | None = None
    use: Literal["production", "normal_waste", "abnormal_loss"] = "production"


class OutputInput(Payload):
    reference: Reference
    code: Annotated[str, Field(min_length=1, max_length=80)]
    produced_on: date
    expiry_date: date | None = None
    quantity: Quantity
    kind: Literal["finished", "rejected", "rework", "scrap"] = "finished"


class CheckResult(Payload):
    name: Name
    passed: bool


class QualityInput(Payload):
    output_id: UUID
    accounting_date: date
    disposition: Literal["pass", "quarantine", "reject", "rework", "scrap"]
    checks: list[CheckResult] = Field(min_length=1, max_length=40)
    notes: Reason


class CostInput(Document):
    source_line_id: UUID
    amount: PositiveMoney
    kind: Literal["labor", "overhead"]


class CompleteInput(Payload):
    accounting_date: date
    output_id: UUID | None = None
    close_order: bool = False
    reason: Reason | None = None


class ReserveMaterialInput(Payload):
    product_id: UUID
    quantity: Quantity
    batch_id: UUID | None = None
    reason: Reason
