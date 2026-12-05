from datetime import date
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID
from pydantic import BeforeValidator, BaseModel, EmailStr, ConfigDict, Field, field_validator, model_validator

from app.modules.inventory.schemas import Payload, Reference, decimal_string


class PostingLine(BaseModel):
    model_config = ConfigDict(extra='forbid', frozen=True)
    mapping: str = Field(min_length=1, max_length=60)
    debit: Decimal = Field(default=Decimal('0'), ge=0, lt=Decimal('100000000000000'), max_digits=20, decimal_places=2, allow_inf_nan=False)
    credit: Decimal = Field(default=Decimal('0'), ge=0, lt=Decimal('100000000000000'), max_digits=20, decimal_places=2, allow_inf_nan=False)

    @field_validator('debit', 'credit', mode='before')
    @classmethod
    def decimal_only(cls, value):
        if not isinstance(value, (str, Decimal)):
            raise ValueError('Money must be a decimal string or Decimal')
        return value

    @model_validator(mode='after')
    def one_side(self):
        if (self.debit > 0) == (self.credit > 0):
            raise ValueError('Exactly one side must be positive')
        return self


class PostingEvent(BaseModel):
    model_config = ConfigDict(extra='forbid', frozen=True)
    business_id: UUID
    actor_id: UUID
    source_type: str = Field(min_length=1, max_length=60, pattern=r'^[a-z][a-z0-9_]*$')
    source_id: str = Field(min_length=1, max_length=100)
    event: str = Field(min_length=1, max_length=60, pattern=r'^[a-z][a-z0-9_]*$')
    accounting_date: date
    currency: str = Field(pattern=r'^[A-Z]{3}$')
    lines: tuple[PostingLine, ...] = Field(min_length=2, max_length=500)


AccountKind = Literal["asset", "liability", "equity", "income", "expense"]
Amount = Annotated[Decimal, BeforeValidator(decimal_string), Field(decimal_places=2, lt=10**14, gt=-(10**14))]
Positive = Annotated[Amount, Field(gt=0)]
Memo = Annotated[str, Field(min_length=1, max_length=500)]


class LedgerAccountInput(Payload):
    code: Annotated[str, Field(min_length=1, max_length=40)]
    name: Annotated[str, Field(min_length=1, max_length=160)]
    kind: AccountKind
    active: bool = True
    parent_id: UUID | None = None
    liquid_kind: Literal["cash", "bank"] | None = None
    cash_flow_category: Literal["operating", "investing", "financing"] | None = None


class JournalDraftLine(Payload):
    account_id: UUID
    debit: Amount = Decimal(0)
    credit: Amount = Decimal(0)


class JournalDraft(Payload):
    reference: Reference
    memo: Memo
    accounting_date: date
    kind: Literal["manual", "opening"] = "manual"
    lines: list[JournalDraftLine] = Field(min_length=2, max_length=100)


class FiscalPeriodInput(Payload):
    name: Reference
    starts_on: date
    ends_on: date


class JournalReversalInput(Payload):
    accounting_date: date
    reason: Memo


class CashTransferInput(Payload):
    reference: Reference
    memo: Memo
    accounting_date: date
    from_account_id: UUID
    to_account_id: UUID
    amount: Positive


class ExpenseDraft(Payload):
    supplier_id: UUID | None = None
    due_date: date | None = None
    reference: Reference
    memo: Memo
    accounting_date: date
    expense_account_id: UUID
    payment_account_id: UUID
    amount: Positive


class ReconciliationInput(Payload):
    account_id: UUID
    bank_import_id: UUID | None = None
    as_of: date
    statement_balance: Amount
    memo: Memo


class CashClosingInput(ReconciliationInput):
    variance_account_id: UUID | None = None


class BankStatementLineInput(Payload):
    external_id: Reference
    accounting_date: date
    amount: Amount
    description: Memo


class BankStatementInput(Payload):
    account_id: UUID
    reference: Reference
    starts_on: date
    ends_on: date
    opening_balance: Amount
    closing_balance: Amount
    lines: list[BankStatementLineInput] = Field(max_length=1000)


class BankMatchInput(Payload):
    statement_line_id: UUID
    journal_line_id: UUID


class PartyAdvanceInput(Payload):
    direction: Literal["customer", "supplier"]
    party_id: UUID
    liquid_account_id: UUID
    advance_account_id: UUID
    reference: Reference
    accounting_date: date
    amount: Positive


class AdvanceAllocationInput(Payload):
    invoice_id: UUID
    accounting_date: date
    amount: Positive


class AdvanceCorrectionInput(JournalReversalInput):
    replacement_invoice_id: UUID | None = None


class BankMatchGroupInput(Payload):
    statement_line_ids: list[UUID] = Field(min_length=1, max_length=100)
    journal_line_ids: list[UUID] = Field(min_length=1, max_length=100)


class ReminderRuleInput(Payload):
    recipient: EmailStr
    subject: Annotated[str, Field(min_length=1, max_length=160)]
    body: Annotated[str, Field(min_length=1, max_length=4000)]
    grace_days: int = Field(ge=0, le=90)
    repeat_days: int = Field(ge=1, le=90)
    enabled: bool = False
