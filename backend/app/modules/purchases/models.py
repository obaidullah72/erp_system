"""Purchase commitments, physical receipts, and matched supplier invoices."""
from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import CheckConstraint, text, ForeignKeyConstraint, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.modules.inventory.models import QUANTITY, VALUE, TenantEntity, batch_reference, tenant_reference


class PurchaseOrder(TenantEntity, Base):
    __tablename__ = "purchase_orders"
    reference: Mapped[str] = mapped_column(String(100))
    supplier_id: Mapped[UUID]
    warehouse_id: Mapped[UUID]
    status: Mapped[str] = mapped_column(String(12), default="draft")
    lines: Mapped[list["PurchaseOrderLine"]] = relationship(
        order_by="PurchaseOrderLine.position", cascade="all, delete-orphan",
    )
    __table_args__ = (
        UniqueConstraint("business_id", "id"),
        UniqueConstraint("business_id", "reference"),
        tenant_reference("supplier_id", "parties"),
        tenant_reference("warehouse_id", "warehouses"),
        CheckConstraint("status IN ('draft', 'approved')", name="status"),
    )


class PurchaseOrderLine(TenantEntity, Base):
    __tablename__ = "purchase_order_lines"
    order_id: Mapped[UUID]
    position: Mapped[int] = mapped_column(Integer)
    product_id: Mapped[UUID]
    unit_id: Mapped[UUID]
    quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    base_quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    unit_cost: Mapped[Decimal] = mapped_column(QUANTITY)
    __table_args__ = (
        UniqueConstraint("business_id", "id"),
        UniqueConstraint("business_id", "order_id", "position"),
        tenant_reference("order_id", "purchase_orders"),
        tenant_reference("product_id", "products"),
        tenant_reference("unit_id", "units"),
        CheckConstraint("quantity > 0 AND base_quantity > 0 AND unit_cost >= 0", name="valid_amounts"),
    )


class GoodsReceipt(TenantEntity, Base):
    __tablename__ = "goods_receipts"
    order_id: Mapped[UUID]
    reference: Mapped[str] = mapped_column(String(100))
    accounting_date: Mapped[date]
    transaction_id: Mapped[UUID]
    landed_charge: Mapped[Decimal] = mapped_column(VALUE, default=0)
    freight_amount: Mapped[Decimal] = mapped_column(VALUE, default=0, server_default="0")
    freight_invoice_id: Mapped[UUID | None]
    freight_return_account_id: Mapped[UUID | None]
    clearing_account_id: Mapped[UUID]
    lines: Mapped[list["GoodsReceiptLine"]] = relationship(order_by="GoodsReceiptLine.position")
    __table_args__ = (
        UniqueConstraint("business_id", "id"),
        UniqueConstraint("business_id", "reference"),
        UniqueConstraint("business_id", "transaction_id"),
        tenant_reference("order_id", "purchase_orders"),
        tenant_reference("transaction_id", "inventory_transactions"),
        tenant_reference("clearing_account_id", "accounts"),
        tenant_reference("freight_invoice_id", "supplier_invoices"),
        tenant_reference("freight_return_account_id", "accounts"),
        CheckConstraint(
            "(freight_amount = 0 AND freight_invoice_id IS NULL AND freight_return_account_id IS NULL) OR "
            "(freight_amount > 0 AND freight_invoice_id IS NOT NULL AND freight_return_account_id IS NOT NULL)",
            name="freight_posting",
        ),
    )


class GoodsReceiptLine(TenantEntity, Base):
    __tablename__ = "goods_receipt_lines"
    receipt_id: Mapped[UUID]
    order_line_id: Mapped[UUID]
    movement_id: Mapped[UUID]
    position: Mapped[int] = mapped_column(Integer)
    product_id: Mapped[UUID]
    batch_id: Mapped[UUID | None]
    base_quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    value: Mapped[Decimal] = mapped_column(VALUE)
    external_freight: Mapped[Decimal] = mapped_column(VALUE, default=0, server_default="0")
    __table_args__ = (
        UniqueConstraint("business_id", "id"),
        UniqueConstraint("business_id", "movement_id"),
        UniqueConstraint("business_id", "receipt_id", "position"),
        tenant_reference("receipt_id", "goods_receipts"),
        tenant_reference("order_line_id", "purchase_order_lines"),
        tenant_reference("movement_id", "inventory_movements"),
        tenant_reference("product_id", "products"),
        batch_reference(),
        CheckConstraint("base_quantity > 0 AND value >= 0", name="valid_amounts"),
    )


class SupplierInvoice(TenantEntity, Base):
    __tablename__ = "supplier_invoices"
    supplier_id: Mapped[UUID]
    reference: Mapped[str] = mapped_column(String(100))
    accounting_date: Mapped[date]
    due_date: Mapped[date]
    total: Mapped[Decimal] = mapped_column(VALUE, default=0)
    source_kind: Mapped[str] = mapped_column(String(12), default="purchase", server_default=text("'purchase'"))
    posted: Mapped[bool] = mapped_column(default=False)
    discount: Mapped[Decimal] = mapped_column(VALUE, default=0)
    tax_rate: Mapped[Decimal] = mapped_column(QUANTITY, default=0)
    tax: Mapped[Decimal] = mapped_column(VALUE, default=0)
    tax_account_id: Mapped[UUID | None]
    variance_account_id: Mapped[UUID | None]
    journal_id: Mapped[UUID | None]
    payable_account_id: Mapped[UUID | None]
    lines: Mapped[list["SupplierInvoiceLine"]] = relationship(order_by="SupplierInvoiceLine.position")
    __table_args__ = (
        UniqueConstraint("business_id", "id"),
        UniqueConstraint("business_id", "supplier_id", "reference"),
        tenant_reference("supplier_id", "parties"),
        tenant_reference("journal_id", "journal_entries"),
        tenant_reference("tax_account_id", "accounts"),
        tenant_reference("variance_account_id", "accounts"),
        tenant_reference("payable_account_id", "accounts"),
        CheckConstraint("source_kind IN ('purchase','expense','opening','freight')", name="source_kind"),
        CheckConstraint("total >= 0 AND due_date >= accounting_date", name="valid_amounts"),
    )


class SupplierInvoiceLine(TenantEntity, Base):
    __tablename__ = "supplier_invoice_lines"
    invoice_id: Mapped[UUID]
    position: Mapped[int] = mapped_column(Integer)
    receipt_line_id: Mapped[UUID]
    base_quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    value: Mapped[Decimal | None] = mapped_column(VALUE)
    __table_args__ = (
        UniqueConstraint("business_id", "id"),
        UniqueConstraint("business_id", "invoice_id", "receipt_line_id"),
        tenant_reference("invoice_id", "supplier_invoices"),
        tenant_reference("receipt_line_id", "goods_receipt_lines"),
        CheckConstraint("base_quantity > 0 AND (value IS NULL OR value >= 0)", name="valid_amounts"),
    )


class ReceiptInvoiceMatch(TenantEntity, Base):
    __tablename__ = "receipt_invoice_matches"
    invoice_line_id: Mapped[UUID]
    receipt_line_id: Mapped[UUID]
    base_quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    value: Mapped[Decimal] = mapped_column(VALUE)
    __table_args__ = (
        UniqueConstraint("business_id", "invoice_line_id"),
        tenant_reference("invoice_line_id", "supplier_invoice_lines"),
        tenant_reference("receipt_line_id", "goods_receipt_lines"),
        CheckConstraint("base_quantity > 0 AND value >= 0", name="valid_amounts"),
    )


class PurchasePolicy(Base):
    __tablename__ = "purchase_policies"
    business_id: Mapped[UUID] = mapped_column(primary_key=True)
    clearing_account_id: Mapped[UUID]
    payable_account_id: Mapped[UUID]
    tax_account_id: Mapped[UUID | None]
    variance_account_id: Mapped[UUID | None]
    tax_rate: Mapped[Decimal] = mapped_column(QUANTITY, default=0)
    over_receipt_percent: Mapped[Decimal] = mapped_column(QUANTITY, default=0)
    __table_args__ = (
        tenant_reference("clearing_account_id", "accounts"),
        tenant_reference("payable_account_id", "accounts"),
        tenant_reference("tax_account_id", "accounts"),
        tenant_reference("variance_account_id", "accounts"),
        CheckConstraint("clearing_account_id <> payable_account_id", name="distinct_accounts"),
        ForeignKeyConstraint(["business_id"], ["businesses.id"]),
    )


class PurchaseReturn(TenantEntity, Base):
    __tablename__ = "purchase_returns"
    invoice_id: Mapped[UUID | None]
    receipt_id: Mapped[UUID | None]
    reference: Mapped[str] = mapped_column(String(100))
    accounting_date: Mapped[date]
    reason: Mapped[str] = mapped_column(String(500))
    total: Mapped[Decimal] = mapped_column(VALUE)
    journal_id: Mapped[UUID | None]
    reimbursement_payment_id: Mapped[UUID | None]
    reimbursement_journal_id: Mapped[UUID | None]
    reimbursed: Mapped[Decimal] = mapped_column(VALUE, default=0)
    lines: Mapped[list["PurchaseReturnLine"]] = relationship()
    __table_args__ = (
        UniqueConstraint("business_id", "id"),
        UniqueConstraint("business_id", "reference"),
        tenant_reference("invoice_id", "supplier_invoices"),
        tenant_reference("receipt_id", "goods_receipts"),
        CheckConstraint("(invoice_id IS NULL) <> (receipt_id IS NULL)", name="one_source"),
        tenant_reference("journal_id", "journal_entries"),
        tenant_reference("reimbursement_payment_id", "payments"),
        tenant_reference("reimbursement_journal_id", "journal_entries"),
        CheckConstraint("reimbursed >= 0 AND (reimbursed = 0 OR reimbursement_payment_id IS NOT NULL)", name="reimbursement"),
    )


class PurchaseReturnLine(TenantEntity, Base):
    __tablename__ = "purchase_return_lines"
    return_id: Mapped[UUID]
    invoice_line_id: Mapped[UUID | None]
    receipt_line_id: Mapped[UUID]
    transaction_id: Mapped[UUID]
    quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    stock_value: Mapped[Decimal] = mapped_column(VALUE)
    discount: Mapped[Decimal] = mapped_column(VALUE)
    tax: Mapped[Decimal] = mapped_column(VALUE)
    freight_expensed: Mapped[Decimal] = mapped_column(VALUE, default=0, server_default="0")
    __table_args__ = (
        UniqueConstraint("business_id", "return_id", "invoice_line_id"),
        tenant_reference("return_id", "purchase_returns"),
        tenant_reference("invoice_line_id", "supplier_invoice_lines"),
        tenant_reference("receipt_line_id", "goods_receipt_lines"),
        UniqueConstraint("business_id", "return_id", "receipt_line_id"),
        tenant_reference("transaction_id", "inventory_transactions"),
        CheckConstraint("quantity > 0 AND stock_value >= 0 AND discount >= 0 AND tax >= 0", name="amounts"),
    )
