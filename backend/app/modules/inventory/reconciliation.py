"""Read-only stock projection and inventory journal reconciliation."""
from sqlalchemy import String, and_, cast, func, literal, or_, select

from app.db.model_registry import JournalEntryLine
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
    if policy:
        journal_value = (
            select(func.coalesce(func.sum(JournalEntryLine.debit - JournalEntryLine.credit), 0))
            .select_from(JournalEntryLine)
            .join(InventoryTransaction, InventoryTransaction.journal_id == JournalEntryLine.entry_id)
            .where(InventoryTransaction.business_id == business_id,
                   JournalEntryLine.business_id == business_id,
                   JournalEntryLine.account_id == policy.asset_account_id)
            .scalar_subquery()
        )
    changes, stock_total, journal_total = db.execute(select(differences, stock_value, journal_value)).one()
    return {
        "balance_differences": changes, "stock_value": stock_total, "journal_value": journal_total,
        "value_difference": stock_total - journal_total if journal_total is not None else None,
    }
