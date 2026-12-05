"""Tenant-scoped production plans, execution documents and genealogy."""
from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.modules.inventory.models import QUANTITY, VALUE, TenantEntity, batch_reference, tenant_reference


class ManufacturingPolicy(Base):
    __tablename__ = "manufacturing_policies"
    business_id: Mapped[UUID] = mapped_column(ForeignKey("businesses.id"), primary_key=True)
    wip_account_id: Mapped[UUID]
    loss_account_id: Mapped[UUID]
    scrap_account_id: Mapped[UUID | None]
    __table_args__ = (tenant_reference("wip_account_id", "accounts"), tenant_reference("loss_account_id", "accounts"),
                      tenant_reference("scrap_account_id", "accounts"))


class BillOfMaterials(TenantEntity, Base):
    __tablename__ = "bills_of_materials"
    code: Mapped[str] = mapped_column(String(60))
    name: Mapped[str] = mapped_column(String(160))
    product_id: Mapped[UUID]
    __table_args__ = (
        UniqueConstraint("business_id", "id"),
        UniqueConstraint("business_id", "code"),
        tenant_reference("product_id", "products"),
    )


class BomVersion(TenantEntity, Base):
    __tablename__ = "bom_versions"
    bom_id: Mapped[UUID]
    version: Mapped[int]
    yield_quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    approved: Mapped[bool] = mapped_column(default=False)
    lines: Mapped[list["BomLine"]] = relationship(order_by="BomLine.position")
    __table_args__ = (
        UniqueConstraint("business_id", "id"),
        UniqueConstraint("business_id", "bom_id", "version"),
        tenant_reference("bom_id", "bills_of_materials"),
        CheckConstraint("yield_quantity > 0 AND version > 0", name="yield_and_version"),
    )


class BomLine(TenantEntity, Base):
    __tablename__ = "bom_lines"
    version_id: Mapped[UUID]
    position: Mapped[int]
    product_id: Mapped[UUID]
    unit_id: Mapped[UUID]
    quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    base_quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    __table_args__ = (
        UniqueConstraint("business_id", "version_id", "product_id"),
        tenant_reference("version_id", "bom_versions"),
        tenant_reference("product_id", "products"),
        tenant_reference("unit_id", "units"),
        CheckConstraint("quantity > 0 AND base_quantity > 0", name="quantity"),
    )


class ProductionSchedule(TenantEntity, Base):
    __tablename__ = "production_schedules"
    code: Mapped[str] = mapped_column(String(60))
    name: Mapped[str] = mapped_column(String(160))
    bom_version_id: Mapped[UUID]
    warehouse_id: Mapped[UUID]
    quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    timezone: Mapped[str] = mapped_column(String(80))
    starts_on: Mapped[date]
    ends_on: Mapped[date]
    weekdays: Mapped[list] = mapped_column(JSON)
    enabled: Mapped[bool] = mapped_column(default=True)
    actor_id: Mapped[UUID]
    generated_through: Mapped[date | None]
    exceptions: Mapped[list["ScheduleException"]] = relationship(cascade="all, delete-orphan", order_by="ScheduleException.day")
    __table_args__ = (
        UniqueConstraint("business_id", "id"),
        UniqueConstraint("business_id", "code"),
        tenant_reference("bom_version_id", "bom_versions"),
        tenant_reference("warehouse_id", "warehouses"),
        tenant_reference("actor_id", "users"),
        CheckConstraint("ends_on >= starts_on AND quantity > 0", name="range"),
    )


class ScheduleException(TenantEntity, Base):
    __tablename__ = "production_schedule_exceptions"
    schedule_id: Mapped[UUID]
    day: Mapped[date]
    action: Mapped[str] = mapped_column(String(8))
    __table_args__ = (
        UniqueConstraint("business_id", "schedule_id", "day"),
        tenant_reference("schedule_id", "production_schedules"),
        CheckConstraint("action IN ('skip','run')", name="action"),
    )


class ManufacturingOrder(TenantEntity, Base):
    __tablename__ = "manufacturing_orders"
    reference: Mapped[str] = mapped_column(String(100))
    bom_version_id: Mapped[UUID]
    product_id: Mapped[UUID]
    warehouse_id: Mapped[UUID]
    planned_date: Mapped[date]
    quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    status: Mapped[str] = mapped_column(String(12), default="draft")
    schedule_id: Mapped[UUID | None]
    occurrence_date: Mapped[date | None]
    wip_account_id: Mapped[UUID | None]
    loss_account_id: Mapped[UUID | None]
    scrap_account_id: Mapped[UUID | None]
    closed_on: Mapped[date | None]
    closing_loss: Mapped[Decimal] = mapped_column(VALUE, default=0)
    closing_journal_id: Mapped[UUID | None]
    closing_reason: Mapped[str | None] = mapped_column(String(500))
    materials: Mapped[list["OrderMaterial"]] = relationship(order_by="OrderMaterial.position")
    __table_args__ = (
        UniqueConstraint("business_id", "id"),
        UniqueConstraint("business_id", "reference"),
        UniqueConstraint("business_id", "schedule_id", "occurrence_date"),
        tenant_reference("bom_version_id", "bom_versions"),
        tenant_reference("product_id", "products"),
        tenant_reference("warehouse_id", "warehouses"),
        tenant_reference("schedule_id", "production_schedules"),
        tenant_reference("wip_account_id", "accounts"),
        tenant_reference("loss_account_id", "accounts"),
        tenant_reference("scrap_account_id", "accounts"),
        tenant_reference("closing_journal_id", "journal_entries"),
        CheckConstraint("quantity > 0 AND closing_loss >= 0 AND status IN ('draft','released','completed','cancelled')",
                        name="state"),
    )


class OrderMaterial(TenantEntity, Base):
    __tablename__ = "manufacturing_order_lines"
    order_id: Mapped[UUID]
    position: Mapped[int]
    product_id: Mapped[UUID]
    unit_id: Mapped[UUID]
    planned_quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    reservation_id: Mapped[UUID]
    planned_cost: Mapped[Decimal] = mapped_column(VALUE)
    __table_args__ = (
        UniqueConstraint("business_id", "id"),
        UniqueConstraint("business_id", "order_id", "product_id"),
        tenant_reference("order_id", "manufacturing_orders"),
        tenant_reference("product_id", "products"),
        tenant_reference("unit_id", "units"),
        tenant_reference("reservation_id", "stock_reservations"),
        CheckConstraint("planned_quantity > 0 AND planned_cost >= 0", name="amounts"),
    )


class MaterialConsumption(TenantEntity, Base):
    __tablename__ = "material_consumptions"
    order_id: Mapped[UUID]
    material_id: Mapped[UUID]
    transaction_id: Mapped[UUID]
    reference: Mapped[str] = mapped_column(String(100))
    accounting_date: Mapped[date]
    quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    cost: Mapped[Decimal] = mapped_column(VALUE)
    use: Mapped[str] = mapped_column(String(12))
    __table_args__ = (
        UniqueConstraint("business_id", "id"),
        UniqueConstraint("business_id", "order_id", "reference"),
        tenant_reference("order_id", "manufacturing_orders"),
        tenant_reference("material_id", "manufacturing_order_lines"),
        tenant_reference("transaction_id", "inventory_transactions"),
        CheckConstraint("quantity > 0 AND cost >= 0 AND use IN ('production','normal_waste','abnormal_loss')",
                        name="consumption"),
    )


class ProductionOutput(TenantEntity, Base):
    __tablename__ = "production_outputs"
    order_id: Mapped[UUID]
    product_id: Mapped[UUID]
    batch_id: Mapped[UUID]
    reference: Mapped[str] = mapped_column(String(100))
    produced_on: Mapped[date]
    quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    initial_kind: Mapped[str] = mapped_column(String(12))
    disposition: Mapped[str | None] = mapped_column(String(12))
    finalized_on: Mapped[date | None]
    cost: Mapped[Decimal] = mapped_column(VALUE, default=0)
    transaction_id: Mapped[UUID | None]
    journal_id: Mapped[UUID | None]
    __table_args__ = (
        UniqueConstraint("business_id", "id"),
        UniqueConstraint("business_id", "order_id", "reference"),
        UniqueConstraint("business_id", "batch_id"),
        tenant_reference("order_id", "manufacturing_orders"),
        tenant_reference("transaction_id", "inventory_transactions"),
        tenant_reference("journal_id", "journal_entries"),
        batch_reference(),
        CheckConstraint("quantity > 0 AND cost >= 0 AND initial_kind IN ('finished','rejected','rework','scrap')",
                        name="output"),
        CheckConstraint("disposition IN ('pass','quarantine','reject','rework','scrap')", name="disposition"),
    )


class QualityCheck(TenantEntity, Base):
    __tablename__ = "quality_checks"
    output_id: Mapped[UUID]
    accounting_date: Mapped[date]
    disposition: Mapped[str] = mapped_column(String(12))
    inspector_id: Mapped[UUID]
    checks: Mapped[list] = mapped_column(JSON)
    notes: Mapped[str] = mapped_column(String(500))
    __table_args__ = (
        tenant_reference("output_id", "production_outputs"),
        tenant_reference("inspector_id", "users"),
        CheckConstraint("disposition IN ('pass','quarantine','reject','rework','scrap')", name="disposition"),
    )


class ProductionCost(TenantEntity, Base):
    __tablename__ = "production_costs"
    order_id: Mapped[UUID]
    source_line_id: Mapped[UUID]
    journal_id: Mapped[UUID]
    reference: Mapped[str] = mapped_column(String(100))
    kind: Mapped[str] = mapped_column(String(10))
    accounting_date: Mapped[date]
    amount: Mapped[Decimal] = mapped_column(VALUE)
    __table_args__ = (
        UniqueConstraint("business_id", "order_id", "reference"),
        tenant_reference("order_id", "manufacturing_orders"),
        tenant_reference("source_line_id", "journal_entry_lines"),
        tenant_reference("journal_id", "journal_entries"),
        CheckConstraint("amount > 0 AND kind IN ('labor','overhead')", name="amounts"),
    )


class BatchGenealogy(TenantEntity, Base):
    __tablename__ = "batch_genealogy"
    output_id: Mapped[UUID]
    movement_id: Mapped[UUID]
    __table_args__ = (
        UniqueConstraint("business_id", "output_id", "movement_id"),
        tenant_reference("output_id", "production_outputs"),
        tenant_reference("movement_id", "inventory_movements"),
    )
