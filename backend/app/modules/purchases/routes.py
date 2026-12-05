from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select

from app.auth.dependencies import current_identity, require
from app.modules.inventory.routes import Inventory, Key, named, paginate, view, wire
from app.modules.inventory.schemas import Filters
from app.modules.master_data.models import Party
from app.modules.master_data.repository import lock_business
from app.modules.purchases import models as m, schemas as s
from app.modules.purchases.service import PurchaseService
from app.modules.sales.models import Payment, PaymentAllocation
from app.modules.sales.service import SalesService

router = APIRouter(prefix="/purchases", tags=["Purchases"])
supplier_router = APIRouter(prefix="/suppliers", tags=["Purchases"])
Read = Depends(require("purchases:read"))
Create = Depends(require("purchases:create"))
Update = Depends(require("purchases:update"))
Approve = Depends(require("purchases:approve"))
Post = Depends(require("purchases:post"))
Accounting = Depends(require("accounting:post"))
Pages = Annotated[Filters, Depends()]


def supplier_name(inv, data):
    return {**data, "supplier_name": inv.record(Party, data["supplier_id"]).name}


def show_order(inv, order):
    received = PurchaseService(inv).received(order)
    policy = inv.db.get(m.PurchasePolicy, inv.business_id)
    tolerance = policy.over_receipt_percent if policy else 0
    returned = dict(inv.db.execute(select(m.GoodsReceiptLine.order_line_id, func.sum(m.PurchaseReturnLine.quantity))
        .join(m.PurchaseReturnLine, m.PurchaseReturnLine.receipt_line_id == m.GoodsReceiptLine.id)
        .where(m.PurchaseReturnLine.business_id == inv.business_id, m.GoodsReceiptLine.order_line_id.in_(
            [line.id for line in order.lines],
        )).group_by(m.GoodsReceiptLine.order_line_id)).all())
    lines = []
    for line in order.lines:
        quantity = received.get(line.id, 0)
        lines.append(named(inv, wire({
            **view(line), "received": quantity, "returned": returned.get(line.id, 0), "remaining": max(0, line.base_quantity - quantity),
            "tolerance_remaining": max(0, line.base_quantity * (1 + tolerance / 100) - quantity),
        })))
    return {**supplier_name(inv, named(inv, view(order))), "lines": lines}


def show_receipt(inv, receipt):
    from app.modules.inventory.models import InventoryTransaction

    order = inv.record(m.PurchaseOrder, receipt.order_id)
    transaction = inv.record(InventoryTransaction, receipt.transaction_id)
    matched = dict(inv.db.execute(select(
        m.ReceiptInvoiceMatch.receipt_line_id, func.sum(m.ReceiptInvoiceMatch.base_quantity),
    ).join(m.GoodsReceiptLine, m.GoodsReceiptLine.id == m.ReceiptInvoiceMatch.receipt_line_id).where(
        m.ReceiptInvoiceMatch.business_id == inv.business_id, m.GoodsReceiptLine.receipt_id == receipt.id,
    ).group_by(m.ReceiptInvoiceMatch.receipt_line_id)).all())
    return {
        **supplier_name(inv, {**view(receipt), "supplier_id": order.supplier_id}),
        "order_reference": order.reference, "journal_id": transaction.journal_id,
        "lines": [named(inv, wire({
            **view(line), "unmatched": line.base_quantity - matched.get(line.id, 0)
            - PurchaseService(inv).unbilled_return_totals(line.id)[0],
        })) for line in receipt.lines],
    }


def show_invoice(inv, invoice, *, detail=False):
    service = SalesService(inv)
    payments = [] if not detail else inv.db.scalars(select(Payment).join(
        PaymentAllocation, PaymentAllocation.payment_id == Payment.id,
    ).where(PaymentAllocation.business_id == inv.business_id, PaymentAllocation.supplier_invoice_id == invoice.id))
    adjustment = service.note_adjustment(invoice)
    paid = service.cash_paid(invoice)
    advanced = service.advance_applied(invoice)
    credited, reimbursed = service.return_totals(invoice)
    return wire({
        **supplier_name(inv, view(invoice)), "lines": [view(line) for line in invoice.lines],
        "payments": [view(payment) for payment in payments],
        "paid": paid, "advance_applied": advanced, "credited": credited, "reimbursed": reimbursed,
        "note_adjustment": adjustment,
        "outstanding": invoice.total - paid - advanced - credited + adjustment + reimbursed,
    })


@router.get("/orders", dependencies=[Read])
def orders(inv: Inventory, pages: Pages, q: Annotated[str, Query(max_length=100)] = "", supplier_id: UUID | None = None):
    statement = select(m.PurchaseOrder).where(
        m.PurchaseOrder.business_id == inv.business_id, m.PurchaseOrder.reference.icontains(q, autoescape=True),
    ).order_by(m.PurchaseOrder.created_at.desc(), m.PurchaseOrder.id)
    if supplier_id is not None:
        statement = statement.where(m.PurchaseOrder.supplier_id == supplier_id)
    return paginate(inv, statement, pages, lambda row: show_order(inv, row[0]))


@router.get("/orders/{record_id}", dependencies=[Read])
def order(record_id: UUID, inv: Inventory):
    return show_order(inv, inv.record(m.PurchaseOrder, record_id))


@router.post("/orders", status_code=201, dependencies=[Create])
def create_order(payload: s.Order, inv: Inventory, key: Key):
    row = inv.execute("purchases.order.create", key, payload, m.PurchaseOrder,
                      lambda: PurchaseService(inv).save_order(payload))
    return show_order(inv, row)


@router.patch("/orders/{record_id}", dependencies=[Update])
def edit_order(record_id: UUID, payload: s.Order, inv: Inventory, key: Key):
    row = inv.execute(f"purchases.order.update.{record_id}", key, payload, m.PurchaseOrder,
                      lambda: PurchaseService(inv).save_order(payload, inv.record(m.PurchaseOrder, record_id)))
    return show_order(inv, row)


@router.post("/orders/{record_id}/approve", dependencies=[Approve])
def approve(record_id: UUID, inv: Inventory, key: Key):
    row = inv.execute(f"purchases.order.approve.{record_id}", key, None, m.PurchaseOrder,
                      lambda: PurchaseService(inv).approve(inv.record(m.PurchaseOrder, record_id)))
    return show_order(inv, row)


@router.get("/receipts", dependencies=[Read])
def receipts(inv: Inventory, pages: Pages, supplier_id: UUID | None = None):
    statement = select(m.GoodsReceipt).where(m.GoodsReceipt.business_id == inv.business_id).order_by(
        m.GoodsReceipt.created_at.desc(), m.GoodsReceipt.id,
    )
    if supplier_id is not None:
        statement = statement.join(m.PurchaseOrder, m.GoodsReceipt.order_id == m.PurchaseOrder.id).where(
            m.PurchaseOrder.supplier_id == supplier_id,
        )
    return paginate(inv, statement, pages, lambda row: show_receipt(inv, row[0]))


@router.get("/receipts/{record_id}", dependencies=[Read])
def receipt(record_id: UUID, inv: Inventory):
    return show_receipt(inv, inv.record(m.GoodsReceipt, record_id))


@router.post("/receipts", status_code=201, dependencies=[Post, Accounting])
def receive(payload: s.Receipt, inv: Inventory, key: Key, identity=Post):
    row = inv.execute("purchases.receipt.post", key, payload, m.GoodsReceipt,
                      lambda: PurchaseService(inv).receive(payload, approve_extras="purchases:approve" in identity.permissions))
    return show_receipt(inv, row)


@router.get("/invoices", dependencies=[Read])
def invoices(inv: Inventory, pages: Pages, supplier_id: UUID | None = None):
    statement = select(m.SupplierInvoice).where(m.SupplierInvoice.business_id == inv.business_id).order_by(
        m.SupplierInvoice.created_at.desc(), m.SupplierInvoice.id,
    )
    if supplier_id is not None:
        statement = statement.where(m.SupplierInvoice.supplier_id == supplier_id)
    return paginate(inv, statement, pages, lambda row: show_invoice(inv, row[0]))


@router.get("/invoices/{record_id}", dependencies=[Read])
def invoice(record_id: UUID, inv: Inventory):
    return show_invoice(inv, inv.record(m.SupplierInvoice, record_id), detail=True)


@router.post("/invoices", status_code=201, dependencies=[Create])
def create_invoice(payload: s.Invoice, inv: Inventory, key: Key, identity=Create):
    row = inv.execute("purchases.invoice.create", key, payload, m.SupplierInvoice,
                      lambda: PurchaseService(inv).create_invoice(payload, allow_discount="purchases:approve" in identity.permissions))
    return show_invoice(inv, row)


@router.post("/invoices/{record_id}/post", dependencies=[Post, Accounting])
def post_invoice(record_id: UUID, inv: Inventory, key: Key):
    row = inv.execute(f"purchases.invoice.post.{record_id}", key, None, m.SupplierInvoice,
                      lambda: PurchaseService(inv).post_invoice(inv.record(m.SupplierInvoice, record_id)))
    return show_invoice(inv, row)


@router.get("/policy", dependencies=[Read])
def policy(inv: Inventory):
    row = inv.db.get(m.PurchasePolicy, inv.business_id)
    return view(row) if row else {}


@router.put("/policy", dependencies=[Depends(require("settings:update")), Accounting])
def configure(payload: s.Policy, inv: Inventory):
    lock_business(inv.db, inv.business_id)
    row = PurchaseService(inv).configure(payload)
    inv.db.flush()
    return view(row)


@supplier_router.get("/{supplier_id}/transactions", dependencies=[Read, Depends(require("suppliers:read"))])
def supplier_transactions(supplier_id: UUID, inv: Inventory, pages: Pages):
    inv.record(Party, supplier_id)
    return {
        "receipts": receipts(inv, pages, supplier_id),
        "invoices": invoices(inv, pages, supplier_id),
    }


def return_view(record):
    return {**view(record), "lines": [view(line) for line in record.lines]}


@router.get("/returns", dependencies=[Depends(require("returns_adjustments:read"))])
def purchase_returns(inv: Inventory, pages: Pages):
    statement = select(m.PurchaseReturn).filter_by(business_id=inv.business_id).order_by(
        m.PurchaseReturn.created_at.desc(), m.PurchaseReturn.id,
    )
    return paginate(inv, statement, pages, lambda row: return_view(row[0]))


@router.get("/returns/{record_id}", dependencies=[Depends(require("returns_adjustments:read"))])
def purchase_return(record_id: UUID, inv: Inventory):
    return return_view(inv.record(m.PurchaseReturn, record_id))


@router.post("/returns", status_code=201, dependencies=[Depends(require("returns_adjustments:post")), Read])
def return_invoice(payload: s.Return, inv: Inventory, key: Key, identity=Depends(current_identity)):
    if payload.reimbursement_payment_id and "returns_adjustments:reverse" not in identity.permissions:
        raise HTTPException(403, "Reimbursement approval permission required")
    record = inv.execute("purchases.return.post", key, payload, m.PurchaseReturn, lambda: PurchaseService(inv).return_invoice(
        inv.record(m.SupplierInvoice, payload.invoice_id), payload,
    ))
    return return_view(record)


@router.post("/returns/receipt", status_code=201, dependencies=[Depends(require("returns_adjustments:post")), Read])
def return_receipt(payload: s.ReceiptReturn, inv: Inventory, key: Key):
    record = inv.execute("purchases.receipt.return", key, payload, m.PurchaseReturn,
                         lambda: PurchaseService(inv).return_receipt(payload))
    return return_view(record)
