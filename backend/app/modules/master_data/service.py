from dataclasses import dataclass
from decimal import Decimal
from fastapi import HTTPException
from pydantic import ValidationError
from fastapi.exceptions import RequestValidationError
from sqlalchemy import select, delete, func
from app.db.model_registry import Account, BusinessSettings, now
from app.modules.audit_logs.service import audit
from app.modules.master_data import models as m, schemas as s
from app.modules.master_data.repository import get_record, lock_business, list_records
from app.shared.errors import BusinessError


@dataclass(frozen=True)
class Resource:
    model: type
    payload: type
    permission: str
    role: str | None = None
    profile: type | None = None


RESOURCES = {
    "units": Resource(m.Unit, s.UnitInput, "products"),
    "categories": Resource(m.Category, s.CategoryInput, "categories"),
    "brands": Resource(m.Brand, s.NamedInput, "brands"),
    "manufacturers": Resource(m.Manufacturer, s.NamedInput, "brands"),
    "warehouses": Resource(m.Warehouse, s.WarehouseInput, "warehouses"),
    "products": Resource(m.Product, s.ProductInput, "products"),
    "product-unit-conversions": Resource(
        m.ProductUnitConversion, s.ConversionInput, "products"
    ),
    "customers": Resource(
        m.Party, s.PartyInput, "customers", "customer", m.CustomerProfile
    ),
    "suppliers": Resource(
        m.Party, s.PartyInput, "suppliers", "supplier", m.SupplierProfile
    ),
    "vendors": Resource(m.Party, s.PartyInput, "vendors", "vendor", m.VendorProfile),
    "opening-balance-drafts": Resource(
        m.OpeningBalanceDraft, s.OpeningInput, "accounting"
    ),
}
PROFILES = {
    "customer": m.CustomerProfile,
    "supplier": m.SupplierProfile,
    "vendor": m.VendorProfile,
}


def record_dict(row):
    return {col.name: getattr(row, col.name) for col in row.__table__.columns}


def view(db, spec, row):
    data = record_dict(row)
    if spec.role:
        profile = db.get(spec.profile, (row.business_id, row.id))
        if profile is None:
            raise HTTPException(404, "Party role not found")
        data.update(
            {
                k: getattr(profile, k)
                for k in ("active", "archived", "credit_limit", "payment_terms_days")
            }
        )
        data["party_id"] = row.id
        data["roles"] = list(
            db.scalars(
                select(m.PartyRole.role).where(
                    m.PartyRole.business_id == row.business_id,
                    m.PartyRole.party_id == row.id,
                )
            ).all()
        )
        data["contacts"] = [
            {k: getattr(r, k) for k in ("name", "email", "phone")}
            for r in db.scalars(
                select(m.PartyContact).where(m.PartyContact.party_id == row.id)
            )
        ]
        data["addresses"] = [
            {k: getattr(r, k) for k in ("kind", "address")}
            for r in db.scalars(
                select(m.PartyAddress).where(m.PartyAddress.party_id == row.id)
            )
        ]
    if spec.model is m.Product:
        data["supplier_ids"] = list(
            db.scalars(
                select(m.ProductSupplier.party_id).where(
                    m.ProductSupplier.product_id == row.id
                )
            )
        )
        data["current_stock"] = None
        data["stock_status"] = "Inventory records are introduced in Phase 3."
    return data


def detail(db, name, bid, record_id):
    spec = RESOURCES[name]
    return view(db, spec, get_record(db, spec.model, bid, record_id))


def listing(db, name, bid, query):
    spec = RESOURCES[name]
    rows, total = list_records(db, spec.model, bid, query, spec.profile)
    return dict(
        items=[view(db, spec, row) for row in rows],
        total=total,
        page=query.page,
        page_size=query.page_size,
    )


def active_ref(db, model, bid, uid):
    row = get_record(db, model, bid, uid)
    if not row.active or row.archived:
        raise BusinessError(
            "inactive_reference",
            "Referenced record must be active and not archived",
            422,
        )
    return row


def validate_references(db, spec, bid, data, row=None):
    if spec.model is m.Category and data["parent_id"]:
        parent = active_ref(db, m.Category, bid, data["parent_id"])
        visited = set()
        while parent:
            if parent.id in visited or (row and parent.id == row.id):
                raise BusinessError(
                    "category_cycle", "A category cannot be its own ancestor", 422
                )
            visited.add(parent.id)
            parent = (
                get_record(db, m.Category, bid, parent.parent_id)
                if parent.parent_id
                else None
            )
    if spec.model is m.Product:
        for key, model in [
            ("category_id", m.Category),
            ("brand_id", m.Brand),
            ("manufacturer_id", m.Manufacturer),
            ("base_unit_id", m.Unit),
        ]:
            if data[key]:
                # Historical references may remain on inactive products, but new/changed references must be active.
                if row is None or data[key] != getattr(row, key) or data["active"]:
                    active_ref(db, model, bid, data[key])
        if row and row.base_unit_id != data["base_unit_id"]:
            raise BusinessError(
                "base_unit_locked",
                "Base units are immutable. Create a new product to change quantity meaning.",
            )
        unit = get_record(db, m.Unit, bid, data["base_unit_id"])
        if data["minimum_stock"] != data["minimum_stock"].quantize(
            Decimal(1).scaleb(-unit.precision)
        ):
            raise BusinessError(
                "unit_precision",
                "Minimum stock must respect the base unit precision",
                422,
            )
        for uid in data["supplier_ids"]:
            active_ref(db, m.Party, bid, uid)
            profile = db.get(m.SupplierProfile, (bid, uid))
            if not profile or not profile.active or profile.archived:
                raise BusinessError(
                    "invalid_supplier",
                    "Choose an active supplier in this business",
                    422,
                )
    if spec.model is m.ProductUnitConversion:
        product = active_ref(db, m.Product, bid, data["product_id"])
        active_ref(db, m.Unit, bid, data["unit_id"])
        if product.base_unit_id == data["unit_id"]:
            raise BusinessError(
                "invalid_conversion",
                "Alternative unit must differ from the base unit",
                422,
            )
        if row and any(
            getattr(row, k) != data[k] for k in ("product_id", "unit_id", "factor")
        ):
            raise BusinessError(
                "conversion_locked",
                "Conversion meaning is immutable; archive it instead of changing historical quantities.",
            )
    if spec.model is m.OpeningBalanceDraft:
        active_ref(db, m.Party, bid, data["party_id"])
        profile = db.get(PROFILES[data["role"]], (bid, data["party_id"]))
        if not profile or not profile.active or profile.archived:
            raise BusinessError(
                "invalid_party_role", "Choose an active party role", 422
            )
        if db.get(BusinessSettings, bid).currency != data["currency"]:
            raise BusinessError(
                "currency_mismatch",
                "Opening draft must use the business base currency",
                422,
            )
        for key in ("account_id", "offset_account_id"):
            if data[key]:
                account = db.scalar(
                    select(Account).where(
                        Account.id == data[key],
                        Account.business_id == bid,
                        Account.active.is_(True),
                    )
                )
                if not account:
                    raise BusinessError(
                        "invalid_account",
                        "Choose an active account in this business",
                        422,
                    )
                if key == "account_id" and account.kind != (
                    "asset" if data["role"] == "customer" else "liability"
                ):
                    raise BusinessError(
                        "invalid_account_kind",
                        "Customer openings require an asset account; supplier/vendor openings require a liability account",
                        422,
                    )
        if data["account_id"] and data["account_id"] == data["offset_account_id"]:
            raise BusinessError(
                "invalid_accounts", "Opening and offset accounts must differ", 422
            )


def track(db, name, row, identity, action, before, after, request_id):
    from fastapi.encoders import jsonable_encoder

    # Keep material master changes separate from sanitized operational request logs.
    changes = {
        key: {
            "before": jsonable_encoder(before.get(key), custom_encoder={Decimal: str}),
            "after": jsonable_encoder(value, custom_encoder={Decimal: str}),
        }
        for key, value in after.items()
        if before.get(key) != value
    }
    db.add(
        m.MasterChange(
            business_id=row.business_id,
            resource=name,
            resource_id=row.id,
            actor_id=identity.user.id,
            action=action,
            changes=changes,
        )
    )
    audit(db, row.business_id, identity.user.id, f"{name}.{action}", row.id, request_id)


def guard_inventory_stock(db, model, bid, uid):
    from app.modules.inventory.models import StockBalance

    if model not in (m.Product, m.Warehouse):
        return
    column = StockBalance.product_id if model is m.Product else StockBalance.warehouse_id
    if db.scalar(select(StockBalance.id).where(
        StockBalance.business_id == bid, column == uid, StockBalance.on_hand > 0,
    ).limit(1)):
        raise BusinessError("stock_exists", "Move or reconcile remaining stock before deactivating this record")


def save(db, name, identity, payload, request_id=None, record_id=None):
    spec = RESOURCES[name]
    bid = identity.user.business_id
    lock_business(db, bid)
    row = get_record(db, spec.model, bid, record_id) if record_id else None
    before = view(db, spec, row) if row else {}
    if isinstance(row, m.OpeningBalanceDraft) and row.status == "posted":
        raise BusinessError("opening_posted", "Posted opening balances cannot be edited")
    if row and row.version != payload.version:
        raise BusinessError("version_conflict", "Record changed. Reload before saving.")
    if before.get("archived"):
        raise BusinessError(
            "record_archived", "Archived records cannot be edited or reactivated"
        )
    submitted = payload.model_dump(exclude_unset=True, exclude={"version"})
    merged = {key: before[key] for key in spec.payload.model_fields if key in before}
    merged.update(submitted)
    try:
        valid = spec.payload.model_validate(merged)
    except ValidationError as error:
        raise RequestValidationError(
            [{**e, "loc": ("body", *e["loc"])} for e in error.errors()]
        ) from None
    data = valid.model_dump()
    if isinstance(row, m.Product) and row.kind != data["kind"]:
        from app.modules.inventory.models import InventoryMovement, InventoryPolicy
        from app.modules.inventory.valuation import inventory_asset

        inventory = db.get(InventoryPolicy, bid)
        if (inventory and inventory_asset(inventory, row.kind) != inventory_asset(inventory, data["kind"])
                and db.scalar(select(InventoryMovement.id).filter_by(business_id=bid, product_id=row.id).limit(1))):
            raise BusinessError("stock_account_locked", "Product type cannot change the account of historical stock")
    if row and (data.get("active") is False or (data.get("kind") == "service" and getattr(row, "kind", None) != "service")):
        guard_inventory_stock(db, spec.model, bid, row.id)
    validate_references(db, spec, bid, data, row)
    if spec.role:
        row = save_party(db, spec, identity, data, row, submitted)
    else:
        suppliers = data.pop("supplier_ids", None)
        if row is None:
            row = spec.model(
                business_id=bid,
                created_by=identity.user.id,
                updated_by=identity.user.id,
                **data,
            )
            db.add(row)
        else:
            if spec.model is m.Unit and (
                row.fractional != data["fractional"]
                or row.precision != data["precision"]
            ):
                if db.scalar(
                    select(m.Product.id)
                    .where(m.Product.base_unit_id == row.id)
                    .limit(1)
                ) or db.scalar(
                    select(m.ProductUnitConversion.id)
                    .where(m.ProductUnitConversion.unit_id == row.id)
                    .limit(1)
                ):
                    raise BusinessError(
                        "unit_in_use", "Unit precision is locked while referenced"
                    )
            for key, value in data.items():
                setattr(row, key, value)
            row.version += 1
            row.updated_by = identity.user.id
            row.updated_at = now()
        db.flush()
        if suppliers is not None:
            db.execute(
                delete(m.ProductSupplier).where(m.ProductSupplier.product_id == row.id)
            )
            db.add_all(
                m.ProductSupplier(business_id=bid, product_id=row.id, party_id=uid)
                for uid in set(suppliers)
            )
    db.flush()
    after = view(db, spec, row)
    track(
        db,
        name,
        row,
        identity,
        "update" if record_id else "create",
        before,
        after,
        request_id,
    )
    db.flush()
    return after


def save_party(db, spec, identity, data, row, submitted):
    bid = identity.user.business_id
    adding_role = row is None and data["party_id"] is not None
    if adding_role:
        row = active_ref(db, m.Party, bid, data["party_id"])
        # Attaching a new role must not edit shared identity through a weaker role permission.
        if any(
            k in submitted for k in ("code", "name", "tax_id", "contacts", "addresses")
        ):
            raise BusinessError(
                "shared_identity",
                "Attach a role using party_id and terms only; edit the existing party to change its identity",
                422,
            )
        if db.get(spec.profile, (bid, row.id)):
            raise BusinessError(
                "duplicate_party_role", "This party already has that role"
            )
    if row is None:
        row = m.Party(
            business_id=bid,
            created_by=identity.user.id,
            updated_by=identity.user.id,
            code=data["code"],
            name=data["name"],
            tax_id=data["tax_id"],
        )
        db.add(row)
        db.flush()
    else:
        if not adding_role:
            if data["party_id"] not in (None, row.id):
                raise BusinessError(
                    "identity_locked", "Party identity cannot be changed", 422
                )
            shared_fields = ("code", "name", "tax_id", "contacts", "addresses")
            if any(k in submitted for k in shared_fields):
                roles = db.scalars(
                    select(m.PartyRole.role).where(m.PartyRole.party_id == row.id)
                ).all()
                for role in roles:
                    permission = {
                        "customer": "customers",
                        "supplier": "suppliers",
                        "vendor": "vendors",
                    }[role] + ":update"
                    if permission not in identity.permissions:
                        raise HTTPException(
                            403,
                            "Updating shared identity requires update access to every assigned party role",
                        )
            for key in ("code", "name", "tax_id"):
                if key in submitted:
                    setattr(row, key, data[key])
        row.version += 1
        row.updated_by = identity.user.id
        row.updated_at = now()
    profile = db.get(spec.profile, (bid, row.id))
    if not profile:
        db.add(m.PartyRole(business_id=bid, party_id=row.id, role=spec.role))
        profile = spec.profile(business_id=bid, party_id=row.id)
        db.add(profile)
    for key in ("credit_limit", "payment_terms_days", "active"):
        setattr(profile, key, data[key])
    for key, model in [("contacts", m.PartyContact), ("addresses", m.PartyAddress)]:
        if not adding_role and key in submitted:
            db.execute(delete(model).where(model.party_id == row.id))
            db.add_all(
                model(business_id=bid, party_id=row.id, **entry) for entry in data[key]
            )
    return row


def archive(db, name, identity, record_id, version, request_id=None):
    spec = RESOURCES[name]
    bid = identity.user.business_id
    lock_business(db, bid)
    row = get_record(db, spec.model, bid, record_id)
    before = view(db, spec, row)
    if isinstance(row, m.OpeningBalanceDraft) and row.status == "posted":
        raise BusinessError("opening_posted", "Posted opening balances cannot be archived")
    if row.version != version:
        raise BusinessError(
            "version_conflict", "Record changed. Reload before archiving."
        )
    guard_inventory_stock(db, spec.model, bid, row.id)
    if before["archived"]:
        return before
    references = []
    if spec.model is m.Unit:
        references = [
            (m.Product, m.Product.base_unit_id),
            (m.ProductUnitConversion, m.ProductUnitConversion.unit_id),
        ]
    elif spec.model is m.Category:
        references = [
            (m.Product, m.Product.category_id),
            (m.Category, m.Category.parent_id),
        ]
    elif spec.model is m.Brand:
        references = [(m.Product, m.Product.brand_id)]
    elif spec.model is m.Manufacturer:
        references = [(m.Product, m.Product.manufacturer_id)]
    for model, column in references:
        if db.scalar(
            select(model.id).where(column == row.id, model.archived.is_(False)).limit(1)
        ):
            raise BusinessError(
                "record_in_use",
                "Archive dependent records or remove their association first",
            )
    if spec.role == "supplier" and db.scalar(
        select(m.ProductSupplier.product_id)
        .join(m.Product, m.Product.id == m.ProductSupplier.product_id)
        .where(m.ProductSupplier.party_id == row.id, m.Product.archived.is_(False))
        .limit(1)
    ):
        raise BusinessError("record_in_use", "Supplier is associated with a product")
    if spec.role and db.scalar(
        select(m.OpeningBalanceDraft.id)
        .where(
            m.OpeningBalanceDraft.party_id == row.id,
            m.OpeningBalanceDraft.role == spec.role,
            m.OpeningBalanceDraft.status == "draft",
            m.OpeningBalanceDraft.archived.is_(False),
        )
        .limit(1)
    ):
        raise BusinessError(
            "record_in_use", "Archive pending opening balance drafts first"
        )
    target = db.get(spec.profile, (bid, row.id)) if spec.role else row
    target.archived = True
    target.active = False
    row.version += 1
    row.updated_by = identity.user.id
    row.updated_at = now()
    after = view(db, spec, row)
    track(db, name, row, identity, "archive", before, after, request_id)
    db.flush()
    return after


def party_access(db, identity, uid):
    row = get_record(db, m.Party, identity.user.business_id, uid)
    roles = list(
        db.scalars(select(m.PartyRole.role).where(m.PartyRole.party_id == uid))
    )
    visible = [
        role
        for role in roles
        if "accounting:read" in identity.permissions
        or {"customer": "customers", "supplier": "suppliers", "vendor": "vendors"}[role]
        + ":read"
        in identity.permissions
    ]
    if not visible:
        raise HTTPException(403, "Party access required")
    return row, visible


def party_summary(db, identity, uid):
    row, roles = party_access(db, identity, uid)
    totals = {}
    for role in roles:
        draft_total = db.scalar(
            select(func.coalesce(func.sum(m.OpeningBalanceDraft.amount), 0)).where(
                m.OpeningBalanceDraft.party_id == uid,
                m.OpeningBalanceDraft.role == role,
                m.OpeningBalanceDraft.status == "draft",
                m.OpeningBalanceDraft.archived.is_(False),
            )
        )
        totals[role] = {
            "opening_drafts": str(draft_total),
            "posted_balance": None,
            "status": "Pending openings are excluded from the posted party ledger.",
        }
    return {
        "party_id": row.id,
        "name": row.name,
        "currency": db.get(BusinessSettings, row.business_id).currency,
        "roles": totals,
    }
