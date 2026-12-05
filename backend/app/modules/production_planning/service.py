from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.auth.repository import permissions_for
from app.db.model_registry import User
from app.modules.audit_logs.service import audit
from app.modules.inventory.service import invalid
from app.modules.manufacturing import models as m
from app.modules.manufacturing.schemas import OrderInput
from app.modules.manufacturing.service import create_order, planned_product
from app.modules.master_data.repository import lock_business


def save_schedule(inv, payload, row=None):
    planned_product(inv, payload.bom_version_id, payload.warehouse_id, payload.quantity)
    same = inv.db.scalar(select(m.ProductionSchedule).filter_by(business_id=inv.business_id, code=payload.code))
    if same and same is not row:
        invalid("Schedule code is already in use")
    if row is None:
        row = m.ProductionSchedule(business_id=inv.business_id)
        inv.db.add(row)
    elif row.generated_through and payload.starts_on != row.starts_on:
        invalid("The start of a schedule with processed dates cannot be changed")
    for field, value in payload.model_dump(exclude={"exceptions"}).items():
        setattr(row, field, value)
    row.actor_id = inv.actor_id
    row.exceptions.clear()
    inv.db.flush()
    row.exceptions = [m.ScheduleException(business_id=inv.business_id, **exception.model_dump())
                      for exception in payload.exceptions]
    return row


def occurrences(schedule, start, end):
    day = max(schedule.starts_on, start)
    end = min(schedule.ends_on, end)
    exceptions = {item.day: item.action for item in schedule.exceptions}
    while day <= end:
        action = exceptions.get(day)
        if action == "run" or (action != "skip" and day.weekday() in schedule.weekdays):
            yield day
        day += timedelta(days=1)


def generate(inv, schedule, through=None, *, now=None):
    lock_business(inv.db, inv.business_id)
    if not schedule.enabled:
        return []
    local = (now.astimezone(ZoneInfo(schedule.timezone)) if now else datetime.now(ZoneInfo(schedule.timezone))).date()
    end = min(through or local, schedule.ends_on)
    start = schedule.generated_through + timedelta(days=1) if schedule.generated_through else schedule.starts_on
    if end < start:
        return []
    # Bound a single transaction; long backlogs are picked up on subsequent runs.
    end = min(end, start + timedelta(days=365))
    orders = []
    for day in occurrences(schedule, start, end):
        row = create_order(inv, OrderInput(
            reference=f"SCH-{schedule.id}-{day}", bom_version_id=schedule.bom_version_id,
            warehouse_id=schedule.warehouse_id, planned_date=day, quantity=schedule.quantity,
        ), schedule_id=schedule.id)
        inv.db.flush()
        audit(inv.db, inv.business_id, inv.actor_id, "manufacturing.schedule.order", row.id, inv.request_id)
        orders.append(row)
    schedule.generated_through = end
    return orders


def scheduled_actor(db, schedule):
    user = db.get(User, schedule.actor_id)
    if user and user.active and user.business_id == schedule.business_id and "production_planning:create" in permissions_for(db, user):
        return user.id
    return None
