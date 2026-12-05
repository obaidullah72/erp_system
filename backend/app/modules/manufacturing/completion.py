"""Production postings and cost allocation within the locked business transaction."""
from types import SimpleNamespace
from uuid import uuid4

from sqlalchemy import func, select

from app.db.model_registry import Account, JournalEntry, JournalEntryLine
from app.modules.accounting.models import AccountingDocument
from app.modules.accounting.periods import FiscalPeriodPolicy
from app.modules.inventory import models as stock
from app.modules.inventory.schemas import Document, Item
from app.modules.inventory.service import ZERO, invalid, money
from app.modules.manufacturing import models as m
from app.modules.sales.service import SalesService


def require_released(order):
    if order.status != "released":
        invalid("Release the production order before recording activity")


def scope(inv, model, order):
    return select(model).where(model.business_id == inv.business_id, model.order_id == order.id)


def validate_day(inv, order, day):
    if day > inv.today:
        invalid("Production posting dates cannot be in the future")
    for model, column in ((m.MaterialConsumption, m.MaterialConsumption.accounting_date),
                          (m.ProductionCost, m.ProductionCost.accounting_date),
                          (m.ProductionOutput, m.ProductionOutput.finalized_on)):
        latest = inv.db.scalar(scope(inv, model, order).with_only_columns(func.max(column)))
        if latest and day < latest:
            invalid("Posting date precedes the latest production posting on this order")
    FiscalPeriodPolicy().assert_open(inv.db, inv.business_id, day)


def consume(inv, order, payload):
    require_released(order)
    validate_day(inv, order, payload.accounting_date)
    material = next((row for row in order.materials if row.product_id == payload.product_id), None)
    if material is None:
        invalid("Material is not on the released BOM snapshot")
    if inv.db.scalar(scope(inv, m.MaterialConsumption, order).where(m.MaterialConsumption.reference == payload.reference)):
        invalid("Material consumption reference is already in use")
    item = Item(product_id=payload.product_id, unit_id=payload.unit_id, quantity=payload.quantity, batch_id=payload.batch_id)
    quantity = inv.quantity(item)
    allocations = inv.consume_reservation(SimpleNamespace(
        reservation_id=material.reservation_id, product_id=item.product_id,
        warehouse_id=order.warehouse_id, batch_id=item.batch_id,
    ), quantity, allow_manufacturing=True)
    event = inv.start("production_consume", Document(
        reference=f"MFG-ISSUE-{uuid4()}", reason=payload.reason, accounting_date=payload.accounting_date,
    ))
    movements = inv.issue(event, item, order.warehouse_id, quantity, allocation=allocations)
    cost = money(-sum((line.value for line in movements), ZERO))
    offset = order.loss_account_id if payload.use == "abnormal_loss" else order.wip_account_id
    inv.finish(event, movements, offset_account_id=offset, permission="manufacturing:post")
    result = m.MaterialConsumption(
        business_id=inv.business_id, order_id=order.id, material_id=material.id, transaction_id=event.id,
        reference=payload.reference, accounting_date=payload.accounting_date, quantity=quantity, cost=cost, use=payload.use,
    )
    inv.db.add(result)
    return result


def record_output(inv, order, payload):
    require_released(order)
    if payload.produced_on > inv.today or (payload.expiry_date and payload.expiry_date < payload.produced_on):
        invalid("Production and expiry dates are invalid")
    product = inv.product(order.product_id)
    quantity = inv.quantity(Item(product_id=product.id, unit_id=product.base_unit_id, quantity=payload.quantity))
    prior = inv.db.scalar(scope(inv, m.ProductionOutput, order).with_only_columns(
        func.coalesce(func.sum(m.ProductionOutput.quantity), ZERO),
    ))
    if prior + quantity > order.quantity:
        invalid("Output exceeds the approved run quantity. Plan excess production in a separate order.")
    if inv.db.scalar(scope(inv, m.ProductionOutput, order).where(m.ProductionOutput.reference == payload.reference)):
        invalid("Production output reference is already in use")
    if inv.db.scalar(select(stock.Batch.id).where(stock.Batch.business_id == inv.business_id, stock.Batch.code == payload.code).limit(1)):
        invalid("Production batch code is already in use in this business")
    batch = stock.Batch(business_id=inv.business_id, product_id=product.id, code=payload.code, status="quarantined",
                        received_date=payload.produced_on, expiry_date=payload.expiry_date)
    inv.db.add(batch)
    inv.db.flush()
    output = m.ProductionOutput(
        business_id=inv.business_id, order_id=order.id, product_id=product.id, batch_id=batch.id,
        reference=payload.reference, produced_on=payload.produced_on, quantity=quantity, initial_kind=payload.kind,
        cost=money(ZERO),
    )
    inv.db.add(output)
    return output


def inspect_output(inv, order, payload):
    require_released(order)
    output = inv.record(m.ProductionOutput, payload.output_id)
    if output.order_id != order.id or output.finalized_on:
        invalid("Choose an unfinalized batch from this production order")
    if not output.produced_on <= payload.accounting_date <= inv.today:
        invalid("Inspection date must be on or after production and cannot be in the future")
    latest = inv.db.scalar(select(func.max(m.QualityCheck.accounting_date)).where(
        m.QualityCheck.business_id == inv.business_id, m.QualityCheck.output_id == output.id,
    ))
    if latest and payload.accounting_date < latest:
        invalid("Inspection date precedes the most recent check for this batch")
    if len({check.name.casefold() for check in payload.checks}) != len(payload.checks):
        invalid("Enter each inspection criterion once")
    ineligible = output.initial_kind == "scrap" or (output.initial_kind == "rejected" and output.disposition != "rework")
    if payload.disposition == "pass" and (not all(check.passed for check in payload.checks) or ineligible):
        invalid("Release requires passing results on an eligible or reworked batch")
    check = m.QualityCheck(
        business_id=inv.business_id, inspector_id=inv.actor_id, **payload.model_dump(mode="python", exclude={"checks"}),
        checks=[item.model_dump() for item in payload.checks],
    )
    output.disposition = payload.disposition
    inv.db.add(check)
    return check


def record_cost(inv, order, payload):
    require_released(order)
    validate_day(inv, order, payload.accounting_date)
    if inv.db.scalar(scope(inv, m.ProductionCost, order).where(m.ProductionCost.reference == payload.reference)):
        invalid("Production cost reference is already in use")
    source = inv.record(JournalEntryLine, payload.source_line_id)
    entry = inv.record(JournalEntry, source.entry_id)
    account = inv.record(Account, source.account_id)
    if (account.kind != "expense" or not source.debit or entry.accounting_date > payload.accounting_date
            or entry.source_type not in {"accounting_expense", "accounting_manual"} or entry.event != "post"):
        invalid("Select a posted expense debit dated on or before the production allocation")
    doc = inv.db.scalar(select(AccountingDocument).filter_by(business_id=inv.business_id, journal_id=entry.id))
    if doc is None or doc.reversal_id:
        invalid("The source expense must be active and unreversed")
    allocated = inv.db.scalar(select(func.coalesce(func.sum(m.ProductionCost.amount), ZERO)).where(
        m.ProductionCost.business_id == inv.business_id, m.ProductionCost.source_line_id == source.id,
    ))
    if payload.amount > source.debit - allocated:
        invalid("This cost exceeds the unallocated amount of the source debit")
    row = m.ProductionCost(
        id=uuid4(), business_id=inv.business_id, order_id=order.id, source_line_id=source.id,
        reference=payload.reference, kind=payload.kind, accounting_date=payload.accounting_date, amount=money(payload.amount),
    )
    row.journal_id = SalesService(inv).journal(
        "production_absorption", row.id, row.accounting_date,
        [(order.wip_account_id, row.amount), (account.id, -row.amount)], "production_costing:post",
    )
    inv.db.add(row)
    return row


def amounts(inv, order, as_of=None):
    def total(model, column, *conditions):
        query = scope(inv, model, order).with_only_columns(func.coalesce(func.sum(column), ZERO)).where(*conditions)
        if as_of is not None:
            day = model.finalized_on if model is m.ProductionOutput else model.accounting_date
            query = query.where(day <= as_of)
        return inv.db.scalar(query)

    materials = total(m.MaterialConsumption, m.MaterialConsumption.cost, m.MaterialConsumption.use != "abnormal_loss")
    abnormal = total(m.MaterialConsumption, m.MaterialConsumption.cost, m.MaterialConsumption.use == "abnormal_loss")
    labor = total(m.ProductionCost, m.ProductionCost.amount, m.ProductionCost.kind == "labor")
    overhead = total(m.ProductionCost, m.ProductionCost.amount, m.ProductionCost.kind == "overhead")
    finished_cost = total(m.ProductionOutput, m.ProductionOutput.cost, m.ProductionOutput.finalized_on.is_not(None),
                          m.ProductionOutput.disposition == "pass")
    output_loss = total(m.ProductionOutput, m.ProductionOutput.cost, m.ProductionOutput.finalized_on.is_not(None),
                         m.ProductionOutput.disposition != "pass")
    variance = (order.closing_loss or ZERO) if as_of is None or (order.closed_on and order.closed_on <= as_of) else ZERO
    return {
        "estimated_material_cost": sum((row.planned_cost for row in order.materials), ZERO),
        "material_cost": materials, "labor_cost": labor, "overhead_cost": overhead, "finished_cost": finished_cost,
        "abnormal_material_cost": abnormal, "rejected_output_cost": output_loss, "closing_loss": variance,
        "remaining_wip": money(materials + labor + overhead - finished_cost - output_loss - variance),
    }


def material_equivalents(inv, order):
    consumed = dict(inv.db.execute(scope(inv, m.MaterialConsumption, order)
        .with_only_columns(m.MaterialConsumption.material_id, func.sum(m.MaterialConsumption.quantity))
        .where(m.MaterialConsumption.use == "production").group_by(m.MaterialConsumption.material_id)).all())
    return min((consumed.get(row.id, ZERO) * order.quantity / row.planned_quantity for row in order.materials), default=ZERO)


def finish_output(inv, order, output, day, *, approve_variance=False):
    if output.finalized_on:
        return
    if output.disposition not in {"pass", "reject", "scrap"}:
        invalid("Resolve the required quality checks or rework before completing output")
    checked = inv.db.scalar(select(func.max(m.QualityCheck.accounting_date)).where(
        m.QualityCheck.business_id == inv.business_id, m.QualityCheck.output_id == output.id,
    ))
    if checked is None or not max(output.produced_on, checked) <= day:
        invalid("Completion must be on or after the final inspection")
    completed = inv.db.scalar(scope(inv, m.ProductionOutput, order).with_only_columns(
        func.coalesce(func.sum(m.ProductionOutput.quantity), ZERO),
    ).where(m.ProductionOutput.finalized_on.is_not(None)))
    equivalent = min(order.quantity, material_equivalents(inv, order))
    if equivalent < completed + output.quantity and not approve_variance:
        invalid("Actual production material consumption is below the BOM requirement for this output")
    remaining_equivalent = max(output.quantity, equivalent - completed)
    cost = money(amounts(inv, order)["remaining_wip"] * output.quantity / remaining_equivalent)
    batch = inv.batch(output.batch_id, output.product_id)
    if output.disposition == "pass":
        if batch.expiry_date and batch.expiry_date < day:
            invalid("Expired output cannot be released to sellable stock")
        product = inv.product(output.product_id)
        balance = inv.balance(product.id, order.warehouse_id, batch.id, create=True)
        event = inv.start("production_finish", Document(
            reference=f"MFG-OUTPUT-{output.id}", reason="Approved production output", accounting_date=day,
        ))
        line = inv.movement(event, balance, product.base_unit_id, output.quantity, output.quantity, cost)
        batch.status = "eligible"
        inv.finish(event, [line], offset_account_id=order.wip_account_id, permission="manufacturing:post")
        output.transaction_id = event.id
        output.journal_id = event.journal_id
    else:
        batch.status = "rejected"
        loss_account = (order.scrap_account_id or order.loss_account_id) if output.disposition == "scrap" else order.loss_account_id
        output.journal_id = SalesService(inv).journal("production_reject", output.id, day, [
            (loss_account, cost), (order.wip_account_id, -cost),
        ], "manufacturing:post")
    output.cost = cost
    output.finalized_on = day
    # Production inputs are pooled at order level. Link only consumption already recorded.
    movement_ids = inv.db.scalars(select(stock.InventoryMovement.id).join(
        m.MaterialConsumption, m.MaterialConsumption.transaction_id == stock.InventoryMovement.transaction_id,
    ).where(m.MaterialConsumption.business_id == inv.business_id, m.MaterialConsumption.order_id == order.id,
            m.MaterialConsumption.use == "production"))
    inv.db.add_all(m.BatchGenealogy(business_id=inv.business_id, output_id=output.id, movement_id=movement_id)
                   for movement_id in movement_ids)
    inv.db.flush()


def complete(inv, order, payload, *, allow_variance=False):
    output = inv.record(m.ProductionOutput, payload.output_id) if payload.output_id else None
    if output and output.order_id != order.id:
        invalid("This output belongs to a different order")
    if order.status in {"completed", "cancelled"} and (not output or output.finalized_on):
        return order
    require_released(order)
    validate_day(inv, order, payload.accounting_date)
    if not output and not payload.close_order:
        invalid("Select a batch to finalize or close the order")
    if output:
        finish_output(inv, order, output, payload.accounting_date, approve_variance=allow_variance)
    remaining = inv.db.scalar(scope(inv, m.ProductionOutput, order).with_only_columns(
        func.count(m.ProductionOutput.id),
    ).where(m.ProductionOutput.finalized_on.is_(None)))
    quantity = inv.db.scalar(scope(inv, m.ProductionOutput, order).with_only_columns(
        func.coalesce(func.sum(m.ProductionOutput.quantity), ZERO),
    ).where(m.ProductionOutput.finalized_on.is_not(None)))
    if not payload.close_order and quantity != order.quantity:
        return order
    if remaining:
        invalid("Finalize all staged batches before closing the order")
    loss = amounts(inv, order)["remaining_wip"]
    if (loss or quantity < order.quantity) and not allow_variance:
        invalid("An authorized closing reason is required for a quantity or cost variance")
    order.closing_loss = loss
    order.closing_reason = payload.reason
    order.closed_on = payload.accounting_date
    order.closing_journal_id = SalesService(inv).journal("production_close", order.id, payload.accounting_date, [
        (order.loss_account_id, loss), (order.wip_account_id, -loss),
    ], "manufacturing:post")
    for material in order.materials:
        inv.release(material.reservation_id, allow_manufacturing=True)
    order.status = "completed" if quantity else "cancelled"
    return order
