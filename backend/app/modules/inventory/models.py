"""Tenant-scoped inventory documents, immutable ledger and current projections."""
from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import CheckConstraint, Date, ForeignKey, ForeignKeyConstraint, Index, Integer, JSON, Numeric, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.model_registry import Entity

QUANTITY = Numeric(20, 6)
VALUE = Numeric(20, 2)


def tenant_reference(column, table):
    return ForeignKeyConstraint(
        [column, "business_id"], [f"{table}.id", f"{table}.business_id"]
    )


def batch_reference():
    return ForeignKeyConstraint(
        ["business_id", "product_id", "batch_id"],
        ["batches.business_id", "batches.product_id", "batches.id"],
    )


class TenantEntity(Entity):
    business_id: Mapped[UUID] = mapped_column(ForeignKey("businesses.id"))


class InventoryPolicy(Base):
    __tablename__ = "inventory_policies"
    business_id: Mapped[UUID] = mapped_column(ForeignKey("businesses.id"), primary_key=True)
    asset_account_id: Mapped[UUID]
    raw_material_account_id: Mapped[UUID | None]
    finished_goods_account_id: Mapped[UUID | None]
    opening_account_id: Mapped[UUID]
    adjustment_account_id: Mapped[UUID]
    allocation: Mapped[str] = mapped_column(String(4))
    __table_args__ = (
        tenant_reference("asset_account_id", "accounts"),
        tenant_reference("raw_material_account_id", "accounts"),
        tenant_reference("finished_goods_account_id", "accounts"),
        tenant_reference("opening_account_id", "accounts"),
        tenant_reference("adjustment_account_id", "accounts"),
        CheckConstraint("allocation IN ('FIFO', 'FEFO')", name="allocation"),
        CheckConstraint(
            "asset_account_id <> opening_account_id AND asset_account_id <> adjustment_account_id",
            name="distinct_asset",
        ),
    )


class Batch(TenantEntity, Base):
    __tablename__ = "batches"
    product_id: Mapped[UUID]
    code: Mapped[str] = mapped_column(String(80))
    received_date: Mapped[date] = mapped_column(Date)
    expiry_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(12))
    __table_args__ = (
        tenant_reference("product_id", "products"),
        UniqueConstraint("business_id", "product_id", "id"),
        UniqueConstraint("business_id", "product_id", "code"),
        CheckConstraint("status IN ('eligible','quarantined','rejected')", name="status"),
        CheckConstraint("expiry_date >= received_date", name="expiry"),
    )


class StockIdentity:
    product_id: Mapped[UUID]
    warehouse_id: Mapped[UUID]
    batch_id: Mapped[UUID | None]


class StockBalance(StockIdentity, TenantEntity, Base):
    __tablename__ = "stock_balances"
    on_hand: Mapped[Decimal] = mapped_column(QUANTITY, default=0)
    reserved: Mapped[Decimal] = mapped_column(QUANTITY, default=0)
    value: Mapped[Decimal] = mapped_column(VALUE, default=0)
    __table_args__ = (
        tenant_reference("product_id", "products"),
        tenant_reference("warehouse_id", "warehouses"),
        batch_reference(),
        UniqueConstraint("business_id", "product_id", "warehouse_id", "batch_id", postgresql_nulls_not_distinct=True),
        CheckConstraint("on_hand >= reserved AND reserved >= 0 AND value >= 0", name="nonnegative"),
        CheckConstraint("on_hand > 0 OR value = 0", name="depleted_value"),
    )


class InventoryTransaction(TenantEntity, Base):
    __tablename__ = "inventory_transactions"
    kind: Mapped[str] = mapped_column(String(24))
    reference: Mapped[str] = mapped_column(String(100))
    reason: Mapped[str] = mapped_column(String(500))
    accounting_date: Mapped[date] = mapped_column(Date)
    actor_id: Mapped[UUID]
    journal_id: Mapped[UUID | None]
    original_movement_id: Mapped[UUID | None]
    reverses_id: Mapped[UUID | None]
    __table_args__ = (
        UniqueConstraint("business_id", "id"),
        UniqueConstraint("business_id", "kind", "reference"),
        UniqueConstraint("business_id", "reverses_id"),
        tenant_reference("actor_id", "users"),
        tenant_reference("journal_id", "journal_entries"),
        tenant_reference("reverses_id", "inventory_transactions"),
        ForeignKeyConstraint(["business_id", "original_movement_id"],
                             ["inventory_movements.business_id", "inventory_movements.id"],
                             name="fk_inventory_original_movement", use_alter=True),
        Index("ix_inventory_transaction_date", "business_id", "accounting_date"),
    )


class InventoryMovement(StockIdentity, TenantEntity, Base):
    __tablename__ = "inventory_movements"
    transaction_id: Mapped[UUID]
    unit_id: Mapped[UUID]
    original_quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    value: Mapped[Decimal] = mapped_column(VALUE)
    __table_args__ = (
        ForeignKeyConstraint(["business_id", "transaction_id"],
                             ["inventory_transactions.business_id", "inventory_transactions.id"],
                             deferrable=True, initially="DEFERRED"),
        UniqueConstraint("business_id", "id"),
        tenant_reference("product_id", "products"),
        tenant_reference("warehouse_id", "warehouses"),
        tenant_reference("unit_id", "units"),
        batch_reference(),
        CheckConstraint("quantity <> 0 AND quantity * original_quantity > 0 AND quantity * value >= 0", name="signed_amounts"),
        Index("ix_inventory_movement_stock", "business_id", "product_id", "warehouse_id", "batch_id"),
        Index("ix_inventory_movement_transaction", "transaction_id"),
    )


class StockReservation(TenantEntity, Base):
    __tablename__ = "stock_reservations"
    reference: Mapped[str] = mapped_column(String(100))
    allocations: Mapped[list] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(12), default="active")
    __table_args__ = (
        UniqueConstraint("business_id", "id"),
        UniqueConstraint("business_id", "reference"),
        CheckConstraint("status IN ('active','released','consumed')", name="status"),
    )


class StockDocument:
    reference: Mapped[str] = mapped_column(String(100))
    reason: Mapped[str] = mapped_column(String(500))
    accounting_date: Mapped[date] = mapped_column(Date)
    transaction_id: Mapped[UUID | None]


class StockTransfer(StockDocument, TenantEntity, Base):
    __tablename__ = "stock_transfers"
    source_warehouse_id: Mapped[UUID]
    destination_warehouse_id: Mapped[UUID]
    lines: Mapped[list["StockTransferLine"]] = relationship(order_by="StockTransferLine.position", lazy="selectin")
    __table_args__ = (
        UniqueConstraint("business_id", "reference"),
        UniqueConstraint("business_id", "id"),
        tenant_reference("source_warehouse_id", "warehouses"),
        tenant_reference("destination_warehouse_id", "warehouses"),
        tenant_reference("transaction_id", "inventory_transactions"),
        CheckConstraint("source_warehouse_id <> destination_warehouse_id", name="distinct_warehouses"),
    )


class StockCount(StockDocument, TenantEntity, Base):
    __tablename__ = "stock_counts"
    warehouse_id: Mapped[UUID]
    lines: Mapped[list["StockCountLine"]] = relationship(order_by="StockCountLine.position", lazy="selectin")
    __table_args__ = (
        UniqueConstraint("business_id", "reference"),
        UniqueConstraint("business_id", "id"),
        tenant_reference("warehouse_id", "warehouses"),
        tenant_reference("transaction_id", "inventory_transactions"),
    )


class DocumentLine(TenantEntity):
    position: Mapped[int] = mapped_column(Integer)
    product_id: Mapped[UUID]
    batch_id: Mapped[UUID | None]


class StockTransferLine(DocumentLine, Base):
    __tablename__ = "stock_transfer_lines"
    transfer_id: Mapped[UUID]
    unit_id: Mapped[UUID]
    quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    __table_args__ = (
        tenant_reference("transfer_id", "stock_transfers"),
        tenant_reference("product_id", "products"),
        tenant_reference("unit_id", "units"),
        batch_reference(),
        UniqueConstraint("transfer_id", "position"),
        CheckConstraint("quantity > 0", name="positive_quantity"),
    )


class StockCountLine(DocumentLine, Base):
    __tablename__ = "stock_count_lines"
    count_id: Mapped[UUID]
    counted: Mapped[Decimal] = mapped_column(QUANTITY)
    expected_at_cutoff: Mapped[Decimal] = mapped_column(QUANTITY)
    expected_value: Mapped[Decimal] = mapped_column(VALUE)
    unit_cost: Mapped[Decimal | None] = mapped_column(QUANTITY)
    __table_args__ = (
        tenant_reference("count_id", "stock_counts"),
        tenant_reference("product_id", "products"),
        batch_reference(),
        UniqueConstraint("count_id", "position"),
        UniqueConstraint("count_id", "product_id", "batch_id", postgresql_nulls_not_distinct=True),
        CheckConstraint("counted >= 0 AND expected_at_cutoff >= 0 AND expected_value >= 0 AND (unit_cost IS NULL OR unit_cost >= 0)", name="amounts"),
    )


class AlertRule(StockIdentity, TenantEntity, Base):
    __tablename__ = "alert_rules"
    threshold: Mapped[Decimal] = mapped_column(QUANTITY)
    __table_args__ = (
        UniqueConstraint("business_id", "product_id", "warehouse_id"),
        tenant_reference("product_id", "products"),
        tenant_reference("warehouse_id", "warehouses"),
        CheckConstraint("batch_id IS NULL AND threshold >= 0", name="threshold"),
    )


class AlertEvent(TenantEntity, Base):
    __tablename__ = "alert_events"
    product_id: Mapped[UUID]
    warehouse_id: Mapped[UUID]
    available: Mapped[Decimal] = mapped_column(QUANTITY)
    threshold: Mapped[Decimal] = mapped_column(QUANTITY)
    active: Mapped[bool]
    __table_args__ = (
        tenant_reference("product_id", "products"),
        tenant_reference("warehouse_id", "warehouses"),
        Index("uq_active_inventory_alert", "business_id", "product_id", "warehouse_id",
              unique=True, postgresql_where=text("active")),
    )
