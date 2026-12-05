from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request
from sqlalchemy import func, select

from app.auth.dependencies import current_identity, require
from app.db.model_registry import Account
from app.db.session import get_db
from app.modules.inventory import models as m, schemas as s
from app.modules.inventory.reconciliation import reconcile
from app.modules.inventory.service import InventoryService, eligible, invalid, serialize
from app.modules.master_data.repository import lock_business

router = APIRouter(prefix="/inventory", tags=["Inventory"])
batch_router = APIRouter(prefix="/batches", tags=["Batches"])
account_router = APIRouter(prefix="/accounts", tags=["Accounts"])
Key = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)]
Filters = Annotated[s.Filters, Depends()]


def service(request: Request, identity=Depends(current_identity), db=Depends(get_db, scope="function")):
    return InventoryService(db, identity.user.business_id, identity.user.id, request.state.request_id)


Inventory = Annotated[InventoryService, Depends(service)]
Read = Depends(require("inventory:read"))
Create = Depends(require("inventory:create"))
Update = Depends(require("inventory:update"))
Post = Depends(require("inventory:post"))
Approve = Depends(require("inventory:approve"))


def wire(value):
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).isoformat()
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, dict):
        return {key: wire(item) for key, item in value.items()}
    if isinstance(value, list):
        return [wire(item) for item in value]
    return value


def view(row):
    data = serialize(row)
    if isinstance(row, m.StockTransfer):
        fields = ("product_id", "batch_id", "unit_id", "quantity")
    elif isinstance(row, m.StockCount):
        fields = ("product_id", "batch_id", "counted", "expected_at_cutoff", "expected_value", "unit_cost")
    else:
        return wire(data)
    data["lines"] = [{field: getattr(line, field) for field in fields} for line in row.lines]
    return wire(data)


def paginate(inv, statement, filters, convert):
    total = inv.db.scalar(select(func.count()).select_from(statement.order_by(None).subquery()))
    rows = inv.db.execute(statement.offset((filters.page - 1) * filters.page_size).limit(filters.page_size))
    return {"items": [convert(row) for row in rows], "total": total,
            "page": filters.page, "page_size": filters.page_size}


def named(inv, row):
    from app.modules.master_data.models import Product, Warehouse, Unit

    pairs = (("product_id", Product), ("warehouse_id", Warehouse), ("unit_id", Unit),
             ("destination_warehouse_id", Warehouse), ("source_warehouse_id", Warehouse))
    names = {column.replace("_id", "_name"): inv.db.get(model, UUID(str(row[column]))).name
             for column, model in pairs if row.get(column)}
    if row.get("batch_id") and "batch_code" not in row:
        names["batch_code"] = inv.db.get(m.Batch, UUID(str(row["batch_id"]))).code
    return {**row, **names}


def movement_view(inv, row, event):
    return named(inv, {**view(row), "transaction": view(event)})


def posted_event(inv, event):
    value = inv.db.scalar(select(func.coalesce(func.sum(m.InventoryMovement.value), 0)).where(
        m.InventoryMovement.business_id == inv.business_id, m.InventoryMovement.transaction_id == event.id,
    ))
    return {**view(event), "value": wire(value), "currency": inv.settings.currency}


def scoped(inv, model, filters, statement=None):
    query = statement if statement is not None else select(model)
    clauses = [model.business_id == inv.business_id]
    for name in ("product_id", "warehouse_id", "batch_id"):
        value = getattr(filters, name)
        if value is not None:
            if not hasattr(model, name):
                invalid(f"Unsupported filter: {name}")
            clauses.append(getattr(model, name) == value)
    return query.where(*clauses)


@router.get("/balances", dependencies=[Read])
def balances(inv: Inventory, filters: Filters):
    statement = scoped(inv, m.StockBalance, filters, select(m.StockBalance, m.Batch)
                       .outerjoin(m.Batch, m.StockBalance.batch_id == m.Batch.id))
    today = inv.today

    def present(result):
        row, batch = result
        usable = eligible(batch, today)
        return named(inv, wire({**serialize(row), "available": row.on_hand - row.reserved if usable else Decimal(0),
                     "batch_code": batch.code if batch else None,
                     "batch_status": ("expired" if batch and batch.status == "eligible" and not usable
                                      else batch.status if batch else None),
                     "expiry_date": batch.expiry_date if batch else None}))

    return paginate(inv, statement.order_by(m.StockBalance.product_id, m.StockBalance.warehouse_id,
                                            m.StockBalance.id), filters, present)


def transactions(inv, filters, *, kind=None, from_date=None, through_date=None):
    movement = m.InventoryMovement
    event = m.InventoryTransaction
    statement = scoped(inv, movement, filters, select(movement, event)
                       .join(event, movement.transaction_id == event.id))
    if kind == "adjustment":
        statement = statement.where(event.kind.in_(("stock_in", "stock_out", "increase", "decrease", "damage",
                                                    "supplier_return", "customer_return")))
    elif kind:
        statement = statement.where(event.kind == kind)
    if from_date:
        statement = statement.where(event.accounting_date >= from_date)
    if through_date:
        statement = statement.where(event.accounting_date <= through_date)
    return statement


@router.get("/movements", dependencies=[Read])
def movements(inv: Inventory, filters: Filters, kind: str | None = None,
              from_date: date | None = None, through_date: date | None = None):
    if from_date and through_date and from_date > through_date:
        invalid("The end date must be on or after the start date")
    statement = transactions(inv, filters, kind=kind, from_date=from_date, through_date=through_date)
    return paginate(inv, statement.order_by(m.InventoryTransaction.accounting_date.desc(),
                                            m.InventoryMovement.created_at.desc(), m.InventoryMovement.id),
                    filters, lambda row: movement_view(inv, row[0], row[1]))


@router.get("/movements/{record_id}", dependencies=[Read])
def movement(inv: Inventory, record_id: UUID):
    row = inv.record(m.InventoryMovement, record_id)
    return movement_view(inv, row, inv.record(m.InventoryTransaction, row.transaction_id))


@router.get("/valuation", dependencies=[Read])
def valuation(inv: Inventory, filters: Filters, as_of: date | None = None,
              from_date: date | None = None):
    end = as_of or inv.today
    if end > inv.today or (from_date and from_date > end):
        invalid("Select a valid inventory period ending today or earlier")
    movement = m.InventoryMovement
    event = m.InventoryTransaction
    identity = (movement.product_id, movement.warehouse_id, movement.batch_id)
    quantity = func.sum(movement.quantity)
    value = func.sum(movement.value)
    opening_qty = quantity.filter(event.accounting_date < from_date) if from_date else None
    opening_value = value.filter(event.accounting_date < from_date) if from_date else None
    statement = transactions(inv, filters, through_date=end).with_only_columns(
        *identity, func.coalesce(opening_qty, 0).label("opening_quantity"),
        func.coalesce(opening_value, 0).label("opening_value"),
        quantity.label("closing_quantity"), value.label("closing_value"),
    ).group_by(*identity)
    result = paginate(inv, statement.order_by(*identity), filters, lambda row: named(inv, wire(dict(row._mapping))))
    totals = inv.db.execute(select(func.coalesce(func.sum(statement.subquery().c.closing_value), 0))).scalar_one()
    return {**result, "as_of": end, "from_date": from_date, "total_value": wire(totals),
            "currency": inv.settings.currency}


@router.post("/openings", status_code=201, dependencies=[Post])
def opening(payload: s.Opening, inv: Inventory, key: Key):
    event = inv.execute("inventory.opening", key, payload, m.InventoryTransaction, lambda: inv.opening(payload))
    return posted_event(inv, event)


@router.post("/adjustments", status_code=201, dependencies=[Post])
def adjustment(payload: s.Adjustment, inv: Inventory, key: Key):
    event = inv.execute("inventory.adjustment", key, payload, m.InventoryTransaction, lambda: inv.adjust(payload))
    return posted_event(inv, event)


@router.post("/transactions/{record_id}/reverse", dependencies=[Depends(require("inventory:reverse"))])
def reverse(record_id: UUID, payload: s.Document, inv: Inventory, key: Key):
    return view(inv.execute(f"inventory.reverse.{record_id}", key, payload, m.InventoryTransaction,
                            lambda: inv.reverse(record_id, payload)))


def collection(inv, model, filters):
    statement = scoped(inv, model, filters).order_by(model.created_at.desc(), model.id)
    return paginate(inv, statement, filters, lambda row: named(inv, view(row[0])))


@router.get("/reservations", dependencies=[Read])
def reservations(inv: Inventory, filters: Filters):
    return collection(inv, m.StockReservation, filters)


@router.get("/reservations/{record_id}", dependencies=[Read])
def reservation(inv: Inventory, record_id: UUID):
    return view(inv.record(m.StockReservation, record_id))


@router.post("/reservations", status_code=201, dependencies=[Create])
def reserve(payload: s.Reservation, inv: Inventory, key: Key):
    return view(inv.execute("inventory.reserve", key, payload, m.StockReservation, lambda: inv.reserve(payload)))


@router.post("/reservations/{record_id}/release", dependencies=[Update])
def release(record_id: UUID, inv: Inventory, key: Key):
    return view(inv.execute(f"inventory.release.{record_id}", key, None, m.StockReservation,
                            lambda: inv.release(record_id)))


@router.get("/transfers", dependencies=[Read])
def transfers(inv: Inventory, filters: Filters):
    return collection(inv, m.StockTransfer, filters)


@router.get("/transfers/{record_id}", dependencies=[Read])
def transfer(inv: Inventory, record_id: UUID):
    data = named(inv, view(inv.record(m.StockTransfer, record_id)))
    data["lines"] = [named(inv, line) for line in data["lines"]]
    return data


@router.post("/transfers", status_code=201, dependencies=[Create])
def draft_transfer(payload: s.Transfer, inv: Inventory, key: Key):
    return view(inv.execute("inventory.transfer.create", key, payload, m.StockTransfer, lambda: inv.transfer(payload)))


@router.post("/transfers/{record_id}/post", dependencies=[Post])
def post_transfer(record_id: UUID, inv: Inventory, key: Key, payload: s.PostDate | None = None):
    return view(inv.execute(f"inventory.transfer.post.{record_id}", key, payload, m.StockTransfer,
                            lambda: inv.post_transfer(record_id, payload.accounting_date if payload else None)))


@router.get("/counts", dependencies=[Read])
def counts(inv: Inventory, filters: Filters):
    return collection(inv, m.StockCount, filters)


@router.get("/counts/{record_id}", dependencies=[Read])
def count(inv: Inventory, record_id: UUID):
    data = named(inv, view(inv.record(m.StockCount, record_id)))
    data["lines"] = [named(inv, line) for line in data["lines"]]
    return data


@router.post("/counts", status_code=201, dependencies=[Create])
def draft_count(payload: s.Count, inv: Inventory, key: Key):
    return view(inv.execute("inventory.count.create", key, payload, m.StockCount, lambda: inv.count(payload)))


@router.post("/counts/{record_id}/finalize", dependencies=[Post, Approve])
def finalize_count(record_id: UUID, inv: Inventory, key: Key, payload: s.PostDate | None = None):
    return view(inv.execute(f"inventory.count.finalize.{record_id}", key, payload, m.StockCount,
                            lambda: inv.finalize_count(record_id, payload.accounting_date if payload else None)))


def batch_view(inv, row):
    status = "expired" if row.status == "eligible" and not eligible(row, inv.today) else row.status
    return named(inv, {**view(row), "effective_status": status})


@batch_router.get("", dependencies=[Depends(require("batches:read"))])
def batches(inv: Inventory, filters: Filters, q: str = Query("", max_length=80)):
    statement = scoped(inv, m.Batch, filters).where(m.Batch.code.icontains(q, autoescape=True))
    return paginate(inv, statement.order_by(m.Batch.code, m.Batch.id), filters, lambda row: batch_view(inv, row[0]))


@batch_router.get("/{record_id}", dependencies=[Depends(require("batches:read"))])
def batch(inv: Inventory, record_id: UUID):
    return batch_view(inv, inv.record(m.Batch, record_id))


@batch_router.post("", status_code=201, dependencies=[Depends(require("batches:create"))])
def create_batch(payload: s.BatchCreate, inv: Inventory, key: Key):
    def apply():
        from app.modules.manufacturing.models import ProductionOutput

        inv.product(payload.product_id)
        if inv.db.scalar(select(ProductionOutput.id).join(m.Batch, m.Batch.id == ProductionOutput.batch_id).where(
            ProductionOutput.business_id == inv.business_id, m.Batch.code == payload.code,
        ).limit(1)):
            invalid("Batch code is reserved for a finished production batch")
        if payload.received_date > inv.today or (payload.expiry_date and payload.expiry_date < payload.received_date):
            invalid("Batch receipt and expiry dates are invalid")
        row = m.Batch(business_id=inv.business_id, **payload.model_dump())
        inv.db.add(row)
        return row

    return view(inv.execute("inventory.batch.create", key, payload, m.Batch, apply))


@batch_router.patch("/{record_id}", dependencies=[Depends(require("batches:update"))])
def update_batch(record_id: UUID, payload: s.BatchUpdate, inv: Inventory, key: Key):
    def apply():
        from app.modules.manufacturing.models import ProductionOutput

        row = inv.record(m.Batch, record_id)
        if inv.db.scalar(select(ProductionOutput.id).filter_by(business_id=inv.business_id, batch_id=row.id)):
            invalid("Manage production batch disposition through manufacturing quality checks")
        row.status = payload.status
        inv.db.flush()
        for warehouse_id in inv.db.scalars(select(m.StockBalance.warehouse_id).filter_by(
            business_id=inv.business_id, batch_id=row.id,
        )):
            inv.refresh_alert(row.product_id, warehouse_id)
        return row

    return view(inv.execute(f"inventory.batch.status.{record_id}", key, payload, m.Batch, apply))


@router.get("/policy", dependencies=[Read])
def policy(inv: Inventory):
    row = inv.policy
    return {**(view(row) if row else {"allocation": "FEFO"}), "negative_stock": "reject",
            "valuation": "moving_weighted_average"}


@router.put("/policy", dependencies=[Depends(require("settings:update")), Depends(require("accounting:post"))])
def configure(payload: s.Policy, inv: Inventory):
    return view(inv.configure(payload))


@account_router.post("", status_code=201, dependencies=[Depends(require("chart_of_accounts:create"))])
def create_account(payload: s.AccountCreate, inv: Inventory, key: Key):
    def apply():
        row = Account(business_id=inv.business_id, **payload.model_dump())
        inv.db.add(row)
        return row

    return view(inv.execute("inventory.account.create", key, payload, Account, apply))


@router.get("/alerts", dependencies=[Read])
def alerts(inv: Inventory, filters: Filters, history: bool = False):
    model = m.AlertEvent
    if history:
        return collection(inv, model, filters)
    from app.modules.inventory.alerts import candidates

    statement = candidates(inv, filters.product_id, filters.warehouse_id)
    return paginate(inv, statement, filters, lambda row: named(inv, wire(dict(row._mapping))))


@router.put("/alert-rules", dependencies=[Update])
def alert_rule(payload: s.Rule, inv: Inventory):
    lock_business(inv.db, inv.business_id)
    inv.product(payload.product_id)
    inv.warehouse(payload.warehouse_id)
    row = inv.db.scalar(select(m.AlertRule).filter_by(
        business_id=inv.business_id, product_id=payload.product_id, warehouse_id=payload.warehouse_id,
    ))
    if row is None:
        row = m.AlertRule(business_id=inv.business_id, **payload.model_dump())
        inv.db.add(row)
    else:
        row.threshold = payload.threshold
    inv.db.flush()
    inv.refresh_alert(payload.product_id, payload.warehouse_id)
    inv.audit("alert.configure", row.id)
    return view(row)


@router.get("/reconciliation", dependencies=[Read])
def reconciliation(inv: Inventory):
    return wire({**reconcile(inv.db, inv.business_id, inv.policy), "currency": inv.settings.currency})
