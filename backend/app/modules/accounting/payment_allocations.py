"""Unapplied advances and allocations against existing invoices."""
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import func, select

from app.db.model_registry import Account
from app.modules.accounting.models import AdvanceAllocation, PartyAdvance
from app.modules.accounting.service import control_accounts, invalid, liquid_account
from app.modules.inventory.routes import view
from app.modules.master_data.models import CustomerProfile, SupplierProfile
from app.modules.purchases.models import SupplierInvoice
from app.modules.sales.models import SalesInvoice


def allocated(inv, advance):
    return inv.db.scalar(select(func.coalesce(func.sum(AdvanceAllocation.amount), 0)).where(
        AdvanceAllocation.business_id == inv.business_id, AdvanceAllocation.advance_id == advance.id,
        AdvanceAllocation.reversed_on.is_(None),
    ))


def advance_view(inv, advance):
    applied = allocated(inv, advance)
    return {**view(advance), "applied": applied, "unapplied": 0 if advance.reversed_on else advance.amount - applied}


def record_advance(inv, payload):
    from app.modules.sales.service import SalesService

    liquid = liquid_account(inv, payload.liquid_account_id)
    offset = inv.record(Account, payload.advance_account_id)
    sale = payload.direction == "customer"
    profile = inv.db.get(CustomerProfile if sale else SupplierProfile, (inv.business_id, payload.party_id))
    if not profile or not profile.active or profile.archived:
        invalid("Select an active party of the appropriate type")
    if (offset.kind != ("liability" if sale else "asset") or offset.liquid_kind or
            offset.id in control_accounts(inv) or payload.accounting_date > inv.today):
        invalid("Choose a separate advance control account and a valid accounting date")
    if inv.db.scalar(select(PartyAdvance.id).filter_by(
        business_id=inv.business_id, direction=payload.direction, reference=payload.reference,
    )):
        invalid("Advance reference is already in use")
    row = PartyAdvance(id=uuid4(), business_id=inv.business_id, **payload.model_dump())
    row.amount = row.amount.quantize(Decimal("0.01"))
    direction = 1 if sale else -1
    row.journal_id = SalesService(inv).journal(
        "party_advance", row.id, row.accounting_date,
        [(liquid.id, direction * row.amount), (offset.id, -direction * row.amount)], "accounting:post",
    )
    inv.db.add(row)
    return row


def apply_advance(inv, advance, payload):
    from app.modules.sales.service import SalesService

    if advance.reversed_on:
        invalid("A reversed advance cannot be allocated")
    sale = advance.direction == "customer"
    invoice = inv.record(SalesInvoice if sale else SupplierInvoice, payload.invoice_id)
    party = invoice.customer_id if sale else invoice.supplier_id
    posted = invoice.status == "posted" if sale else invoice.posted
    account = invoice.receivable_account_id if sale else invoice.payable_account_id
    service = SalesService(inv)
    if not posted or party != advance.party_id or not account:
        invalid("Advance must be allocated to a posted invoice for the same party")
    latest = latest_activity(inv, advance)
    if not max(latest, invoice.accounting_date) <= payload.accounting_date <= inv.today:
        invalid("Allocation date must be on or after the advance and invoice dates")
    if payload.amount > min(advance.amount - allocated(inv, advance), service.outstanding(invoice),
                            service.outstanding_as_of(invoice, payload.accounting_date)):
        invalid("Allocation exceeds available funds or invoice balance")
    row = AdvanceAllocation(
        id=uuid4(), business_id=inv.business_id, advance_id=advance.id, accounting_date=payload.accounting_date,
        sale_id=invoice.id if sale else None, supplier_invoice_id=invoice.id if not sale else None,
        amount=payload.amount.quantize(Decimal("0.01")),
    )
    direction = 1 if sale else -1
    row.journal_id = service.journal(
        "advance_allocation", row.id, row.accounting_date,
        [(advance.advance_account_id, direction * row.amount), (account, -direction * row.amount)], "accounting:post",
    )
    inv.db.add(row)
    return row


def latest_activity(inv, advance):
    dates = inv.db.execute(select(func.max(AdvanceAllocation.accounting_date), func.max(AdvanceAllocation.reversed_on))
                           .where(AdvanceAllocation.business_id == inv.business_id,
                                  AdvanceAllocation.advance_id == advance.id)).one()
    return max(advance.accounting_date, *(day or advance.accounting_date for day in dates))


def correct_allocation(inv, advance, allocation, payload):
    from app.modules.accounting.schemas import AdvanceAllocationInput
    from app.modules.sales.service import SalesService

    if allocation.advance_id != advance.id or allocation.reversed_on or advance.reversed_on:
        invalid("Select an active allocation on this advance")
    if not latest_activity(inv, advance) <= payload.accounting_date <= inv.today:
        invalid("Correction date must be on or after the latest advance activity")
    sale = advance.direction == "customer"
    invoice = inv.record(SalesInvoice if sale else SupplierInvoice,
                         allocation.sale_id if sale else allocation.supplier_invoice_id)
    control = invoice.receivable_account_id if sale else invoice.payable_account_id
    amount = allocation.amount if sale else -allocation.amount
    allocation.reversal_journal_id = SalesService(inv).journal(
        "advance_allocation_reversal", allocation.id, payload.accounting_date,
        [(control, amount), (advance.advance_account_id, -amount)], "accounting:post",
    )
    allocation.reversed_on = payload.accounting_date
    allocation.reversal_reason = payload.reason
    inv.db.flush()
    if payload.replacement_invoice_id:
        apply_advance(inv, advance, AdvanceAllocationInput(
            invoice_id=payload.replacement_invoice_id, accounting_date=payload.accounting_date, amount=allocation.amount,
        ))
    return allocation


def reverse_advance(inv, advance, payload):
    from app.modules.sales.service import SalesService

    if advance.commercial_note_id:
        invalid("Reverse the originating commercial note to cancel this credit")
    if advance.reversed_on or allocated(inv, advance):
        invalid("Reverse all active allocations before reversing the advance")
    if not latest_activity(inv, advance) <= payload.accounting_date <= inv.today:
        invalid("Reversal date must be on or after the latest advance activity")
    amount = advance.amount if advance.direction == "customer" else -advance.amount
    advance.reversal_journal_id = SalesService(inv).journal(
        "party_advance_reversal", advance.id, payload.accounting_date,
        [(advance.advance_account_id, amount), (advance.liquid_account_id, -amount)], "accounting:post",
    )
    advance.reversed_on = payload.accounting_date
    advance.reversal_reason = payload.reason
    return advance
