from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import select

from app.auth.dependencies import require
from app.modules.credit_debit import schemas as s
from app.modules.credit_debit.models import CommercialNote
from app.modules.credit_debit.service import make_note, reverse_note
from app.modules.inventory.routes import Filters, Inventory, Key, paginate, view
from app.modules.purchases.models import SupplierInvoice
from app.modules.sales.models import SalesInvoice

router = APIRouter(prefix="/commercial-notes", tags=["Commercial notes"])
Read = Depends(require("credit_debit:read"))
Posting = Depends(require("accounting:post"))


@router.get("", dependencies=[Read])
def notes(inv: Inventory, filters: Filters):
    query = select(CommercialNote).filter_by(business_id=inv.business_id).order_by(
        CommercialNote.accounting_date.desc(), CommercialNote.id,
    )
    return paginate(inv, query, filters, lambda row: view(row[0]))


@router.get("/invoice-options/{kind}", dependencies=[Depends(require("credit_debit:post"))])
def invoice_options(kind: Literal["sale", "purchase"], inv: Inventory, filters: Filters, q: str = ""):
    model = SalesInvoice if kind == "sale" else SupplierInvoice
    selection = (model.status == "posted", model.customer_id.is_not(None), model.price_type != "opening") if kind == "sale" else (
        model.posted.is_(True), model.source_kind != "opening",
    )
    query = select(model).where(model.business_id == inv.business_id, *selection,
                                model.reference.icontains(q, autoescape=True)).order_by(model.reference, model.id)
    return paginate(inv, query, filters, lambda row: {"id": row[0].id, "reference": row[0].reference})


@router.get("/{record_id}", dependencies=[Read])
def note(record_id: UUID, inv: Inventory):
    row = inv.record(CommercialNote, record_id)
    reversal = inv.db.scalar(select(CommercialNote.id).filter_by(business_id=inv.business_id, reverses_id=row.id))
    return {**view(row), "reversed_by_id": reversal}


@router.post("", status_code=201, dependencies=[Posting, Depends(require("credit_debit:post"))])
def post_note(payload: s.NoteInput, inv: Inventory, key: Key):
    row = inv.execute("commerce.note.post", key, payload, CommercialNote, lambda: make_note(inv, payload))
    return view(row)


@router.post("/{record_id}/reverse", dependencies=[Posting, Depends(require("credit_debit:reverse"))])
def reverse(record_id: UUID, payload: s.NoteReversalInput, inv: Inventory, key: Key):
    row = inv.execute(f"commerce.note.reverse.{record_id}", key, payload, CommercialNote,
                      lambda: reverse_note(inv, inv.record(CommercialNote, record_id), payload))
    return view(row)
