from html import escape
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from sqlalchemy import select

from app.auth.dependencies import current_identity, require
from app.modules.audit_logs.service import audit
from app.modules.inventory.models import InventoryMovement
from app.modules.inventory.routes import Filters, Inventory, Key, named, paginate, view, wire
from app.modules.inventory.schemas import Document
from app.modules.master_data.models import Party
from app.modules.master_data.repository import lock_business
from app.modules.purchases.models import SupplierInvoice
from app.modules.sales import models as m, schemas as s
from app.modules.sales.service import SalesService

router = APIRouter(prefix="/sales", tags=["Sales"])
payments = APIRouter(prefix="/payments", tags=["Payments"])
customers = APIRouter(prefix="/customers", tags=["Sales"])
Read = Depends(require("sales:read"))
Configure = [Depends(require("settings:update")), Depends(require("accounting:post"))]


def invoice_view(inv, invoice, *, detail=False):
    service = SalesService(inv)
    adjustment = service.note_adjustment(invoice)
    paid = service.cash_paid(invoice)
    advanced = service.advance_applied(invoice)
    credited, refunded = service.return_totals(invoice)
    data = {
        **view(invoice), "paid": paid, "advance_applied": advanced, "credited": credited, "refunded": refunded,
        "note_adjustment": adjustment,
        "outstanding": invoice.total - paid - advanced - credited + adjustment + refunded,
    }
    if detail:
        allocations = inv.db.execute(select(m.SalesAllocation, InventoryMovement).join(
            InventoryMovement, InventoryMovement.id == m.SalesAllocation.movement_id,
        ).join(m.SalesInvoiceLine, m.SalesInvoiceLine.id == m.SalesAllocation.invoice_line_id).where(
            m.SalesAllocation.business_id == inv.business_id, m.SalesInvoiceLine.invoice_id == invoice.id,
        )).all()
        by_line = {}
        for allocation, movement in allocations:
            by_line.setdefault(allocation.invoice_line_id, []).append({
                "id": allocation.id, "quantity": -movement.quantity, "batch_id": movement.batch_id,
            })
        data["lines"] = [
            {**view(line), "profit": line.subtotal - line.cost if invoice.status == "posted" else None,
             "allocations": by_line.get(line.id, [])}
            for line in invoice.lines
        ]
        data["payments"] = [
            view(payment) for payment in inv.db.scalars(select(m.Payment).join(
                m.PaymentAllocation, m.PaymentAllocation.payment_id == m.Payment.id,
            ).where(m.PaymentAllocation.business_id == inv.business_id, m.PaymentAllocation.sale_id == invoice.id))
        ]
        data["profit"] = invoice.subtotal - invoice.cost if invoice.status == "posted" else None
    return wire(named(inv, data))


@router.get("/invoices", dependencies=[Read])
def invoices(inv: Inventory, filters: Filters, q: str = "", customer_id: UUID | None = None):
    statement = select(m.SalesInvoice).where(
        m.SalesInvoice.business_id == inv.business_id,
        m.SalesInvoice.reference.icontains(q, autoescape=True),
    ).order_by(m.SalesInvoice.created_at.desc(), m.SalesInvoice.id)
    if customer_id:
        statement = statement.where(m.SalesInvoice.customer_id == customer_id)
    if filters.product_id:
        statement = statement.where(m.SalesInvoice.lines.any(m.SalesInvoiceLine.product_id == filters.product_id))
    return paginate(inv, statement, filters, lambda row: invoice_view(inv, row[0]))


@router.get("/invoices/{record_id}", dependencies=[Read])
def invoice(record_id: UUID, inv: Inventory):
    return invoice_view(inv, inv.record(m.SalesInvoice, record_id), detail=True)


@router.post("/invoices", status_code=201)
def create_invoice(payload: s.SalesInvoiceInput, inv: Inventory, key: Key, identity=Depends(require("sales:create"))):
    row = inv.execute("sales.invoice.create", key, payload, m.SalesInvoice, lambda: SalesService(inv).draft(
        payload, allow_discount="sales:approve" in identity.permissions,
    ))
    return invoice_view(inv, row, detail=True)


@router.post("/invoices/{record_id}/post", dependencies=[Depends(require("sales:post"))])
def post_invoice(record_id: UUID, inv: Inventory, key: Key):
    row = inv.execute(f"sales.invoice.post.{record_id}", key, None, m.SalesInvoice, lambda: SalesService(inv).post(
        inv.record(m.SalesInvoice, record_id), "sales:post",
    ))
    return invoice_view(inv, row, detail=True)


@router.post("/checkout", status_code=201)
def checkout(payload: s.CheckoutInput, inv: Inventory, key: Key, identity=Depends(require("pos:post"))):
    service = SalesService(inv)

    def apply():
        invoice = service.draft(payload, allow_discount="sales:approve" in identity.permissions)
        return service.post(invoice, "pos:post", payload.payment)

    row = inv.execute("sales.checkout", key, payload, m.SalesInvoice, apply)
    return invoice_view(inv, row, detail=True)


@router.get("/invoices/{record_id}/print", response_class=HTMLResponse, dependencies=[Read])
def print_invoice(record_id: UUID, inv: Inventory):
    data = invoice_view(inv, inv.record(m.SalesInvoice, record_id), detail=True)
    cells = ("product_name", "quantity", "unit_price", "discount", "subtotal", "tax")
    rows = "".join("<tr>" + "".join(f"<td>{escape(str(line[key]))}</td>" for key in cells) + "</tr>"
                   for line in data["lines"])
    reference = escape(data["reference"])
    customer = escape(data["customer_name"] or "Walk-in")
    return HTMLResponse(f"""<!doctype html><html lang="en"><meta charset="utf-8">
<title>Invoice {reference}</title>
<style>
body{{font:16px system-ui;margin:2rem;color:#172b38}} table{{border-collapse:collapse;width:100%}}
td,th{{padding:.5rem;text-align:left;border-bottom:1px solid #aaa}} dt{{font-weight:bold}}
</style>
<h1>Invoice {reference}</h1><p>{customer} · {data["accounting_date"]} · {data["status"]}</p>
<table><thead><tr><th>Product</th><th>Quantity</th><th>Base unit price</th><th>Discount</th>
<th>Net</th><th>Tax</th></tr></thead><tbody>{rows}</tbody></table>
<dl><dt>Total</dt><dd>{data["currency"]} {data["total"]}</dd><dt>Received</dt><dd>{data["paid"]}</dd>
<dt>Commercial note adjustments</dt><dd>{data["note_adjustment"]}</dd><dt>Applied advances</dt><dd>{data["advance_applied"]}</dd><dt>Credited</dt><dd>{data["credited"]}</dd><dt>Refunded</dt><dd>{data["refunded"]}</dd><dt>Outstanding</dt><dd>{data["outstanding"]}</dd></dl></html>""")


@router.get("/policy", dependencies=Configure)
def policy(inv: Inventory):
    row = inv.db.get(m.SalesPolicy, inv.business_id)
    return view(row) if row else {}


@router.put("/policy", dependencies=Configure)
def configure_policy(payload: s.SalesPolicyInput, inv: Inventory):
    lock_business(inv.db, inv.business_id)
    row = SalesService(inv).configure(payload)
    audit(inv.db, inv.business_id, inv.actor_id, "sales.policy.update", inv.business_id, inv.request_id)
    inv.db.flush()
    return view(row)


@payments.get("/methods")
def methods(inv: Inventory, identity=Depends(current_identity)):
    if not identity.permissions.intersection({"sales:read", "purchases:read", "pos:read", "cash_bank:read"}):
        raise HTTPException(403, "Permission denied")
    rows = inv.db.scalars(select(m.PaymentMethod).filter_by(business_id=inv.business_id).order_by(m.PaymentMethod.name))
    return [view(row) for row in rows]


@payments.put("/methods", dependencies=Configure)
def save_method(payload: s.PaymentMethodInput, inv: Inventory):
    lock_business(inv.db, inv.business_id)
    SalesService(inv).validate_account(payload.account_id, "asset")
    row = inv.db.scalar(select(m.PaymentMethod).filter_by(business_id=inv.business_id, name=payload.name))
    if row is None:
        row = m.PaymentMethod(business_id=inv.business_id, **payload.model_dump())
        inv.db.add(row)
    else:
        row.account_id = payload.account_id
        row.active = payload.active
    inv.db.flush()
    audit(inv.db, inv.business_id, inv.actor_id, "payments.method.update", row.id, inv.request_id)
    return view(row)


@payments.post("", status_code=201)
def settle(payload: s.PaymentInput, inv: Inventory, key: Key, identity=Depends(current_identity)):
    permission = "sales:post" if payload.invoice_type == "sale" else "purchases:post"
    if "cash_bank:post" in identity.permissions:
        permission = "cash_bank:post"
    if permission not in identity.permissions:
        raise HTTPException(403, "Permission denied")
    model = m.SalesInvoice if payload.invoice_type == "sale" else SupplierInvoice
    payment = inv.execute("payments.post", key, payload, m.Payment, lambda: SalesService(inv).settle(
        inv.record(model, payload.invoice_id), payload, payload.accounting_date, permission,
    ))
    return view(payment)


@customers.get("/{customer_id}/transactions", dependencies=[Read, Depends(require("customers:read"))])
def customer_transactions(customer_id: UUID, inv: Inventory, filters: Filters):
    inv.record(Party, customer_id)
    return invoices(inv, filters, customer_id=customer_id)


def returned_view(row):
    return {**view(row), "lines": [view(line) for line in row.lines]}


@router.get("/returns", dependencies=[Depends(require("returns_adjustments:read"))])
def returns(inv: Inventory, filters: Filters):
    statement = select(m.SalesReturn).filter_by(business_id=inv.business_id).order_by(
        m.SalesReturn.created_at.desc(), m.SalesReturn.id,
    )
    return paginate(inv, statement, filters, lambda row: returned_view(row[0]))


@router.get("/returns/{record_id}", dependencies=[Depends(require("returns_adjustments:read"))])
def get_return(record_id: UUID, inv: Inventory):
    return returned_view(inv.record(m.SalesReturn, record_id))


@router.post("/returns", status_code=201, dependencies=[Depends(require("returns_adjustments:post"))])
def return_sale(payload: s.SalesReturnInput, inv: Inventory, key: Key, identity=Depends(current_identity)):
    if payload.refund_payment_id and "returns_adjustments:reverse" not in identity.permissions:
        raise HTTPException(403, "Refund approval permission required")
    row = inv.execute("sales.return.post", key, payload, m.SalesReturn, lambda: SalesService(inv).return_sale(
        inv.record(m.SalesInvoice, payload.invoice_id), payload, payload.lines, refund_payment_id=payload.refund_payment_id,
    ))
    return returned_view(row)


@router.post("/invoices/{record_id}/reverse", dependencies=[Depends(require("sales:reverse"))])
def reverse(record_id: UUID, payload: Document, inv: Inventory, key: Key):
    row = inv.execute(f"sales.invoice.reverse.{record_id}", key, payload, m.SalesReturn, lambda: SalesService(inv).return_sale(
        inv.record(m.SalesInvoice, record_id), payload, [], cancellation=True,
    ))
    return returned_view(row)


def sales_operator(identity=Depends(current_identity)):
    if not identity.permissions.intersection({"sales:read", "pos:read"}):
        raise HTTPException(403, "Permission denied")
    return identity


@router.get("/warehouse-options", dependencies=[Depends(sales_operator)])
def warehouse_options(inv: Inventory, filters: Filters, q: str = ""):
    from app.modules.master_data.models import Warehouse

    statement = select(Warehouse).where(
        Warehouse.business_id == inv.business_id, Warehouse.active.is_(True),
        Warehouse.name.icontains(q, autoescape=True) | Warehouse.code.icontains(q, autoescape=True),
    ).order_by(Warehouse.name, Warehouse.id)
    return paginate(inv, statement, filters, lambda row: {"id": row[0].id, "name": row[0].name})


@router.get("/batch-options", dependencies=[Depends(sales_operator)])
def batch_options(inv: Inventory, filters: Filters, q: str = ""):
    from app.modules.inventory.models import Batch

    statement = select(Batch).where(
        Batch.business_id == inv.business_id, Batch.product_id == filters.product_id,
        Batch.status == "eligible", (Batch.expiry_date.is_(None) | (Batch.expiry_date >= inv.today)),
        Batch.code.icontains(q, autoescape=True),
    ).order_by(Batch.code, Batch.id)
    return paginate(inv, statement, filters, lambda row: {
        "id": row[0].id, "code": row[0].code, "effective_status": "eligible",
    })


@router.get("/availability", dependencies=[Depends(sales_operator)])
def availability(inv: Inventory, product_id: UUID, warehouse_id: UUID):
    product = inv.product(product_id)
    inv.warehouse(warehouse_id)
    return wire({
        "available": inv.available(product_id, warehouse_id),
        "retail_price": product.retail_price, "wholesale_price": product.wholesale_price,
        "minimum_selling_price": product.minimum_selling_price, "currency": inv.settings.currency,
    })


@router.get("/customer-credit/{customer_id}", dependencies=[Depends(sales_operator), Depends(require("customers:read"))])
def customer_credit(customer_id: UUID, inv: Inventory):
    return wire({"available": SalesService(inv).credit_available(customer_id), "currency": inv.settings.currency})
