"""Batch links follow the immutable stock and sale allocation sources."""
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import aliased

from app.modules.inventory import models as stock
from app.modules.inventory.routes import view
from app.modules.inventory.service import ZERO, money
from app.modules.manufacturing.models import BatchGenealogy, ManufacturingOrder, ProductionOutput
from app.modules.purchases.models import GoodsReceipt, GoodsReceiptLine, PurchaseOrder
from app.modules.sales.models import SalesAllocation, SalesInvoice, SalesInvoiceLine, SalesReturnLine


def supplier_receipts(inv, batch_id):
    rows = inv.db.execute(select(GoodsReceipt, GoodsReceiptLine, PurchaseOrder.supplier_id).join(
        GoodsReceiptLine, GoodsReceiptLine.receipt_id == GoodsReceipt.id,
    ).join(PurchaseOrder, PurchaseOrder.id == GoodsReceipt.order_id).where(
        GoodsReceipt.business_id == inv.business_id, GoodsReceiptLine.batch_id == batch_id,
    ).order_by(GoodsReceipt.accounting_date, GoodsReceipt.reference)).all()
    return [{"receipt_id": receipt.id, "reference": receipt.reference, "supplier_id": supplier,
             "quantity": line.base_quantity, "receipt_line_id": line.id} for receipt, line, supplier in rows]


def trace(inv, batch):
    production = inv.db.scalar(select(ProductionOutput).filter_by(business_id=inv.business_id, batch_id=batch.id))
    upstream = []
    if production:
        upstream = [{"movement": view(movement), "supplier_receipts": supplier_receipts(inv, movement.batch_id) if movement.batch_id else []}
                    for movement in inv.db.scalars(select(stock.InventoryMovement).join(
                        BatchGenealogy, BatchGenealogy.movement_id == stock.InventoryMovement.id,
                    ).where(BatchGenealogy.business_id == inv.business_id, BatchGenealogy.output_id == production.id))]
    downstream = inv.db.execute(select(ProductionOutput, ManufacturingOrder.reference).join(
        BatchGenealogy, BatchGenealogy.output_id == ProductionOutput.id,
    ).join(stock.InventoryMovement, stock.InventoryMovement.id == BatchGenealogy.movement_id).join(
        ManufacturingOrder, ManufacturingOrder.id == ProductionOutput.order_id,
    ).where(BatchGenealogy.business_id == inv.business_id, stock.InventoryMovement.batch_id == batch.id).distinct()).all()
    sale_rows = inv.db.execute(select(SalesAllocation, SalesInvoiceLine, SalesInvoice, stock.InventoryMovement).join(
        stock.InventoryMovement, stock.InventoryMovement.id == SalesAllocation.movement_id,
    ).join(SalesInvoiceLine, SalesInvoiceLine.id == SalesAllocation.invoice_line_id).join(
        SalesInvoice, SalesInvoice.id == SalesInvoiceLine.invoice_id,
    ).where(SalesAllocation.business_id == inv.business_id, stock.InventoryMovement.batch_id == batch.id).order_by(
        SalesInvoice.accounting_date, SalesInvoice.id, SalesAllocation.id,
    )).all()
    # Allocate the last residual cent deterministically across all allocations of an invoice line.
    sale_links = []
    revenue = returned_cost = issued_cost = sold = returned = ZERO
    for allocation, line, invoice, movement in sale_rows:
        siblings = inv.db.execute(select(SalesAllocation.id, stock.InventoryMovement.quantity).join(
            stock.InventoryMovement, stock.InventoryMovement.id == SalesAllocation.movement_id,
        ).where(SalesAllocation.business_id == inv.business_id, SalesAllocation.invoice_line_id == line.id)
         .order_by(SalesAllocation.created_at, SalesAllocation.id)).all()
        cumulative = Decimal(0)
        amount = ZERO
        for sibling, quantity in siblings:
            next_quantity = cumulative - quantity
            if sibling == allocation.id:
                amount = money(line.subtotal * next_quantity / line.base_quantity) - money(line.subtotal * cumulative / line.base_quantity)
                break
            cumulative = next_quantity
        returns = list(inv.db.scalars(select(SalesReturnLine).filter_by(
            business_id=inv.business_id, allocation_id=allocation.id,
        )))
        net = amount - sum((item.subtotal for item in returns), ZERO)
        returned_cost += sum((item.cost for item in returns if item.transaction_id), ZERO)
        issued_cost -= movement.value
        revenue += net
        sold -= movement.quantity
        returned += sum((item.quantity for item in returns), ZERO)
        sale_links.append({"invoice_id": invoice.id, "reference": invoice.reference, "quantity": -movement.quantity,
                           "net_revenue": net, "returns": [view(item) for item in returns]})
    original = aliased(stock.InventoryTransaction)
    damaged, damaged_value = inv.db.execute(select(
        func.coalesce(-func.sum(stock.InventoryMovement.quantity), ZERO),
        func.coalesce(-func.sum(stock.InventoryMovement.value), ZERO),
    ).join(stock.InventoryTransaction, stock.InventoryTransaction.id == stock.InventoryMovement.transaction_id)
     .outerjoin(original, original.id == stock.InventoryTransaction.reverses_id)
     .where(stock.InventoryMovement.business_id == inv.business_id, stock.InventoryMovement.batch_id == batch.id,
            (stock.InventoryTransaction.kind == "damage") | (original.kind == "damage"))).one()
    on_hand = inv.db.scalar(select(func.coalesce(func.sum(stock.StockBalance.on_hand), ZERO)).where(
        stock.StockBalance.business_id == inv.business_id, stock.StockBalance.batch_id == batch.id,
    ))
    output_loss = production.cost if production and production.finalized_on and production.disposition != "pass" else ZERO
    return {
        "batch": view(batch), "production": view(production) if production else None,
        "supplier_receipts": supplier_receipts(inv, batch.id), "upstream": upstream,
        "downstream": [{"output": view(output), "order_reference": reference} for output, reference in downstream],
        "sales": sale_links, "remaining_quantity": on_hand, "sold_quantity": sold, "returned_quantity": returned,
        "damaged_quantity": damaged, "net_revenue": revenue, "net_cost_of_sales": issued_cost - returned_cost,
        "recorded_losses": damaged_value + output_loss,
        "profit": money(revenue - issued_cost + returned_cost - damaged_value - output_loss),
        "as_of": date.isoformat(inv.today),
    }
