from collections import defaultdict
from decimal import ROUND_CEILING, Decimal

from sqlalchemy import func, select

from app.db.model_registry import Account
from app.modules.accounting.service import control_accounts
from app.modules.inventory import models as stock
from app.modules.inventory.schemas import Item, Reservation
from app.modules.inventory.service import MAX_QUANTITY, ZERO, invalid, money
from app.modules.manufacturing import models as m
from app.modules.master_data.models import Unit


def require_finished(inv, product_id):
    product = inv.product(product_id)
    if product.kind != "finished_good":
        invalid("Choose a finished-good product")
    return product


def configure(inv, payload):
    if not inv.policy:
        invalid("Configure inventory accounts before manufacturing")
    wip = inv.record(Account, payload.wip_account_id)
    loss = inv.record(Account, payload.loss_account_id)
    existing = inv.db.get(m.ManufacturingPolicy, inv.business_id)
    if (wip.kind != "asset" or not wip.active or wip.liquid_kind or
            wip.id in {inv.policy.asset_account_id, inv.policy.opening_account_id, inv.policy.adjustment_account_id}
            or (wip.id in control_accounts(inv) and (not existing or existing.wip_account_id != wip.id))):
        invalid("Choose a separate active noncash WIP asset account")
    if loss.kind != "expense" or not loss.active:
        invalid("Choose an active production loss expense account")
    if payload.scrap_account_id:
        scrap = inv.record(Account, payload.scrap_account_id)
        if scrap.kind != "expense" or not scrap.active:
            invalid("Choose an active scrap expense account")
    row = existing
    if row is None:
        row = m.ManufacturingPolicy(business_id=inv.business_id)
        inv.db.add(row)
    row.wip_account_id = wip.id
    row.loss_account_id = loss.id
    row.scrap_account_id = payload.scrap_account_id
    return row


def create_bom(inv, payload):
    require_finished(inv, payload.product_id)
    if inv.db.scalar(select(m.BillOfMaterials.id).filter_by(business_id=inv.business_id, code=payload.code)):
        invalid("BOM code is already in use")
    row = m.BillOfMaterials(business_id=inv.business_id, **payload.model_dump())
    inv.db.add(row)
    return row


def create_version(inv, bom, payload):
    product = require_finished(inv, bom.product_id)
    inv.quantity(Item(product_id=product.id, unit_id=product.base_unit_id, quantity=payload.yield_quantity))
    product_ids = {line.product_id for line in payload.lines}
    if len(product_ids) != len(payload.lines) or bom.product_id in product_ids:
        invalid("A recipe must list each component once and cannot consume itself")
    version = inv.db.scalar(select(func.coalesce(func.max(m.BomVersion.version), 0)).where(
        m.BomVersion.business_id == inv.business_id, m.BomVersion.bom_id == bom.id,
    ))
    row = m.BomVersion(business_id=inv.business_id, bom_id=bom.id, version=version + 1, yield_quantity=payload.yield_quantity)
    for index, line in enumerate(payload.lines):
        quantity = inv.quantity(Item(**line.model_dump()))
        row.lines.append(m.BomLine(business_id=inv.business_id, position=index, base_quantity=quantity, **line.model_dump()))
    inv.db.add(row)
    return row


def approve_version(inv, version):
    bom = inv.record(m.BillOfMaterials, version.bom_id)
    require_finished(inv, bom.product_id)
    graph = defaultdict(set)
    for output, component in inv.db.execute(select(m.BillOfMaterials.product_id, m.BomLine.product_id)
        .join(m.BomVersion, m.BomVersion.bom_id == m.BillOfMaterials.id)
        .join(m.BomLine, m.BomLine.version_id == m.BomVersion.id)
        .where(m.BillOfMaterials.business_id == inv.business_id, m.BomVersion.approved.is_(True))):
        graph[output].add(component)
    pending = [line.product_id for line in version.lines]
    visited = set()
    while pending:
        product = pending.pop()
        if product == bom.product_id:
            invalid("Approving this recipe would create a circular BOM")
        if product not in visited:
            visited.add(product)
            pending.extend(graph[product] - visited)
    for line in version.lines:
        inv.product(line.product_id)
    version.approved = True
    return version


def planned_product(inv, version_id, warehouse_id, quantity):
    version = inv.record(m.BomVersion, version_id)
    if not version.approved:
        invalid("Choose an approved BOM version")
    bom = inv.record(m.BillOfMaterials, version.bom_id)
    product = require_finished(inv, bom.product_id)
    inv.warehouse(warehouse_id)
    inv.quantity(Item(product_id=product.id, unit_id=product.base_unit_id, quantity=quantity))
    return product, version


def create_order(inv, payload, *, schedule_id=None):
    product, _ = planned_product(inv, payload.bom_version_id, payload.warehouse_id, payload.quantity)
    if inv.db.scalar(select(m.ManufacturingOrder.id).filter_by(business_id=inv.business_id, reference=payload.reference)):
        invalid("Manufacturing order reference is already in use")
    row = m.ManufacturingOrder(business_id=inv.business_id, product_id=product.id, **payload.model_dump(),
                               schedule_id=schedule_id, occurrence_date=payload.planned_date if schedule_id else None)
    inv.db.add(row)
    return row


def requirements(inv, order):
    version = inv.record(m.BomVersion, order.bom_version_id)
    for recipe in version.lines:
        product = inv.product(recipe.product_id)
        unit = inv.record(Unit, product.base_unit_id)
        required = (recipe.base_quantity * order.quantity / version.yield_quantity).quantize(
            Decimal(1).scaleb(-unit.precision), rounding=ROUND_CEILING,
        )
        if required >= MAX_QUANTITY:
            invalid("Planned material requirement exceeds the inventory quantity range")
        yield product, unit, required


def release_order(inv, order):
    if order.status == "released":
        return order
    if order.status != "draft":
        invalid("Only a draft order can be released")
    policy = inv.db.get(m.ManufacturingPolicy, inv.business_id)
    if policy is None or not inv.policy:
        invalid("Configure inventory, WIP and loss accounts first")
    planned_product(inv, order.bom_version_id, order.warehouse_id, order.quantity)
    for position, (product, unit, quantity) in enumerate(requirements(inv, order)):
        reservation = inv.reserve(Reservation(
            product_id=product.id, unit_id=unit.id, warehouse_id=order.warehouse_id, quantity=quantity,
            reference=f"MFG-{order.id}-{position}",
        ))
        estimate = money(sum((inv.issue_cost(balance, held) for balance, held in inv.reservation_rows(reservation)), ZERO))
        order.materials.append(m.OrderMaterial(
            business_id=inv.business_id, position=position, product_id=product.id, unit_id=unit.id,
            planned_quantity=quantity, reservation_id=reservation.id, planned_cost=estimate,
        ))
    order.wip_account_id = policy.wip_account_id
    order.loss_account_id = policy.loss_account_id
    order.scrap_account_id = policy.scrap_account_id
    order.status = "released"
    return order


def availability(inv, order):
    if order.status == "draft":
        materials = [(product.id, unit.id, required, ZERO) for product, unit, required in requirements(inv, order)]
    else:
        materials = []
        for material in order.materials:
            reservation = inv.record(stock.StockReservation, material.reservation_id)
            held = sum((amount for _, amount in inv.reservation_rows(reservation)), ZERO) if reservation.status == "active" else ZERO
            materials.append((material.product_id, material.unit_id, material.planned_quantity, held))
    consumed = dict(inv.db.execute(select(m.MaterialConsumption.material_id, func.sum(m.MaterialConsumption.quantity)).where(
        m.MaterialConsumption.business_id == inv.business_id, m.MaterialConsumption.order_id == order.id,
    ).group_by(m.MaterialConsumption.material_id)).all())
    by_product = {line.product_id: consumed.get(line.id, ZERO) for line in order.materials}
    return [{"product_id": product_id, "unit_id": unit_id, "planned_quantity": quantity, "reserved_quantity": held,
             "consumed_quantity": by_product.get(product_id, ZERO),
             "remaining_planned_quantity": max(ZERO, quantity - by_product.get(product_id, ZERO)),
             "available_quantity": inv.available(product_id, order.warehouse_id)}
            for product_id, unit_id, quantity, held in materials]


def replace_reservation(inv, order, payload):
    from uuid import uuid4

    if order.status != "released":
        invalid("Only a released order can replace a material reservation")
    row = next((material for material in order.materials if material.product_id == payload.product_id), None)
    if row is None:
        invalid("Material is not part of the order snapshot")
    inv.release(row.reservation_id, allow_manufacturing=True)
    row.reservation_id = inv.reserve(Reservation(
        product_id=row.product_id, unit_id=row.unit_id, warehouse_id=order.warehouse_id,
        quantity=payload.quantity, batch_id=payload.batch_id, reference=f"MFG-RESERVE-{uuid4()}",
    )).id
    from app.modules.audit_logs.service import audit
    audit(inv.db, inv.business_id, inv.actor_id, "manufacturing.reservation.replace", row.id, inv.request_id)
    return order
