"""Sales documents and settlement records."""
from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.modules.inventory.models import QUANTITY, VALUE, TenantEntity, batch_reference, tenant_reference


class SalesPolicy(Base):
    __tablename__ = "sales_policies"
    business_id: Mapped[UUID] = mapped_column(ForeignKey("businesses.id"), primary_key=True)
    receivable_account_id: Mapped[UUID]
    revenue_account_id: Mapped[UUID]
    cost_account_id: Mapped[UUID]
    tax_account_id: Mapped[UUID | None]
    tax_rate: Mapped[Decimal] = mapped_column(QUANTITY)
    __table_args__ = (
        tenant_reference("receivable_account_id", "accounts"),
        tenant_reference("revenue_account_id", "accounts"),
        tenant_reference("cost_account_id", "accounts"),
        tenant_reference("tax_account_id", "accounts"),
        CheckConstraint("tax_rate BETWEEN 0 AND 100", name="valid_tax_rate"),
    )


class SalesInvoice(TenantEntity, Base):
    __tablename__ = "sales_invoices"
    reference: Mapped[str] = mapped_column(String(100))
    customer_id: Mapped[UUID | None]
    warehouse_id: Mapped[UUID | None]
    accounting_date: Mapped[date]
    due_date: Mapped[date]
    price_type: Mapped[str] = mapped_column(String(12))
    status: Mapped[str] = mapped_column(String(12), default="draft")
    subtotal: Mapped[Decimal] = mapped_column(VALUE)
    tax: Mapped[Decimal] = mapped_column(VALUE)
    total: Mapped[Decimal] = mapped_column(VALUE)
    cost: Mapped[Decimal] = mapped_column(VALUE, default=0)
    currency: Mapped[str] = mapped_column(String(3))
    customer_name: Mapped[str | None] = mapped_column(String(160))
    receivable_account_id: Mapped[UUID | None]
    transaction_id: Mapped[UUID | None]
    journal_id: Mapped[UUID | None]
    lines: Mapped[list["SalesInvoiceLine"]] = relationship(order_by="SalesInvoiceLine.position")
    __table_args__ = (
        UniqueConstraint("business_id", "id"),
        UniqueConstraint("business_id", "reference"),
        tenant_reference("customer_id", "parties"),
        tenant_reference("warehouse_id", "warehouses"),
        tenant_reference("receivable_account_id", "accounts"),
        tenant_reference("transaction_id", "inventory_transactions"),
        tenant_reference("journal_id", "journal_entries"),
        CheckConstraint("(price_type = 'opening' AND warehouse_id IS NULL AND customer_id IS NOT NULL) OR "
                        "(price_type IN ('retail','wholesale') AND warehouse_id IS NOT NULL)", name="source_location"),
        CheckConstraint("status IN ('draft','posted','reversed')", name="status"),
        CheckConstraint("subtotal >= 0 AND tax >= 0 AND total = subtotal + tax AND cost >= 0", name="amounts"),
        Index("ix_sales_invoice_customer", "business_id", "customer_id", "status"),
    )


class SalesInvoiceLine(TenantEntity, Base):
    __tablename__ = "sales_invoice_lines"
    invoice_id: Mapped[UUID]
    position: Mapped[int]
    product_id: Mapped[UUID]
    product_name: Mapped[str] = mapped_column(String(160))
    unit_id: Mapped[UUID]
    batch_id: Mapped[UUID | None]
    quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    base_quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    unit_price: Mapped[Decimal] = mapped_column(QUANTITY)
    discount: Mapped[Decimal] = mapped_column(VALUE)
    subtotal: Mapped[Decimal] = mapped_column(VALUE)
    tax_rate: Mapped[Decimal] = mapped_column(QUANTITY)
    tax: Mapped[Decimal] = mapped_column(VALUE)
    cost: Mapped[Decimal] = mapped_column(VALUE, default=0)
    __table_args__ = (
        UniqueConstraint("business_id", "id"),
        UniqueConstraint("business_id", "invoice_id", "position"),
        tenant_reference("invoice_id", "sales_invoices"),
        tenant_reference("product_id", "products"),
        tenant_reference("unit_id", "units"),
        batch_reference(),
        CheckConstraint("quantity > 0 AND base_quantity > 0 AND subtotal >= 0 AND tax >= 0 AND cost >= 0", name="amounts"),
    )


class SalesAllocation(TenantEntity, Base):
    __tablename__ = "sales_allocations"
    invoice_line_id: Mapped[UUID]
    movement_id: Mapped[UUID]
    __table_args__ = (
        UniqueConstraint("business_id", "id"),
        UniqueConstraint("business_id", "movement_id"),
        tenant_reference("invoice_line_id", "sales_invoice_lines"),
        tenant_reference("movement_id", "inventory_movements"),
    )


class PaymentMethod(TenantEntity, Base):
    __tablename__ = "payment_methods"
    name: Mapped[str] = mapped_column(String(80))
    account_id: Mapped[UUID]
    active: Mapped[bool] = mapped_column(default=True)
    __table_args__ = (
        UniqueConstraint("business_id", "id"),
        UniqueConstraint("business_id", "name"),
        tenant_reference("account_id", "accounts"),
    )


class Payment(TenantEntity, Base):
    __tablename__ = "payments"
    method_id: Mapped[UUID]
    journal_id: Mapped[UUID]
    accounting_date: Mapped[date]
    amount: Mapped[Decimal] = mapped_column(VALUE)
    reference: Mapped[str] = mapped_column(String(100))
    __table_args__ = (
        UniqueConstraint("business_id", "id"),
        tenant_reference("method_id", "payment_methods"),
        tenant_reference("journal_id", "journal_entries"),
        CheckConstraint("amount > 0", name="amount"),
    )


class PaymentAllocation(TenantEntity, Base):
    __tablename__ = "payment_allocations"
    payment_id: Mapped[UUID]
    sale_id: Mapped[UUID | None]
    supplier_invoice_id: Mapped[UUID | None]
    amount: Mapped[Decimal] = mapped_column(VALUE)
    __table_args__ = (
        UniqueConstraint("business_id", "payment_id"),
        tenant_reference("payment_id", "payments"),
        tenant_reference("sale_id", "sales_invoices"),
        tenant_reference("supplier_invoice_id", "supplier_invoices"),
        CheckConstraint("(sale_id IS NULL) <> (supplier_invoice_id IS NULL)", name="one_invoice"),
        CheckConstraint("amount > 0", name="amount"),
        Index("ix_payment_allocation_sale", "business_id", "sale_id"),
        Index("ix_payment_allocation_supplier", "business_id", "supplier_invoice_id"),
    )


class SalesReturn(TenantEntity, Base):
    __tablename__ = "sales_returns"
    invoice_id: Mapped[UUID]
    reference: Mapped[str] = mapped_column(String(100))
    accounting_date: Mapped[date]
    reason: Mapped[str] = mapped_column(String(500))
    cancellation: Mapped[bool] = mapped_column(default=False)
    journal_id: Mapped[UUID | None]
    refund_payment_id: Mapped[UUID | None]
    refund_journal_id: Mapped[UUID | None]
    refunded: Mapped[Decimal] = mapped_column(VALUE, default=0)
    subtotal: Mapped[Decimal] = mapped_column(VALUE, default=0)
    tax: Mapped[Decimal] = mapped_column(VALUE, default=0)
    lines: Mapped[list["SalesReturnLine"]] = relationship()
    __table_args__ = (
        UniqueConstraint("business_id", "id"),
        UniqueConstraint("business_id", "reference"),
        tenant_reference("invoice_id", "sales_invoices"),
        tenant_reference("journal_id", "journal_entries"),
        tenant_reference("refund_payment_id", "payments"),
        tenant_reference("refund_journal_id", "journal_entries"),
        CheckConstraint("refunded >= 0 AND (refunded = 0 OR refund_payment_id IS NOT NULL)", name="refund"),
        Index("ix_sales_return_invoice", "business_id", "invoice_id"),
    )


class SalesReturnLine(TenantEntity, Base):
    __tablename__ = "sales_return_lines"
    return_id: Mapped[UUID]
    allocation_id: Mapped[UUID]
    transaction_id: Mapped[UUID | None]
    disposition: Mapped[str] = mapped_column(String(12))
    quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    subtotal: Mapped[Decimal] = mapped_column(VALUE)
    tax: Mapped[Decimal] = mapped_column(VALUE)
    cost: Mapped[Decimal] = mapped_column(VALUE)
    __table_args__ = (
        UniqueConstraint("business_id", "return_id", "allocation_id"),
        tenant_reference("return_id", "sales_returns"),
        tenant_reference("allocation_id", "sales_allocations"),
        tenant_reference("transaction_id", "inventory_transactions"),
        CheckConstraint("quantity > 0 AND subtotal >= 0 AND tax >= 0 AND cost >= 0", name="amounts"),
        CheckConstraint("disposition IN ('resalable', 'damaged', 'quarantined')", name="disposition"),
    )
