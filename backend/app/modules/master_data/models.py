from datetime import datetime, date
from decimal import Decimal
from uuid import UUID, uuid4
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    LargeBinary,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, declared_attr
from app.db.base import Base
from app.db.model_registry import now


class Master:
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    business_id: Mapped[UUID] = mapped_column(index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now, onupdate=now
    )
    created_by: Mapped[UUID] = mapped_column()
    updated_by: Mapped[UUID] = mapped_column()
    version: Mapped[int] = mapped_column(Integer, default=1)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)

    @declared_attr.directive
    def __table_args__(cls):
        return master_constraints()


def master_constraints(*extra):
    return (
        UniqueConstraint("business_id", "id"),
        ForeignKeyConstraint(["business_id"], ["businesses.id"]),
        ForeignKeyConstraint(
            ["created_by", "business_id"], ["users.id", "users.business_id"]
        ),
        ForeignKeyConstraint(
            ["updated_by", "business_id"], ["users.id", "users.business_id"]
        ),
        CheckConstraint("version > 0", name="version_positive"),
        CheckConstraint("NOT archived OR NOT active", name="archive_inactive"),
        *extra,
    )


def ref(column, table, target="id"):
    return ForeignKeyConstraint(
        [column, "business_id"], [f"{table}.{target}", f"{table}.business_id"]
    )


class Named(Master):
    code: Mapped[str] = mapped_column(String(80))
    name: Mapped[str] = mapped_column(String(160))

    @declared_attr.directive
    def __table_args__(cls):
        return master_constraints(UniqueConstraint("business_id", "code"))


class Unit(Named, Base):
    __tablename__ = "units"
    fractional: Mapped[bool] = mapped_column(Boolean, default=False)
    precision: Mapped[int] = mapped_column(Integer, default=0)
    __table_args__ = master_constraints(
        UniqueConstraint("business_id", "code"),
        CheckConstraint(
            "precision BETWEEN 0 AND 6 AND (fractional OR precision=0)",
            name="quantity_precision",
        ),
    )


class Category(Named, Base):
    __tablename__ = "categories"
    parent_id: Mapped[UUID | None] = mapped_column(index=True)
    __table_args__ = master_constraints(
        UniqueConstraint("business_id", "code"),
        ref("parent_id", "categories"),
        CheckConstraint("parent_id IS NULL OR parent_id <> id", name="not_own_parent"),
    )


class Brand(Named, Base):
    __tablename__ = "brands"


class Manufacturer(Named, Base):
    __tablename__ = "manufacturers"


class Warehouse(Named, Base):
    __tablename__ = "warehouses"
    address: Mapped[str] = mapped_column(String(1000), default="")


class Product(Master, Base):
    __tablename__ = "products"
    sku: Mapped[str] = mapped_column(String(80))
    name: Mapped[str] = mapped_column(String(160), index=True)
    barcode: Mapped[str | None] = mapped_column(String(120))
    qr_code: Mapped[str | None] = mapped_column(String(250))
    category_id: Mapped[UUID | None] = mapped_column(index=True)
    brand_id: Mapped[UUID | None] = mapped_column(index=True)
    manufacturer_id: Mapped[UUID | None] = mapped_column(index=True)
    base_unit_id: Mapped[UUID] = mapped_column(index=True)
    classification: Mapped[str] = mapped_column(String(80), default="general_trading")
    kind: Mapped[str] = mapped_column(String(20), default="stock")
    description: Mapped[str] = mapped_column(String(4000), default="")
    purchase_price: Mapped[Decimal] = mapped_column(Numeric(20, 6), default=0)
    wholesale_price: Mapped[Decimal] = mapped_column(Numeric(20, 6), default=0)
    retail_price: Mapped[Decimal] = mapped_column(Numeric(20, 6), default=0)
    minimum_selling_price: Mapped[Decimal] = mapped_column(Numeric(20, 6), default=0)
    minimum_stock: Mapped[Decimal] = mapped_column(Numeric(20, 6), default=0)
    attributes: Mapped[dict] = mapped_column(JSON, default=dict)
    __table_args__ = master_constraints(
        UniqueConstraint("business_id", "sku"),
        UniqueConstraint("business_id", "barcode"),
        UniqueConstraint("business_id", "qr_code"),
        ref("category_id", "categories"),
        ref("brand_id", "brands"),
        ref("manufacturer_id", "manufacturers"),
        ref("base_unit_id", "units"),
        CheckConstraint(
            "kind IN ('stock','service','raw_material','finished_good')",
            name="product_kind",
        ),
        CheckConstraint(
            "purchase_price >= 0 AND wholesale_price >= 0 AND retail_price >= 0 AND minimum_selling_price >= 0 AND minimum_stock >= 0 AND purchase_price < 100000000000000 AND wholesale_price < 100000000000000 AND retail_price < 100000000000000 AND minimum_selling_price < 100000000000000 AND minimum_stock < 100000000000000",
            name="valid_prices",
        ),
    )


class ProductUnitConversion(Master, Base):
    __tablename__ = "product_unit_conversions"
    product_id: Mapped[UUID] = mapped_column(index=True)
    unit_id: Mapped[UUID] = mapped_column(index=True)
    factor: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    __table_args__ = master_constraints(
        ref("product_id", "products"),
        ref("unit_id", "units"),
        UniqueConstraint("business_id", "product_id", "unit_id"),
        CheckConstraint(
            "factor > 0 AND factor < 100000000000000", name="positive_factor"
        ),
    )


class Party(Named, Base):
    __tablename__ = "parties"
    tax_id: Mapped[str] = mapped_column(String(100), default="")


class PartyRole(Base):
    __tablename__ = "party_roles"
    business_id: Mapped[UUID] = mapped_column(primary_key=True)
    party_id: Mapped[UUID] = mapped_column(primary_key=True)
    role: Mapped[str] = mapped_column(String(20), primary_key=True)
    __table_args__ = (
        ref("party_id", "parties"),
        CheckConstraint("role IN ('customer','supplier','vendor')", name="party_role"),
    )


class Profile:
    business_id: Mapped[UUID] = mapped_column(primary_key=True)
    party_id: Mapped[UUID] = mapped_column(primary_key=True)
    credit_limit: Mapped[Decimal] = mapped_column(Numeric(20, 6), default=0)
    payment_terms_days: Mapped[int] = mapped_column(Integer, default=0)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)

    @declared_attr.directive
    def __table_args__(cls):
        return (
            ref("party_id", "parties"),
            CheckConstraint(
                "credit_limit >= 0 AND credit_limit < 100000000000000 AND payment_terms_days BETWEEN 0 AND 3650",
                name="valid_terms",
            ),
            CheckConstraint("NOT archived OR NOT active", name="archive_inactive"),
        )


class CustomerProfile(Profile, Base):
    __tablename__ = "customer_profiles"


class SupplierProfile(Profile, Base):
    __tablename__ = "supplier_profiles"


class VendorProfile(Profile, Base):
    __tablename__ = "vendor_profiles"


class PartyContact(Base):
    __tablename__ = "party_contacts"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    business_id: Mapped[UUID] = mapped_column()
    party_id: Mapped[UUID] = mapped_column(index=True)
    name: Mapped[str] = mapped_column(String(160))
    email: Mapped[str] = mapped_column(String(254), default="")
    phone: Mapped[str] = mapped_column(String(50), default="")
    __table_args__ = (ref("party_id", "parties"),)


class PartyAddress(Base):
    __tablename__ = "party_addresses"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    business_id: Mapped[UUID] = mapped_column()
    party_id: Mapped[UUID] = mapped_column(index=True)
    kind: Mapped[str] = mapped_column(String(20))
    address: Mapped[str] = mapped_column(String(1000))
    __table_args__ = (
        ref("party_id", "parties"),
        CheckConstraint("kind IN ('billing','shipping','office')", name="address_kind"),
    )


class ProductSupplier(Base):
    __tablename__ = "product_suppliers"
    business_id: Mapped[UUID] = mapped_column(primary_key=True)
    product_id: Mapped[UUID] = mapped_column(primary_key=True)
    party_id: Mapped[UUID] = mapped_column(primary_key=True)
    __table_args__ = (
        ref("product_id", "products"),
        ref("party_id", "supplier_profiles", "party_id"),
        Index("ix_product_suppliers_party", "business_id", "party_id"),
    )


class ProductImage(Master, Base):
    __tablename__ = "product_images"
    product_id: Mapped[UUID] = mapped_column(index=True)
    storage_key: Mapped[str] = mapped_column(String(100), unique=True)
    backend: Mapped[str] = mapped_column(String(20), default="database")
    content: Mapped[bytes | None] = mapped_column(LargeBinary)
    media_type: Mapped[str] = mapped_column(String(40))
    size: Mapped[int] = mapped_column(Integer)
    __table_args__ = master_constraints(
        ref("product_id", "products"),
        CheckConstraint("size > 0 AND size <= 5242880", name="image_size"),
    )


class MasterChange(Base):
    __tablename__ = "master_changes"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    business_id: Mapped[UUID] = mapped_column()
    resource: Mapped[str] = mapped_column(String(50))
    resource_id: Mapped[UUID] = mapped_column()
    actor_id: Mapped[UUID] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    action: Mapped[str] = mapped_column(String(30))
    changes: Mapped[dict] = mapped_column(JSON)
    __table_args__ = (
        ref("actor_id", "users"),
        Index(
            "ix_master_changes_resource",
            "business_id",
            "resource",
            "resource_id",
            "created_at",
        ),
    )


class OpeningBalanceDraft(Master, Base):
    __tablename__ = "opening_balance_drafts"
    party_id: Mapped[UUID] = mapped_column(index=True)
    role: Mapped[str] = mapped_column(String(20))
    reference: Mapped[str] = mapped_column(String(80))
    accounting_date: Mapped[date] = mapped_column(Date)
    amount: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    currency: Mapped[str] = mapped_column(String(3))
    account_id: Mapped[UUID | None] = mapped_column(index=True)
    offset_account_id: Mapped[UUID | None] = mapped_column(index=True)
    status: Mapped[str] = mapped_column(String(20), default="draft")
    journal_id: Mapped[UUID | None]
    sale_id: Mapped[UUID | None]
    supplier_invoice_id: Mapped[UUID | None]
    __table_args__ = master_constraints(
        ref("party_id", "parties"),
        ref("account_id", "accounts"),
        ref("offset_account_id", "accounts"),
        ForeignKeyConstraint(
            ["business_id", "party_id", "role"],
            ["party_roles.business_id", "party_roles.party_id", "party_roles.role"],
        ),
        UniqueConstraint("business_id", "party_id", "role", "reference"),
        ref("journal_id", "journal_entries"),
        ref("sale_id", "sales_invoices"),
        ref("supplier_invoice_id", "supplier_invoices"),
        CheckConstraint(
            "(status='draft' AND journal_id IS NULL AND sale_id IS NULL AND supplier_invoice_id IS NULL) OR "
            "(status='posted' AND journal_id IS NOT NULL AND "
            "((role='customer' AND sale_id IS NOT NULL AND supplier_invoice_id IS NULL) OR "
            "(role IN ('supplier','vendor') AND supplier_invoice_id IS NOT NULL AND sale_id IS NULL)))",
            name="posting_state",
        ),
        CheckConstraint(
            "amount > 0 AND amount < 100000000000000 AND amount=round(amount,2)",
            name="opening_amount",
        ),
        CheckConstraint(
            "account_id IS NULL OR offset_account_id IS NULL OR account_id <> offset_account_id",
            name="distinct_accounts",
        ),
    )
