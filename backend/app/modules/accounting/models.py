"""Accounting workflow records. Posted amounts live in the journal ledger."""
from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import CheckConstraint, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.modules.inventory.models import VALUE, TenantEntity, tenant_reference


class FiscalPeriod(TenantEntity, Base):
    __tablename__ = "fiscal_periods"
    name: Mapped[str] = mapped_column(String(100))
    starts_on: Mapped[date]
    ends_on: Mapped[date]
    closed: Mapped[bool] = mapped_column(default=False)
    __table_args__ = (
        UniqueConstraint("business_id", "name"),
        CheckConstraint("ends_on >= starts_on", name="dates"),
    )


class AccountingDocument(TenantEntity, Base):
    __tablename__ = "accounting_documents"
    kind: Mapped[str] = mapped_column(String(20))
    reference: Mapped[str] = mapped_column(String(100))
    memo: Mapped[str] = mapped_column(String(500))
    accounting_date: Mapped[date]
    lines: Mapped[list] = mapped_column(JSON)
    journal_id: Mapped[UUID | None]
    reversal_id: Mapped[UUID | None]
    reversal_reason: Mapped[str | None] = mapped_column(String(500))
    supplier_id: Mapped[UUID | None]
    supplier_invoice_id: Mapped[UUID | None]
    due_date: Mapped[date | None]
    __table_args__ = (
        UniqueConstraint("business_id", "id"),
        UniqueConstraint("business_id", "kind", "reference"),
        tenant_reference("journal_id", "journal_entries"),
        tenant_reference("reversal_id", "journal_entries"),
        tenant_reference("supplier_id", "parties"),
        tenant_reference("supplier_invoice_id", "supplier_invoices"),
        CheckConstraint("kind IN ('manual','opening','expense','transfer','cash_adjustment')", name="kind"),
    )


class Reconciliation(TenantEntity, Base):
    __tablename__ = "reconciliation_sessions"
    account_id: Mapped[UUID]
    bank_import_id: Mapped[UUID | None]
    adjustment_journal_id: Mapped[UUID | None]
    as_of: Mapped[date]
    statement_balance: Mapped[Decimal] = mapped_column(VALUE)
    expected_balance: Mapped[Decimal | None] = mapped_column(VALUE)
    finalized: Mapped[bool] = mapped_column(default=False)
    memo: Mapped[str] = mapped_column(String(500))
    __table_args__ = (
        UniqueConstraint("business_id", "id"),
        UniqueConstraint("business_id", "account_id", "as_of"),
        UniqueConstraint("business_id", "bank_import_id"),
        tenant_reference("bank_import_id", "bank_statement_imports"),
        tenant_reference("adjustment_journal_id", "journal_entries"),
        tenant_reference("account_id", "accounts"),
    )


class BankImport(TenantEntity, Base):
    __tablename__ = "bank_statement_imports"
    account_id: Mapped[UUID]
    reference: Mapped[str] = mapped_column(String(100))
    starts_on: Mapped[date]
    ends_on: Mapped[date]
    opening_balance: Mapped[Decimal] = mapped_column(VALUE)
    closing_balance: Mapped[Decimal] = mapped_column(VALUE)
    __table_args__ = (
        UniqueConstraint("business_id", "id"),
        UniqueConstraint("business_id", "account_id", "reference"),
        tenant_reference("account_id", "accounts"),
        CheckConstraint("ends_on >= starts_on", name="dates"),
    )


class BankStatementLine(TenantEntity, Base):
    __tablename__ = "bank_statement_lines"
    import_id: Mapped[UUID]
    account_id: Mapped[UUID]
    external_id: Mapped[str] = mapped_column(String(100))
    accounting_date: Mapped[date]
    amount: Mapped[Decimal] = mapped_column(VALUE)
    description: Mapped[str] = mapped_column(String(500))
    __table_args__ = (
        UniqueConstraint("business_id", "id"),
        UniqueConstraint("business_id", "account_id", "external_id"),
        tenant_reference("import_id", "bank_statement_imports"),
        tenant_reference("account_id", "accounts"),
        CheckConstraint("amount <> 0", name="amount"),
    )


class BankMatch(TenantEntity, Base):
    __tablename__ = "reconciliation_matches"
    reconciliation_id: Mapped[UUID]
    statement_line_id: Mapped[UUID]
    journal_line_id: Mapped[UUID]
    __table_args__ = (
        UniqueConstraint("business_id", "statement_line_id"),
        UniqueConstraint("business_id", "journal_line_id"),
        tenant_reference("statement_line_id", "bank_statement_lines"),
        tenant_reference("reconciliation_id", "reconciliation_sessions"),
        tenant_reference("journal_line_id", "journal_entry_lines"),
    )


class PartyAdvance(TenantEntity, Base):
    __tablename__ = "party_advances"
    direction: Mapped[str] = mapped_column(String(8))
    party_id: Mapped[UUID]
    liquid_account_id: Mapped[UUID | None]
    commercial_note_id: Mapped[UUID | None]
    advance_account_id: Mapped[UUID]
    journal_id: Mapped[UUID]
    reference: Mapped[str] = mapped_column(String(100))
    accounting_date: Mapped[date]
    amount: Mapped[Decimal] = mapped_column(VALUE)
    reversed_on: Mapped[date | None]
    reversal_journal_id: Mapped[UUID | None]
    reversal_reason: Mapped[str | None] = mapped_column(String(500))
    __table_args__ = (
        UniqueConstraint("business_id", "id"),
        UniqueConstraint("business_id", "direction", "reference"),
        tenant_reference("party_id", "parties"),
        UniqueConstraint("business_id", "commercial_note_id"),
        tenant_reference("commercial_note_id", "commercial_notes"),
        CheckConstraint("(liquid_account_id IS NULL) <> (commercial_note_id IS NULL)", name="funding_source"),
        tenant_reference("liquid_account_id", "accounts"),
        tenant_reference("advance_account_id", "accounts"),
        tenant_reference("reversal_journal_id", "journal_entries"),
        CheckConstraint("(reversed_on IS NULL) = (reversal_journal_id IS NULL) AND "
                        "(reversed_on IS NULL OR reversed_on >= accounting_date)", name="reversal"),
        tenant_reference("journal_id", "journal_entries"),
        CheckConstraint("direction IN ('customer','supplier') AND amount > 0", name="direction_amount"),
    )


class AdvanceAllocation(TenantEntity, Base):
    __tablename__ = "advance_allocations"
    advance_id: Mapped[UUID]
    sale_id: Mapped[UUID | None]
    supplier_invoice_id: Mapped[UUID | None]
    journal_id: Mapped[UUID]
    accounting_date: Mapped[date]
    amount: Mapped[Decimal] = mapped_column(VALUE)
    reversed_on: Mapped[date | None]
    reversal_journal_id: Mapped[UUID | None]
    reversal_reason: Mapped[str | None] = mapped_column(String(500))
    __table_args__ = (
        tenant_reference("advance_id", "party_advances"),
        tenant_reference("sale_id", "sales_invoices"),
        tenant_reference("supplier_invoice_id", "supplier_invoices"),
        tenant_reference("reversal_journal_id", "journal_entries"),
        CheckConstraint("(reversed_on IS NULL) = (reversal_journal_id IS NULL) AND "
                        "(reversed_on IS NULL OR reversed_on >= accounting_date)", name="reversal"),
        tenant_reference("journal_id", "journal_entries"),
        CheckConstraint("(sale_id IS NULL) <> (supplier_invoice_id IS NULL) AND amount > 0", name="allocation"),
    )


class ExpenseAttachment(TenantEntity, Base):
    __tablename__ = "expense_attachments"
    expense_id: Mapped[UUID]
    filename: Mapped[str] = mapped_column(String(160))
    media_type: Mapped[str] = mapped_column(String(32))
    digest: Mapped[str] = mapped_column(String(64))
    content: Mapped[bytes]
    __table_args__ = (
        tenant_reference("expense_id", "accounting_documents"),
        UniqueConstraint("business_id", "expense_id", "digest"),
    )


class BankMatchGroup(TenantEntity, Base):
    __tablename__ = "bank_match_groups"
    reconciliation_id: Mapped[UUID]
    amount: Mapped[Decimal] = mapped_column(VALUE)
    __table_args__ = (
        UniqueConstraint("business_id", "id"),
        tenant_reference("reconciliation_id", "reconciliation_sessions"),
    )


class MatchedStatementLine(TenantEntity, Base):
    __tablename__ = "bank_match_group_statement_lines"
    group_id: Mapped[UUID]
    line_id: Mapped[UUID]
    __table_args__ = (
        UniqueConstraint("business_id", "line_id"),
        tenant_reference("group_id", "bank_match_groups"),
        tenant_reference("line_id", "bank_statement_lines"),
    )


class MatchedLedgerLine(TenantEntity, Base):
    __tablename__ = "bank_match_group_ledger_lines"
    group_id: Mapped[UUID]
    line_id: Mapped[UUID]
    __table_args__ = (
        UniqueConstraint("business_id", "line_id"),
        tenant_reference("group_id", "bank_match_groups"),
        tenant_reference("line_id", "journal_entry_lines"),
    )


class ReminderRule(TenantEntity, Base):
    __tablename__ = "reminder_rules"
    customer_id: Mapped[UUID]
    recipient: Mapped[str] = mapped_column(String(254))
    subject: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(String(4000))
    grace_days: Mapped[int]
    repeat_days: Mapped[int]
    enabled: Mapped[bool]
    __table_args__ = (
        UniqueConstraint("business_id", "id"),
        UniqueConstraint("business_id", "customer_id"),
        tenant_reference("customer_id", "parties"),
        CheckConstraint("grace_days BETWEEN 0 AND 90 AND repeat_days BETWEEN 1 AND 90", name="schedule"),
    )


class ReminderDelivery(TenantEntity, Base):
    __tablename__ = "reminder_deliveries"
    rule_id: Mapped[UUID]
    invoice_id: Mapped[UUID]
    scheduled_on: Mapped[date]
    recipient: Mapped[str] = mapped_column(String(254))
    subject: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(String(5000))
    status: Mapped[str] = mapped_column(String(12), default="pending")
    __table_args__ = (
        UniqueConstraint("business_id", "invoice_id", "scheduled_on"),
        tenant_reference("rule_id", "reminder_rules"),
        tenant_reference("invoice_id", "sales_invoices"),
        CheckConstraint("status IN ('pending','sending','sent','failed','skipped')", name="status"),
    )
