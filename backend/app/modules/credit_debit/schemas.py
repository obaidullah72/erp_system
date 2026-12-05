from datetime import date
from typing import Literal
from uuid import UUID

from app.modules.inventory.schemas import Payload, Reason, Reference
from app.modules.sales.schemas import PositiveMoney


class NoteInput(Payload):
    invoice_type: Literal["sale", "purchase"]
    invoice_id: UUID
    kind: Literal["credit", "debit"]
    number: Reference
    accounting_date: date
    reason: Reason
    adjustment_account_id: UUID
    net: PositiveMoney
    use_original_tax: bool = False
    credit_account_id: UUID | None = None


class NoteReversalInput(Payload):
    number: Reference
    accounting_date: date
    reason: Reason
