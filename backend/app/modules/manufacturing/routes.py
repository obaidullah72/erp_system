from datetime import date, timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import select

from app.auth.dependencies import current_identity, require
from app.db.model_registry import Account, JournalEntry, JournalEntryLine
from app.modules.audit_logs.service import audit
from app.modules.batches.traceability import trace
from app.modules.inventory import models as stock
from app.modules.inventory.routes import Filters, Inventory, Key, named, paginate, view, wire
from app.modules.inventory.service import invalid
from app.modules.manufacturing import models as m, schemas as s
from app.modules.manufacturing.completion import amounts, complete, consume, inspect_output, record_cost, record_output
from app.modules.manufacturing.service import approve_version, availability, configure, create_bom, create_order, create_version, release_order
from app.modules.master_data.models import Product, Unit, Warehouse
from app.modules.master_data.repository import lock_business
from app.modules.production_planning.service import generate, occurrences, save_schedule

router = APIRouter(prefix="/manufacturing", tags=["Manufacturing"])
batches = APIRouter(prefix="/batches", tags=["Manufacturing"])
Planning = Depends(require("production_planning:read"))
Read = Depends(require("manufacturing:read"))
Configure = [Depends(require("settings:update")), Depends(require("accounting:post"))]


def scoped(inv, model):
    return select(model).where(model.business_id == inv.business_id)


def version_data(inv, row):
    bom = inv.record(m.BillOfMaterials, row.bom_id)
    return {**view(row), "name": f"{bom.code} · v{row.version}", "bom_code": bom.code, "product_id": bom.product_id,
            "lines": [named(inv, view(line)) for line in row.lines]}


def schedule_data(row):
    return {**view(row), "lines": [view(exception) for exception in row.exceptions]}


@router.get("/policy", dependencies=Configure)
def policy(inv: Inventory):
    row = inv.db.get(m.ManufacturingPolicy, inv.business_id)
    return view(row) if row else {}


@router.put("/policy", dependencies=Configure)
def set_policy(payload: s.PolicyInput, inv: Inventory):
    lock_business(inv.db, inv.business_id)
    row = configure(inv, payload)
    inv.db.flush()
    audit(inv.db, inv.business_id, inv.actor_id, "manufacturing.policy.configure", inv.business_id, inv.request_id)
    return view(row)


@router.get("/boms", dependencies=[Depends(require("bom:read"))])
def boms(inv: Inventory, filters: Filters, q: str = ""):
    query = scoped(inv, m.BillOfMaterials).where(m.BillOfMaterials.code.icontains(q, autoescape=True) |
                                                m.BillOfMaterials.name.icontains(q, autoescape=True))
    return paginate(inv, query.order_by(m.BillOfMaterials.code), filters, lambda row: named(inv, view(row[0])))


@router.get("/boms/{record_id}", dependencies=[Depends(require("bom:read"))])
def bom(record_id: UUID, inv: Inventory):
    row = inv.record(m.BillOfMaterials, record_id)
    versions = inv.db.scalars(scoped(inv, m.BomVersion).where(m.BomVersion.bom_id == row.id).order_by(m.BomVersion.version.desc()))
    return {**named(inv, view(row)), "versions": [version_data(inv, version) for version in versions]}


@router.post("/boms", status_code=201, dependencies=[Depends(require("bom:create"))])
def add_bom(payload: s.BomInput, inv: Inventory, key: Key):
    return view(inv.execute("manufacturing.bom.create", key, payload, m.BillOfMaterials, lambda: create_bom(inv, payload)))


@router.post("/boms/{record_id}/versions", status_code=201, dependencies=[Depends(require("bom:create"))])
def add_version(record_id: UUID, payload: s.BomVersionInput, inv: Inventory, key: Key):
    row = inv.execute(f"manufacturing.bom.version.{record_id}", key, payload, m.BomVersion,
                      lambda: create_version(inv, inv.record(m.BillOfMaterials, record_id), payload))
    return version_data(inv, row)


@router.get("/bom-versions", dependencies=[Planning])
def versions(inv: Inventory, filters: Filters, q: str = ""):
    query = scoped(inv, m.BomVersion).join(m.BillOfMaterials, m.BillOfMaterials.id == m.BomVersion.bom_id).where(
        m.BomVersion.approved.is_(True), m.BillOfMaterials.code.icontains(q, autoescape=True) |
        m.BillOfMaterials.name.icontains(q, autoescape=True),
    ).order_by(m.BillOfMaterials.code, m.BomVersion.version.desc())
    return paginate(inv, query, filters, lambda row: version_data(inv, row[0]))


@router.get("/bom-versions/{record_id}", dependencies=[Depends(require("bom:read"))])
def version(record_id: UUID, inv: Inventory):
    return version_data(inv, inv.record(m.BomVersion, record_id))


@router.post("/bom-versions/{record_id}/approve", dependencies=[Depends(require("bom:approve"))])
def approve(record_id: UUID, inv: Inventory, key: Key):
    row = inv.execute(f"manufacturing.bom.approve.{record_id}", key, None, m.BomVersion,
                      lambda: approve_version(inv, inv.record(m.BomVersion, record_id)))
    return version_data(inv, row)


@router.get("/schedules", dependencies=[Planning])
def schedules(inv: Inventory, filters: Filters):
    return paginate(inv, scoped(inv, m.ProductionSchedule).order_by(m.ProductionSchedule.code), filters,
                    lambda row: schedule_data(row[0]))


@router.get("/schedules/{record_id}", dependencies=[Planning])
def schedule(record_id: UUID, inv: Inventory):
    return schedule_data(inv.record(m.ProductionSchedule, record_id))


@router.post("/schedules", status_code=201, dependencies=[Depends(require("production_planning:create"))])
def create_schedule(payload: s.ScheduleInput, inv: Inventory, key: Key):
    return schedule_data(inv.execute("manufacturing.schedule.create", key, payload, m.ProductionSchedule,
                                     lambda: save_schedule(inv, payload)))


@router.patch("/schedules/{record_id}", dependencies=[Depends(require("production_planning:update"))])
def edit_schedule(record_id: UUID, payload: s.ScheduleInput, inv: Inventory, key: Key):
    return schedule_data(inv.execute(f"manufacturing.schedule.edit.{record_id}", key, payload, m.ProductionSchedule,
                                     lambda: save_schedule(inv, payload, inv.record(m.ProductionSchedule, record_id))))


@router.post("/schedules/{record_id}/generate", dependencies=[Depends(require("production_planning:create"))])
def generate_schedule(record_id: UUID, payload: s.GenerateInput, inv: Inventory, key: Key):
    def apply():
        row = inv.record(m.ProductionSchedule, record_id)
        generate(inv, row, payload.through)
        return row
    return schedule_data(inv.execute(f"manufacturing.schedule.generate.{record_id}", key, payload, m.ProductionSchedule, apply))


def order_data(inv, row, *, detail=False):
    data = named(inv, view(row))
    version = inv.record(m.BomVersion, row.bom_version_id)
    data["recipe"] = f"{inv.record(m.BillOfMaterials, version.bom_id).code} · v{version.version}"
    if detail:
        outputs = list(inv.db.scalars(
            scoped(inv, m.ProductionOutput).where(m.ProductionOutput.order_id == row.id)
            .order_by(m.ProductionOutput.created_at, m.ProductionOutput.id),
        ))
        data.update({
            "lines": [named(inv, wire(item)) for item in availability(inv, row)],
            "quality_history": [view(check) for check in inv.db.scalars(
                scoped(inv, m.QualityCheck).join(m.ProductionOutput, m.ProductionOutput.id == m.QualityCheck.output_id)
                .where(m.ProductionOutput.order_id == row.id).order_by(m.QualityCheck.created_at.desc(), m.QualityCheck.id),
            )],
            "outputs": [output_data(inv, output) for output in outputs],
            "output_quantities": wire({
                "planned_quantity": row.quantity,
                "remaining_planned_quantity": row.quantity - sum(output.quantity for output in outputs),
                "accepted_quantity": sum(output.quantity for output in outputs if output.finalized_on and output.disposition == "pass"),
                "rejected_quantity": sum(output.quantity for output in outputs if output.finalized_on and output.disposition != "pass"),
                "pending_quantity": sum(output.quantity for output in outputs if not output.finalized_on),
            }),
        })
        if row.status != "draft":
            data["costs"] = wire(amounts(inv, row))
    return data


@router.get("/orders", dependencies=[Planning])
def orders(inv: Inventory, filters: Filters, q: str = ""):
    query = scoped(inv, m.ManufacturingOrder).where(m.ManufacturingOrder.reference.icontains(q, autoescape=True))
    return paginate(inv, query.order_by(m.ManufacturingOrder.planned_date.desc(), m.ManufacturingOrder.id),
                    filters, lambda row: order_data(inv, row[0]))


@router.get("/orders/{record_id}", dependencies=[Planning])
def order(record_id: UUID, inv: Inventory):
    return order_data(inv, inv.record(m.ManufacturingOrder, record_id), detail=True)


@router.get("/orders/{record_id}/availability", dependencies=[Read])
def material_availability(record_id: UUID, inv: Inventory):
    return wire([named(inv, row) for row in availability(inv, inv.record(m.ManufacturingOrder, record_id))])


@router.post("/orders", status_code=201, dependencies=[Depends(require("production_planning:create"))])
def add_order(payload: s.OrderInput, inv: Inventory, key: Key):
    return order_data(inv, inv.execute("manufacturing.order.create", key, payload, m.ManufacturingOrder,
                                      lambda: create_order(inv, payload)))


@router.post("/orders/{record_id}/release", dependencies=[Depends(require("production_planning:approve"))])
def release(record_id: UUID, inv: Inventory, key: Key):
    row = inv.execute(f"manufacturing.order.release.{record_id}", key, None, m.ManufacturingOrder,
                      lambda: release_order(inv, inv.record(m.ManufacturingOrder, record_id)))
    return order_data(inv, row, detail=True)


@router.post("/orders/{record_id}/consume", status_code=201, dependencies=[Depends(require("manufacturing:post"))])
def issue(record_id: UUID, payload: s.ConsumptionInput, inv: Inventory, key: Key):
    return view(inv.execute(f"manufacturing.consume.{record_id}", key, payload, m.MaterialConsumption,
                            lambda: consume(inv, inv.record(m.ManufacturingOrder, record_id), payload)))


def output_data(inv, row):
    batch = inv.record(stock.Batch, row.batch_id)
    return {**named(inv, view(row)), "batch_code": batch.code, "name": batch.code, "expiry_date": batch.expiry_date,
            "batch_status": batch.status, "order_reference": inv.record(m.ManufacturingOrder, row.order_id).reference}


@router.post("/orders/{record_id}/record-output", status_code=201, dependencies=[Depends(require("manufacturing:create"))])
def create_output(record_id: UUID, payload: s.OutputInput, inv: Inventory, key: Key):
    row = inv.execute(f"manufacturing.output.{record_id}", key, payload, m.ProductionOutput,
                      lambda: record_output(inv, inv.record(m.ManufacturingOrder, record_id), payload))
    return output_data(inv, row)


@router.get("/orders/{record_id}/outputs", dependencies=[Read])
def order_outputs(record_id: UUID, inv: Inventory, filters: Filters, q: str = ""):
    query = scoped(inv, m.ProductionOutput).join(stock.Batch, stock.Batch.id == m.ProductionOutput.batch_id).where(
        m.ProductionOutput.order_id == record_id, stock.Batch.code.icontains(q, autoescape=True),
    ).order_by(m.ProductionOutput.created_at, m.ProductionOutput.id)
    return paginate(inv, query, filters, lambda row: output_data(inv, row[0]))


@router.post("/orders/{record_id}/quality-checks", status_code=201, dependencies=[Depends(require("quality_control:post"))])
def quality_check(record_id: UUID, payload: s.QualityInput, inv: Inventory, key: Key):
    return view(inv.execute(f"manufacturing.inspect.{record_id}", key, payload, m.QualityCheck,
                            lambda: inspect_output(inv, inv.record(m.ManufacturingOrder, record_id), payload)))


@router.post("/orders/{record_id}/costs", status_code=201, dependencies=[Depends(require("production_costing:post"))])
def add_cost(record_id: UUID, payload: s.CostInput, inv: Inventory, key: Key):
    return view(inv.execute(f"manufacturing.cost.{record_id}", key, payload, m.ProductionCost,
                            lambda: record_cost(inv, inv.record(m.ManufacturingOrder, record_id), payload)))


@router.get("/orders/{record_id}/costs", dependencies=[Depends(require("production_costing:read"))])
def costs(record_id: UUID, inv: Inventory):
    row = inv.record(m.ManufacturingOrder, record_id)
    return wire({
        **amounts(inv, row),
        "lines": [view(item) for item in inv.db.scalars(scoped(inv, m.ProductionCost).where(m.ProductionCost.order_id == row.id))],
    })


@router.post("/orders/{record_id}/complete")
def finalize(record_id: UUID, payload: s.CompleteInput, inv: Inventory, key: Key,
             identity=Depends(require("manufacturing:post"))):
    authorized = bool(payload.reason and "manufacturing:approve" in identity.permissions)
    row = inv.execute(f"manufacturing.complete.{record_id}", key, payload, m.ManufacturingOrder,
                      lambda: complete(inv, inv.record(m.ManufacturingOrder, record_id), payload, allow_variance=authorized))
    return order_data(inv, row, detail=True)


@router.get("/daily-summary", dependencies=[Planning])
def daily(inv: Inventory, day: date | None = None):
    date_value = day or inv.today
    return {
        "day": date_value,
        "orders": [order_data(inv, row) for row in inv.db.scalars(scoped(inv, m.ManufacturingOrder).where(
            m.ManufacturingOrder.planned_date == date_value,
        ).order_by(m.ManufacturingOrder.reference))],
        "outputs": [output_data(inv, row) for row in inv.db.scalars(scoped(inv, m.ProductionOutput).where(
            m.ProductionOutput.produced_on == date_value,
        ).order_by(m.ProductionOutput.created_at))],
        "consumption": [consumption_data(inv, row) for row in inv.db.scalars(scoped(inv, m.MaterialConsumption).where(
            m.MaterialConsumption.accounting_date == date_value,
        ).order_by(m.MaterialConsumption.created_at))],
    }


def consumption_data(inv, row):
    material = inv.record(m.OrderMaterial, row.material_id)
    order = inv.record(m.ManufacturingOrder, row.order_id)
    return named(inv, {**view(row), "product_id": material.product_id, "order_reference": order.reference})


@router.get("/calendar", dependencies=[Planning])
def calendar(inv: Inventory, starts_on: date | None = None, ends_on: date | None = None):
    start = starts_on or inv.today
    end = ends_on or start + timedelta(days=27)
    if not start <= end <= start + timedelta(days=92):
        invalid("Choose a calendar range of up to 93 days")
    rows = list(inv.db.scalars(scoped(inv, m.ManufacturingOrder).where(
        m.ManufacturingOrder.planned_date.between(start, end),
    ).order_by(m.ManufacturingOrder.planned_date, m.ManufacturingOrder.reference)))
    generated = {(row.schedule_id, row.occurrence_date) for row in rows}
    pending = [{"schedule_id": schedule.id, "name": schedule.name, "day": day}
               for schedule in inv.db.scalars(scoped(inv, m.ProductionSchedule).where(m.ProductionSchedule.enabled.is_(True)))
               for day in occurrences(schedule, start, end)
               if (not schedule.generated_through or day > schedule.generated_through) and (schedule.id, day) not in generated]
    return {"starts_on": start, "ends_on": end, "orders": [order_data(inv, row) for row in rows],
            "pending": sorted(pending, key=lambda row: row["day"])}


@router.get("/activity/{kind}", dependencies=[Read])
def activity(kind: Literal["consumption", "wastage", "outputs", "rejected", "rework", "quality", "labor", "overhead"],
             inv: Inventory, filters: Filters):
    if kind in {"consumption", "wastage"}:
        query = scoped(inv, m.MaterialConsumption)
        if kind == "wastage":
            query = query.where(m.MaterialConsumption.use != "production")
        return paginate(inv, query.order_by(m.MaterialConsumption.created_at.desc(), m.MaterialConsumption.id), filters,
                        lambda row: consumption_data(inv, row[0]))
    if kind == "quality":
        return paginate(inv, scoped(inv, m.QualityCheck).order_by(m.QualityCheck.created_at.desc(), m.QualityCheck.id),
                        filters, lambda row: view(row[0]))
    if kind in {"labor", "overhead"}:
        query = scoped(inv, m.ProductionCost).where(m.ProductionCost.kind == kind).order_by(m.ProductionCost.created_at.desc(), m.ProductionCost.id)
        return paginate(inv, query, filters, lambda row: view(row[0]))
    query = scoped(inv, m.ProductionOutput)
    if kind == "rejected":
        query = query.where(m.ProductionOutput.disposition.in_(["reject", "scrap"]))
    if kind == "rework":
        query = query.where(m.ProductionOutput.disposition.in_(["rework", "quarantine"]) |
                            ((m.ProductionOutput.initial_kind == "rework") & m.ProductionOutput.disposition.is_(None)))
    return paginate(inv, query.order_by(m.ProductionOutput.created_at.desc(), m.ProductionOutput.id), filters,
                    lambda row: output_data(inv, row[0]))


@router.get("/production-costs", dependencies=[Depends(require("production_costing:read"))])
def cost_report(inv: Inventory, filters: Filters):
    query = scoped(inv, m.ManufacturingOrder).where(m.ManufacturingOrder.status != "draft").order_by(
        m.ManufacturingOrder.planned_date.desc(), m.ManufacturingOrder.id,
    )
    return paginate(inv, query, filters, lambda row: {**order_data(inv, row[0]), **wire(amounts(inv, row[0]))})


@batches.get("/{record_id}/traceability", dependencies=[Depends(require("batches:read"))])
def traceability(record_id: UUID, inv: Inventory):
    return wire(trace(inv, inv.record(stock.Batch, record_id)))


def option_permission(identity=Depends(current_identity)):
    from fastapi import HTTPException

    if not identity.permissions.intersection({"bom:read", "production_planning:read", "manufacturing:read"}):
        raise HTTPException(403, "Permission denied")
    return identity


@router.get("/options/{kind}", dependencies=[Depends(option_permission)])
def options(kind: Literal["finished", "material", "unit", "warehouse"], inv: Inventory, filters: Filters, q: str = ""):
    model = {"finished": Product, "material": Product, "unit": Unit, "warehouse": Warehouse}[kind]
    query = scoped(inv, model).where(model.active.is_(True), model.archived.is_(False), model.name.icontains(q, autoescape=True))
    if kind == "finished":
        query = query.where(Product.kind == "finished_good")
    if kind == "material":
        query = query.where(Product.kind != "service")
    return paginate(inv, query.order_by(model.name, model.id), filters, lambda row: {"id": row[0].id, "name": row[0].name})


@router.get("/cost-sources", dependencies=[Depends(require("production_costing:post"))])
def cost_sources(inv: Inventory, filters: Filters, q: str = ""):
    query = select(JournalEntryLine, JournalEntry, Account).join(
        JournalEntry, JournalEntry.id == JournalEntryLine.entry_id,
    ).join(Account, Account.id == JournalEntryLine.account_id).where(
        JournalEntryLine.business_id == inv.business_id, JournalEntryLine.debit > 0, Account.kind == "expense",
        JournalEntry.source_type.in_(["accounting_expense", "accounting_manual"]), JournalEntry.event == "post",
        Account.name.icontains(q, autoescape=True),
    ).order_by(JournalEntry.accounting_date.desc(), JournalEntryLine.id)
    return paginate(inv, query, filters, lambda row: {"id": row[0].id, "name": f"{row[2].name} · {row[1].accounting_date} · {row[0].debit:.2f}"})


@router.post("/orders/{record_id}/reserve-material", dependencies=[Depends(require("manufacturing:approve"))])
def reserve_material(record_id: UUID, payload: s.ReserveMaterialInput, inv: Inventory, key: Key):
    from app.modules.manufacturing.service import replace_reservation

    row = inv.execute(f"manufacturing.reserve.{record_id}", key, payload, m.ManufacturingOrder,
                      lambda: replace_reservation(inv, inv.record(m.ManufacturingOrder, record_id), payload))
    return order_data(inv, row, detail=True)


@router.get("/finished-batches", dependencies=[Depends(require("batches:read"))])
def finished_batches(inv: Inventory, filters: Filters):
    query = scoped(inv, m.ProductionOutput).order_by(m.ProductionOutput.produced_on.desc(), m.ProductionOutput.id)
    return paginate(inv, query, filters, lambda row: output_data(inv, row[0]))
