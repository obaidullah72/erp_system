"""Read-only stock projection and inventory journal reconciliation."""
from sqlalchemy import String, and_, cast, func, literal, or_, select

from app.db.model_registry import JournalEntryLine
from app.modules.inventory.valuation import inventory_assets
from app.modules.inventory.models import InventoryMovement, InventoryTransaction, StockBalance


def reconcile(db, business_id, policy):
    ledger = (
        select(
            InventoryMovement.product_id, InventoryMovement.warehouse_id, InventoryMovement.batch_id,
            func.sum(InventoryMovement.quantity).label("quantity"),
            func.sum(InventoryMovement.value).label("value"),
        )
        .where(InventoryMovement.business_id == business_id)
        .group_by(InventoryMovement.product_id, InventoryMovement.warehouse_id, InventoryMovement.batch_id)
        .cte("inventory_ledger")
    )
    projection = select(StockBalance).where(StockBalance.business_id == business_id).subquery()
    matches = and_(
        projection.c.product_id == ledger.c.product_id,
        projection.c.warehouse_id == ledger.c.warehouse_id,
        func.coalesce(cast(projection.c.batch_id, String), "") == func.coalesce(cast(ledger.c.batch_id, String), ""),
    )
    differences = (
        select(func.count())
        .select_from(projection.join(ledger, matches, full=True))
        .where(or_(
            func.coalesce(projection.c.on_hand, 0) != func.coalesce(ledger.c.quantity, 0),
            func.coalesce(projection.c.value, 0) != func.coalesce(ledger.c.value, 0),
        ))
        .scalar_subquery()
    )
    stock_value = select(func.coalesce(func.sum(ledger.c.value), 0)).scalar_subquery()
    journal_value = literal(None)
    journal_differences = literal(None)
    if policy:
        event = InventoryTransaction
        movement = InventoryMovement
        journal_line = JournalEntryLine
        stock_by_event = (
            select(movement.transaction_id, func.sum(movement.value).label("value"))
            .where(movement.business_id == business_id)
            .group_by(movement.transaction_id)
            .subquery()
        )
        asset_by_journal = (
            select(journal_line.entry_id, func.sum(journal_line.debit - journal_line.credit).label("value"))
            .where(journal_line.business_id == business_id, journal_line.account_id.in_(inventory_assets(policy)))
            .group_by(journal_line.entry_id)
            .subquery()
        )
        event_values = (
            select(func.coalesce(stock_by_event.c.value, 0).label("stock"),
                   func.coalesce(asset_by_journal.c.value, 0).label("asset"))
            .select_from(event)
            .outerjoin(stock_by_event, stock_by_event.c.transaction_id == event.id)
            .outerjoin(asset_by_journal, asset_by_journal.c.entry_id == event.journal_id)
            .where(event.business_id == business_id)
            .subquery()
        )
        journal_value = select(func.coalesce(func.sum(event_values.c.asset), 0)).scalar_subquery()
        journal_differences = select(func.count()).where(event_values.c.stock != event_values.c.asset).scalar_subquery()
    changes, stock_total, journal_total, mismatches = db.execute(
        select(differences, stock_value, journal_value, journal_differences)
    ).one()
    return {
        "balance_differences": changes, "stock_value": stock_total, "journal_value": journal_total,
        "value_difference": stock_total - journal_total if journal_total is not None else None,
        "journal_differences": mismatches,
    }
