"""Current reorder visibility and a repeatable committed-state alert scan."""
from sqlalchemy import and_, case, func, or_, select

from app.modules.inventory import models as m
from app.modules.master_data.models import Product, Warehouse


def candidates(inv, product_id=None, warehouse_id=None, *, low_only=True):
    balance, batch, rule = m.StockBalance, m.Batch, m.AlertRule
    stock = select(balance.product_id, balance.warehouse_id).where(balance.business_id == inv.business_id)
    settings = select(rule.product_id, rule.warehouse_id).where(rule.business_id == inv.business_id)
    locations = stock.union(settings).subquery()
    threshold = func.coalesce(rule.threshold, Product.minimum_stock)
    usable = or_(balance.batch_id.is_(None), and_(
        batch.status == "eligible", or_(batch.expiry_date.is_(None), batch.expiry_date >= inv.today),
    ))
    available = func.coalesce(func.sum(case((usable, balance.on_hand - balance.reserved), else_=0)), 0)
    result = (
        select(locations.c.product_id, locations.c.warehouse_id,
               threshold.label("threshold"), available.label("available"))
        .select_from(locations)
        .join(Product, Product.id == locations.c.product_id)
        .join(Warehouse, Warehouse.id == locations.c.warehouse_id)
        .outerjoin(rule, and_(rule.business_id == inv.business_id,
                              rule.product_id == locations.c.product_id,
                              rule.warehouse_id == locations.c.warehouse_id))
        .outerjoin(balance, and_(balance.business_id == inv.business_id,
                                 balance.product_id == locations.c.product_id,
                                 balance.warehouse_id == locations.c.warehouse_id))
        .outerjoin(batch, batch.id == balance.batch_id)
        .where(Product.active, Warehouse.active)
        .group_by(locations.c.product_id, locations.c.warehouse_id, rule.threshold, Product.minimum_stock)
        .order_by(locations.c.product_id, locations.c.warehouse_id)
    )
    if product_id:
        result = result.where(locations.c.product_id == product_id)
    if warehouse_id:
        result = result.where(locations.c.warehouse_id == warehouse_id)
    return result.having(threshold > 0, available <= threshold) if low_only else result


def scan_business(db, business_id):
    from app.modules.inventory.service import InventoryService
    from app.modules.master_data.repository import lock_business

    lock_business(db, business_id)
    inventory = InventoryService(db, business_id)
    existing = select(m.AlertEvent.product_id, m.AlertEvent.warehouse_id).where(
        m.AlertEvent.business_id == business_id, m.AlertEvent.active,
    )
    current = candidates(inventory).order_by(None).subquery()
    keys = existing.union(select(current.c.product_id, current.c.warehouse_id))
    for product_id, warehouse_id in db.execute(keys):
        inventory.refresh_alert(product_id, warehouse_id)
