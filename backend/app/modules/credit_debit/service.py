"""Standalone price adjustments and noncash party credits."""
from uuid import uuid4

from sqlalchemy import func, select

from app.db.model_registry import Account, JournalEntryLine
from app.modules.accounting.models import PartyAdvance
from app.modules.accounting.payment_allocations import allocated, latest_activity
from app.modules.accounting.service import control_accounts, invalid
from app.modules.credit_debit.models import CommercialNote
from app.modules.inventory.service import ZERO, money
from app.modules.purchases.models import PurchaseReturn, PurchaseReturnLine, SupplierInvoice
from app.modules.sales.models import SalesInvoice, SalesReturn
from app.modules.sales.service import SalesService


def invoice_for(inv, invoice_id, sales):
    invoice = inv.record(SalesInvoice if sales else SupplierInvoice, invoice_id)
    if sales:
        if invoice.status != "posted" or invoice.price_type == "opening" or not invoice.customer_id:
            invalid("Select a posted sale for an identified customer")
    elif not invoice.posted or invoice.source_kind == "opening":
        invalid("Select a posted supplier invoice")
    return invoice


def tax_snapshot(inv, invoice, sales):
    if not sales:
        return invoice.tax_account_id, invoice.tax_rate
    account = inv.db.scalar(select(JournalEntryLine.account_id).join(
        Account, Account.id == JournalEntryLine.account_id,
    ).where(JournalEntryLine.business_id == inv.business_id, JournalEntryLine.entry_id == invoice.journal_id,
            JournalEntryLine.credit > ZERO, Account.kind == "liability"))
    return account, invoice.lines[0].tax_rate if invoice.lines else ZERO


def reference_available(inv, number):
    if inv.db.scalar(select(CommercialNote.id).filter_by(business_id=inv.business_id, number=number)):
        invalid("The commercial note number is already in use")


def usable_credit_account(inv, account_id, sales):
    if not account_id:
        invalid("Choose a separate party credit account for the unapplied amount")
    account = SalesService(inv).validate_account(account_id, "liability" if sales else "asset")
    if account.liquid_kind or account_id in control_accounts(inv):
        invalid("Party credits require a separate noncash account outside operational controls")
    return account.id


def remaining_creditable_amount(inv, invoice, sales):
    target = CommercialNote.sale_id if sales else CommercialNote.supplier_invoice_id
    # Reversals have the opposite kind. Count total notes, including amounts transferred to party credit.
    increase = "debit" if sales else "credit"
    from sqlalchemy import case
    notes, taxes = inv.db.execute(select(
        func.coalesce(func.sum(case(
            (CommercialNote.kind == increase, CommercialNote.net + CommercialNote.tax),
            else_=-(CommercialNote.net + CommercialNote.tax),
        )), ZERO),
        func.coalesce(func.sum(case((CommercialNote.kind == increase, CommercialNote.tax), else_=-CommercialNote.tax)), ZERO),
    ).where(CommercialNote.business_id == inv.business_id, target == invoice.id)).one()
    if sales:
        returns, return_tax = inv.db.execute(select(
            func.coalesce(func.sum(SalesReturn.subtotal + SalesReturn.tax), ZERO),
            func.coalesce(func.sum(SalesReturn.tax), ZERO),
        ).where(SalesReturn.business_id == inv.business_id, SalesReturn.invoice_id == invoice.id)).one()
    else:
        returns = inv.db.scalar(select(func.coalesce(func.sum(PurchaseReturn.total), ZERO)).where(
            PurchaseReturn.business_id == inv.business_id, PurchaseReturn.invoice_id == invoice.id,
        ))
        return_tax = inv.db.scalar(select(func.coalesce(func.sum(PurchaseReturnLine.tax), ZERO)).join(
            PurchaseReturn, PurchaseReturn.id == PurchaseReturnLine.return_id,
        ).where(PurchaseReturn.business_id == inv.business_id, PurchaseReturn.invoice_id == invoice.id))
    return invoice.total + notes - returns, invoice.tax + taxes - return_tax


def make_note(inv, payload):
    sales = payload.invoice_type == "sale"
    invoice = invoice_for(inv, payload.invoice_id, sales)
    if not invoice.accounting_date <= payload.accounting_date <= inv.today:
        invalid("Note date must be on or after the invoice date and cannot be in the future")
    reference_available(inv, payload.number)
    adjustment = SalesService(inv).validate_account(payload.adjustment_account_id, "income" if sales else "expense")
    if adjustment.id in control_accounts(inv):
        invalid("Use a separate income or expense account for the adjustment")
    tax_account, rate = tax_snapshot(inv, invoice, sales) if payload.use_original_tax else (None, ZERO)
    net = money(payload.net)
    tax = money(net * rate / 100)
    if tax and not tax_account:
        invalid("The original invoice has no tax account for this adjustment")
    total = money(net + tax)
    increase = payload.kind == ("debit" if sales else "credit")
    service = SalesService(inv)
    credit_account = None
    unapplied = ZERO
    if increase:
        change = total
        if sales and total > service.credit_available(invoice.customer_id):
            invalid("The debit note would exceed the customer credit limit")
    else:
        capacity, tax_capacity = remaining_creditable_amount(inv, invoice, sales)
        if total > capacity or tax > max(ZERO, tax_capacity):
            invalid("The note exceeds the remaining original invoice value or tax")
        available = min(service.outstanding(invoice), service.outstanding_as_of(invoice, payload.accounting_date))
        applied = min(total, max(ZERO, available))
        change = -applied
        unapplied = total - applied
        if unapplied:
            credit_account = usable_credit_account(inv, payload.credit_account_id, sales)
    row = CommercialNote(
        id=uuid4(), business_id=inv.business_id, sale_id=invoice.id if sales else None,
        supplier_invoice_id=invoice.id if not sales else None, adjustment_account_id=adjustment.id,
        tax_account_id=tax_account, number=payload.number, kind=payload.kind, accounting_date=payload.accounting_date,
        reason=payload.reason, net=net, tax=tax, balance_change=money(change or ZERO), unapplied=money(unapplied),
    )
    control = invoice.receivable_account_id if sales else invoice.payable_account_id
    sign = 1 if sales else -1
    offset = -sign if increase else sign
    row.journal_id = service.journal("commercial_note", row.id, row.accounting_date, [
        (control, sign * change), (adjustment.id, offset * net), (tax_account, offset * tax),
        (credit_account, -sign * unapplied),
    ], "accounting:post")
    inv.db.add(row)
    inv.db.flush()
    if unapplied:
        inv.db.add(PartyAdvance(
            business_id=inv.business_id, direction="customer" if sales else "supplier",
            party_id=invoice.customer_id if sales else invoice.supplier_id,
            advance_account_id=credit_account, commercial_note_id=row.id, journal_id=row.journal_id,
            reference=f"NOTE-{row.id}", accounting_date=row.accounting_date, amount=unapplied,
        ))
    return row


def reverse_note(inv, original, payload):
    if original.reverses_id or inv.db.scalar(select(CommercialNote.id).filter_by(
        business_id=inv.business_id, reverses_id=original.id,
    )):
        invalid("Only an unreversed original note may be reversed")
    if not original.accounting_date <= payload.accounting_date <= inv.today:
        invalid("Reversal date must be on or after the note date and cannot be in the future")
    reference_available(inv, payload.number)
    sales = original.sale_id is not None
    invoice = invoice_for(inv, original.sale_id if sales else original.supplier_invoice_id, sales)
    service = SalesService(inv)
    if original.balance_change > min(service.outstanding(invoice), service.outstanding_as_of(invoice, payload.accounting_date)):
        invalid("Remove related settlements before reversing this note")
    credit = inv.db.scalar(select(PartyAdvance).filter_by(business_id=inv.business_id, commercial_note_id=original.id))
    if credit and (allocated(inv, credit) or latest_activity(inv, credit) > payload.accounting_date):
        invalid("Correct active credit allocations before reversing the originating note")
    lines = inv.db.scalars(select(JournalEntryLine).filter_by(business_id=inv.business_id, entry_id=original.journal_id))
    row = CommercialNote(
        id=uuid4(), business_id=inv.business_id, sale_id=original.sale_id, supplier_invoice_id=original.supplier_invoice_id,
        adjustment_account_id=original.adjustment_account_id, tax_account_id=original.tax_account_id,
        reverses_id=original.id, number=payload.number, accounting_date=payload.accounting_date,
        reason=payload.reason, kind="debit" if original.kind == "credit" else "credit", net=original.net, tax=original.tax,
        balance_change=money(-original.balance_change if original.balance_change else ZERO), unapplied=original.unapplied,
    )
    row.journal_id = service.journal("commercial_note_reversal", row.id, row.accounting_date, [
        (line.account_id, line.credit - line.debit) for line in lines
    ], "accounting:post")
    inv.db.add(row)
    if credit:
        credit.reversed_on = row.accounting_date
        credit.reversal_journal_id = row.journal_id
        credit.reversal_reason = row.reason
    return row
