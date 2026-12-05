"""Posted commercial adjustments that do not move stock or cash."""
from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import CheckConstraint, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.modules.inventory.models import VALUE, TenantEntity, tenant_reference


class CommercialNote(TenantEntity, Base):
    __tablename__ = "commercial_notes"
    sale_id: Mapped[UUID | None]
    supplier_invoice_id: Mapped[UUID | None]
    adjustment_account_id: Mapped[UUID]
    tax_account_id: Mapped[UUID | None]
    journal_id: Mapped[UUID]
    reverses_id: Mapped[UUID | None]
    number: Mapped[str] = mapped_column(String(100))
    kind: Mapped[str] = mapped_column(String(6))
    accounting_date: Mapped[date]
    reason: Mapped[str] = mapped_column(String(500))
    net: Mapped[Decimal] = mapped_column(VALUE)
    tax: Mapped[Decimal] = mapped_column(VALUE)
    balance_change: Mapped[Decimal] = mapped_column(VALUE)
    unapplied: Mapped[Decimal] = mapped_column(VALUE)
    __table_args__ = (
        UniqueConstraint("business_id", "id"),
        UniqueConstraint("business_id", "number"),
        UniqueConstraint("business_id", "reverses_id"),
        tenant_reference("sale_id", "sales_invoices"),
        tenant_reference("supplier_invoice_id", "supplier_invoices"),
        tenant_reference("adjustment_account_id", "accounts"),
        tenant_reference("tax_account_id", "accounts"),
        tenant_reference("journal_id", "journal_entries"),
        tenant_reference("reverses_id", "commercial_notes"),
        CheckConstraint("(sale_id IS NULL) <> (supplier_invoice_id IS NULL)", name="invoice"),
        CheckConstraint("kind IN ('credit','debit') AND net > 0 AND tax >= 0 AND unapplied >= 0 "
                        "AND abs(balance_change) + unapplied = net + tax", name="amounts"),
    )
