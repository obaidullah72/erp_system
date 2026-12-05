from datetime import date, timedelta
from decimal import Decimal
from hashlib import sha256
from typing import Literal
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import select

from app.auth.dependencies import require
from app.db.model_registry import Account, JournalEntry, JournalEntryLine
from app.modules.accounting import schemas as s
from app.modules.accounting.ledger import ledger_book, open_items, operational_controls, party_movements, statement
from app.modules.accounting.models import AccountingDocument, AdvanceAllocation, BankImport, BankMatch, BankMatchGroup, ExpenseAttachment, FiscalPeriod, PartyAdvance, Reconciliation, ReminderDelivery, ReminderRule
from app.modules.accounting.payment_allocations import advance_view, apply_advance, record_advance
from app.modules.accounting.reconciliation import bank_import, daily_cash_closing, group_view, import_view, match_bank_line, match_group
from app.modules.accounting.service import (
    account_rows, change_period, create_document, create_period, invalid, ledger_balance,
    liquid_account, post_document, reconcile, reconciliation_view, save_account,
)
from app.modules.inventory.routes import Filters, Inventory, Key, paginate, view, wire
from app.modules.master_data.models import Party
from app.modules.master_data.repository import lock_business
from app.modules.audit_logs.service import audit

router = APIRouter(prefix="/accounting", tags=["Accounting"])
expenses = APIRouter(prefix="/expenses", tags=["Expenses"])
customers = APIRouter(prefix="/customers", tags=["Accounting"])
suppliers = APIRouter(prefix="/suppliers", tags=["Accounting"])
Posting = Depends(require("accounting:post"))
CashRead = Depends(require("cash_bank:read"))


def account_view(inv, row):
    parent = inv.db.get(Account, row.parent_id) if row.parent_id else None
    return {**view(row), "parent_label": f"{parent.code} · {parent.name}" if parent else None}


@router.get("/accounts", dependencies=[Depends(require("chart_of_accounts:read"))])
def accounts(inv: Inventory, filters: Filters, q: str = ""):
    query = account_rows(inv).where(Account.code.icontains(q, autoescape=True) |
                                    Account.name.icontains(q, autoescape=True)).order_by(Account.code)
    return paginate(inv, query, filters, lambda row: account_view(inv, row[0]))


@router.get("/accounts/{record_id}", dependencies=[Depends(require("chart_of_accounts:read"))])
def account(record_id: UUID, inv: Inventory):
    return account_view(inv, inv.record(Account, record_id))


@router.post("/accounts", status_code=201, dependencies=[Depends(require("chart_of_accounts:create"))])
def add_account(payload: s.LedgerAccountInput, inv: Inventory, key: Key):
    return view(inv.execute("accounting.account.create", key, payload, Account, lambda: save_account(inv, payload)))


@router.patch("/accounts/{record_id}", dependencies=[Depends(require("chart_of_accounts:update"))])
def edit_account(record_id: UUID, payload: s.LedgerAccountInput, inv: Inventory, key: Key):
    return view(inv.execute(f"accounting.account.update.{record_id}", key, payload, Account,
                            lambda: save_account(inv, payload, inv.record(Account, record_id))))


def documents(inv, filters, kinds):
    query = select(AccountingDocument).where(
        AccountingDocument.business_id == inv.business_id, AccountingDocument.kind.in_(kinds),
    ).order_by(AccountingDocument.accounting_date.desc(), AccountingDocument.id)
    return paginate(inv, query, filters, lambda row: view(row[0]))


@router.get("/journals", dependencies=[Depends(require("accounting:read"))])
def journals(inv: Inventory, filters: Filters):
    return documents(inv, filters, ["manual", "opening"])


@router.get("/journals/{record_id}", dependencies=[Depends(require("accounting:read"))])
def journal(record_id: UUID, inv: Inventory):
    row = inv.record(AccountingDocument, record_id)
    if row.kind not in {"manual", "opening"}:
        invalid("This document is not a manual or opening journal")
    return view(row)


@router.get("/posted-journals", dependencies=[Depends(require("accounting:read"))])
def posted_journals(inv: Inventory, filters: Filters):
    query = select(JournalEntry).filter_by(business_id=inv.business_id).order_by(
        JournalEntry.accounting_date.desc(), JournalEntry.created_at.desc(), JournalEntry.id,
    )
    return paginate(inv, query, filters, lambda row: view(row[0]))


@router.get("/posted-journals/{record_id}", dependencies=[Depends(require("accounting:read"))])
def posted_journal(record_id: UUID, inv: Inventory):
    row = inv.record(JournalEntry, record_id)
    lines = inv.db.scalars(select(JournalEntryLine).filter_by(business_id=inv.business_id, entry_id=row.id))
    return {**view(row), "lines": [view(line) for line in lines]}


@router.post("/journals", status_code=201, dependencies=[Depends(require("accounting:create"))])
def create_journal(payload: s.JournalDraft, inv: Inventory, key: Key):
    return view(inv.execute("accounting.journal.create", key, payload, AccountingDocument,
                            lambda: create_document(inv, payload, payload.lines, payload.kind)))


def workflow_record(inv, record_id, kinds):
    record = inv.record(AccountingDocument, record_id)
    if record.kind not in kinds:
        invalid("Document does not belong to this workflow")
    return record


@router.post("/journals/{record_id}/post", dependencies=[Posting])
def finalize_journal(record_id: UUID, inv: Inventory, key: Key):
    return view(inv.execute(f"accounting.journal.post.{record_id}", key, None, AccountingDocument,
                            lambda: post_document(inv, workflow_record(inv, record_id, {"manual", "opening"}))))


@router.post("/journals/{record_id}/reverse", dependencies=[Posting, Depends(require("accounting:reverse"))])
def reverse_journal(record_id: UUID, payload: s.JournalReversalInput, inv: Inventory, key: Key):
    return view(inv.execute(f"accounting.journal.reverse.{record_id}", key, payload, AccountingDocument,
                            lambda: post_document(inv, workflow_record(inv, record_id, {"manual", "opening"}), reversal=payload)))


@router.get("/general-ledger", dependencies=[Depends(require("general_ledger:read"))])
def general_ledger(inv: Inventory, filters: Filters, account_id: UUID | None = None,
                   from_date: date | None = None, as_of: date | None = None):
    return wire(ledger_book(inv, from_date, as_of or inv.today, filters, account_id))


@router.get("/cash-bank-books/{kind}", dependencies=[CashRead])
def cash_bank_books(kind: Literal["cash", "bank"], inv: Inventory, filters: Filters, account_id: UUID | None = None,
                    from_date: date | None = None, as_of: date | None = None):
    return wire(ledger_book(inv, from_date, as_of or inv.today, filters, account_id, kind))


@router.get("/statements/{kind}", dependencies=[Depends(require("financial_statements:read"))])
def statements(kind: Literal["trial-balance", "profit-loss", "balance-sheet", "cash-flow"], inv: Inventory,
               from_date: date | None = None, as_of: date | None = None):
    day = as_of or inv.today
    data = statement(inv, kind, from_date, day)
    if kind in {"trial-balance", "balance-sheet"}:
        data["control_reconciliation"] = operational_controls(inv, day)
    return wire(data)


def outstanding(inv, as_of, sales, party_id=None):
    day = as_of or inv.today
    result = open_items(inv, day, sales=sales, party_id=party_id, include_settled=party_id is not None)
    controls = result.pop("controls")
    if party_id is not None:
        result["movements"] = party_movements(inv, party_id, day, sales=sales)
    else:
        from app.modules.sales.models import SalesPolicy
        from app.modules.purchases.models import PurchasePolicy
        policy = inv.db.get(SalesPolicy if sales else PurchasePolicy, inv.business_id)
        if policy:
            current = policy.receivable_account_id if sales else policy.payable_account_id
            controls.setdefault(current, 0)
        result["control_reconciliation"] = []
        for account_id, value in controls.items():
            expected = ledger_balance(inv, account_id, day) * (1 if sales else -1)
            result["control_reconciliation"].append({"account_id": account_id, "ledger": expected,
                                                     "subledger": value, "difference": expected - value})
    return wire(result)


@router.get("/receivables", dependencies=[Depends(require("receivables:read"))])
def receivables(inv: Inventory, as_of: date | None = None):
    return outstanding(inv, as_of, True)


@router.get("/payables", dependencies=[Depends(require("payables:read"))])
def payables(inv: Inventory, as_of: date | None = None):
    return outstanding(inv, as_of, False)


@customers.get("/{party_id}/ledger", dependencies=[Depends(require("customer_ledgers:read"))])
def customer_ledger(party_id: UUID, inv: Inventory, as_of: date | None = None):
    inv.record(Party, party_id)
    return outstanding(inv, as_of, True, party_id)


@suppliers.get("/{party_id}/ledger", dependencies=[Depends(require("supplier_ledgers:read"))])
def supplier_ledger(party_id: UUID, inv: Inventory, as_of: date | None = None):
    inv.record(Party, party_id)
    return outstanding(inv, as_of, False, party_id)


@router.get("/party-ledgers/{kind}")
def party_ledgers(kind: Literal["customer", "supplier"], inv: Inventory,
                  party_id: UUID, as_of: date | None = None,
                  identity=Depends(require("accounting:read"))):
    from fastapi import HTTPException
    if f"{kind}_ledgers:read" not in identity.permissions:
        raise HTTPException(403, "Permission denied")
    inv.record(Party, party_id)
    return outstanding(inv, as_of, kind == "customer", party_id)


@router.get("/transfers", dependencies=[CashRead])
def transfers(inv: Inventory, filters: Filters):
    return documents(inv, filters, ["transfer"])


@router.post("/transfers", status_code=201, dependencies=[Posting, Depends(require("cash_bank:post"))])
def transfer(payload: s.CashTransferInput, inv: Inventory, key: Key):
    def apply():
        if payload.from_account_id == payload.to_account_id:
            invalid("Transfer accounts must differ")
        liquid_account(inv, payload.from_account_id)
        liquid_account(inv, payload.to_account_id)
        row = create_document(inv, payload, [
            s.JournalDraftLine(account_id=payload.to_account_id, debit=payload.amount),
            s.JournalDraftLine(account_id=payload.from_account_id, credit=payload.amount),
        ], "transfer")
        return post_document(inv, row)
    return view(inv.execute("accounting.cash.transfer", key, payload, AccountingDocument, apply))


@expenses.get("", dependencies=[Depends(require("expenses:read"))])
def expense_list(inv: Inventory, filters: Filters):
    return documents(inv, filters, ["expense"])


@expenses.get("/{record_id}", dependencies=[Depends(require("expenses:read"))])
def expense(record_id: UUID, inv: Inventory):
    return view(workflow_record(inv, record_id, {"expense"}))


@expenses.post("", status_code=201, dependencies=[Depends(require("expenses:create"))])
def create_expense(payload: s.ExpenseDraft, inv: Inventory, key: Key):
    from app.modules.accounting.openings import payable_account
    from app.modules.master_data.models import SupplierProfile

    def apply():
        if inv.record(Account, payload.expense_account_id).kind != "expense":
            invalid("Expense category must be an expense account")
        offset = inv.record(Account, payload.payment_account_id)
        allowed = None
        due_date = None
        if payload.supplier_id:
            profile = inv.db.get(SupplierProfile, (inv.business_id, payload.supplier_id))
            allowed = payable_account(inv)
            if offset.id != allowed or not profile or not profile.active or profile.archived:
                invalid("Supplier expenses require an active supplier and the configured payable account")
            due_date = payload.due_date or payload.accounting_date + timedelta(days=profile.payment_terms_days)
            if due_date < payload.accounting_date:
                invalid("The due date cannot precede the expense date")
        elif offset.kind != "liability":
            liquid_account(inv, payload.payment_account_id)
        if not payload.supplier_id and payload.due_date:
            invalid("A due date requires a supplier")
        row = create_document(inv, payload, [
            s.JournalDraftLine(account_id=payload.expense_account_id, debit=payload.amount),
            s.JournalDraftLine(account_id=payload.payment_account_id, credit=payload.amount),
        ], "expense", allowed_control=allowed)
        row.supplier_id = payload.supplier_id
        row.due_date = due_date
        return row

    return view(inv.execute("accounting.expense.create", key, payload, AccountingDocument, apply))


@expenses.post("/{record_id}/post", dependencies=[Posting, Depends(require("expenses:post"))])
def post_expense(record_id: UUID, inv: Inventory, key: Key):
    from app.modules.accounting.openings import payable_account
    from app.modules.purchases.models import SupplierInvoice

    def apply():
        row = workflow_record(inv, record_id, {"expense"})
        if row.journal_id:
            return row
        if row.supplier_id and UUID(row.lines[1]["account_id"]) != payable_account(inv):
            invalid("The supplier payable account changed after drafting this expense")
        post_document(inv, row)
        if row.supplier_id:
            invoice = SupplierInvoice(
                business_id=inv.business_id, supplier_id=row.supplier_id, source_kind="expense",
                reference=f"EXP-{row.id}", accounting_date=row.accounting_date, due_date=row.due_date,
                total=Decimal(row.lines[0]["debit"]), posted=True, journal_id=row.journal_id,
                payable_account_id=UUID(row.lines[1]["account_id"]),
            )
            inv.db.add(invoice)
            inv.db.flush()
            row.supplier_invoice_id = invoice.id
        return row

    return view(inv.execute(f"accounting.expense.post.{record_id}", key, None, AccountingDocument, apply))


@router.get("/periods", dependencies=[Depends(require("chart_of_accounts:read"))])
def periods(inv: Inventory, filters: Filters):
    query = select(FiscalPeriod).filter_by(business_id=inv.business_id).order_by(FiscalPeriod.starts_on.desc())
    return paginate(inv, query, filters, lambda row: view(row[0]))


@router.post("/periods", status_code=201, dependencies=[Depends(require("chart_of_accounts:create"))])
def add_period(payload: s.FiscalPeriodInput, inv: Inventory, key: Key):
    return view(inv.execute("accounting.period.create", key, payload, FiscalPeriod, lambda: create_period(inv, payload)))


@router.post("/periods/{record_id}/close", dependencies=[Depends(require("accounting:approve"))])
def close_period(record_id: UUID, inv: Inventory, key: Key):
    return view(inv.execute(f"accounting.period.close.{record_id}", key, None, FiscalPeriod,
                            lambda: change_period(inv, inv.record(FiscalPeriod, record_id), closed=True)))


@router.post("/periods/{record_id}/reopen", dependencies=[Depends(require("accounting:reverse")),
                                                         Depends(require("settings:update"))])
def reopen_period(record_id: UUID, inv: Inventory, key: Key):
    return view(inv.execute(f"accounting.period.reopen.{record_id}", key, None, FiscalPeriod,
                            lambda: change_period(inv, inv.record(FiscalPeriod, record_id), closed=False)))


@router.get("/reconciliations", dependencies=[CashRead])
def reconciliations(inv: Inventory, filters: Filters):
    query = select(Reconciliation).filter_by(business_id=inv.business_id).order_by(Reconciliation.as_of.desc())
    return paginate(inv, query, filters, lambda row: wire(reconciliation_view(inv, row[0])))


@router.get("/reconciliations/{record_id}", dependencies=[CashRead])
def reconciliation(record_id: UUID, inv: Inventory):
    return wire(reconciliation_view(inv, inv.record(Reconciliation, record_id)))


@router.post("/reconciliations", status_code=201, dependencies=[Depends(require("cash_bank:create"))])
def add_reconciliation(payload: s.ReconciliationInput, inv: Inventory, key: Key):
    def apply():
        account = liquid_account(inv, payload.account_id)
        if account.liquid_kind == "bank" and not payload.bank_import_id:
            invalid("A bank reconciliation requires a statement import")
        if payload.bank_import_id:
            imported = inv.record(BankImport, payload.bank_import_id)
            if (imported.account_id, imported.ends_on, imported.closing_balance) != (
                account.id, payload.as_of, payload.statement_balance,
            ):
                invalid("Account, date and balance must match the imported bank statement")
        if payload.as_of > inv.today:
            invalid("Reconciliation date cannot be in the future")
        if inv.db.scalar(select(Reconciliation.id).filter_by(
            business_id=inv.business_id, account_id=payload.account_id, as_of=payload.as_of,
        )):
            invalid("A reconciliation already exists for this account and date")
        row = Reconciliation(business_id=inv.business_id, **payload.model_dump())
        inv.db.add(row)
        return row
    row = inv.execute("accounting.reconciliation.create", key, payload, Reconciliation, apply)
    return wire(reconciliation_view(inv, row))


@router.post("/reconciliations/{record_id}/finalize", dependencies=[Depends(require("cash_bank:approve"))])
def finalize_reconciliation(record_id: UUID, inv: Inventory, key: Key):
    row = inv.execute(f"accounting.reconciliation.finalize.{record_id}", key, None, Reconciliation,
                      lambda: reconcile(inv, inv.record(Reconciliation, record_id)))
    return wire(reconciliation_view(inv, row))


@router.get("/bank-imports", dependencies=[CashRead])
def bank_imports(inv: Inventory, filters: Filters):
    query = select(BankImport).filter_by(business_id=inv.business_id).order_by(BankImport.ends_on.desc())
    return paginate(inv, query, filters, lambda row: import_view(inv, row[0]))


@router.get("/bank-imports/{record_id}", dependencies=[CashRead])
def bank_import_detail(record_id: UUID, inv: Inventory):
    return import_view(inv, inv.record(BankImport, record_id), detail=True)


@router.post("/bank-imports", status_code=201, dependencies=[Depends(require("cash_bank:create"))])
def create_bank_import(payload: s.BankStatementInput, inv: Inventory, key: Key):
    row = inv.execute("accounting.bank.import", key, payload, BankImport, lambda: bank_import(inv, payload))
    return import_view(inv, row, detail=True)


@router.post("/reconciliations/{record_id}/matches", status_code=201, dependencies=[Depends(require("cash_bank:update"))])
def match(record_id: UUID, payload: s.BankMatchInput, inv: Inventory, key: Key):
    return view(inv.execute(f"accounting.reconciliation.match.{record_id}", key, payload, BankMatch,
                            lambda: match_bank_line(inv, inv.record(Reconciliation, record_id), payload)))


@router.get("/reconciliations/{record_id}/matches", dependencies=[CashRead])
def matches(record_id: UUID, inv: Inventory, filters: Filters):
    inv.record(Reconciliation, record_id)
    query = select(BankMatch).filter_by(business_id=inv.business_id, reconciliation_id=record_id).order_by(BankMatch.id)
    return paginate(inv, query, filters, lambda row: view(row[0]))


@router.get("/cash-closings", dependencies=[CashRead])
def cash_closings(inv: Inventory, filters: Filters):
    query = select(Reconciliation).join(Account, Account.id == Reconciliation.account_id).where(
        Reconciliation.business_id == inv.business_id, Account.liquid_kind == "cash", Reconciliation.finalized.is_(True),
    ).order_by(Reconciliation.as_of.desc(), Reconciliation.id)
    return paginate(inv, query, filters, lambda row: wire(reconciliation_view(inv, row[0])))


@router.post("/cash-closings", status_code=201, dependencies=[Posting, Depends(require("cash_bank:approve"))])
def cash_closing(payload: s.CashClosingInput, inv: Inventory, key: Key):
    row = inv.execute("accounting.cash.close", key, payload, Reconciliation, lambda: daily_cash_closing(inv, payload))
    return wire(reconciliation_view(inv, row))


@router.get("/periods/{record_id}", dependencies=[Depends(require("chart_of_accounts:read"))])
def period(record_id: UUID, inv: Inventory):
    return view(inv.record(FiscalPeriod, record_id))


@router.get("/advances", dependencies=[CashRead])
def advances(inv: Inventory, filters: Filters):
    query = select(PartyAdvance).filter_by(business_id=inv.business_id).order_by(PartyAdvance.accounting_date.desc(), PartyAdvance.id)
    return paginate(inv, query, filters, lambda row: wire(advance_view(inv, row[0])))


@router.get("/advances/{record_id}", dependencies=[CashRead])
def advance(record_id: UUID, inv: Inventory):
    record = inv.record(PartyAdvance, record_id)
    lines = inv.db.scalars(select(AdvanceAllocation).filter_by(business_id=inv.business_id, advance_id=record_id))
    return wire({**advance_view(inv, record), "lines": [view(line) for line in lines]})


@router.post("/advances", status_code=201, dependencies=[Posting, Depends(require("cash_bank:post"))])
def create_advance(payload: s.PartyAdvanceInput, inv: Inventory, key: Key):
    record = inv.execute("accounting.advance.create", key, payload, PartyAdvance, lambda: record_advance(inv, payload))
    return wire(advance_view(inv, record))


@router.post("/advances/{record_id}/allocate", status_code=201, dependencies=[Posting, Depends(require("cash_bank:post"))])
def allocate_advance(record_id: UUID, payload: s.AdvanceAllocationInput, inv: Inventory, key: Key):
    record = inv.execute(f"accounting.advance.allocate.{record_id}", key, payload, AdvanceAllocation,
                         lambda: apply_advance(inv, inv.record(PartyAdvance, record_id), payload))
    return view(record)


@router.get("/advance-allocations", dependencies=[CashRead])
def advance_allocations(inv: Inventory, filters: Filters):
    query = select(AdvanceAllocation).filter_by(business_id=inv.business_id).order_by(
        AdvanceAllocation.accounting_date.desc(), AdvanceAllocation.id,
    )
    return paginate(inv, query, filters, lambda row: view(row[0]))


@router.get("/advance-parties", dependencies=[CashRead])
def advance_parties(inv: Inventory, filters: Filters, q: str = ""):
    query = select(Party).where(
        Party.business_id == inv.business_id, Party.active.is_(True),
        Party.name.icontains(q, autoescape=True) | Party.code.icontains(q, autoescape=True),
    ).order_by(Party.name, Party.id)
    return paginate(inv, query, filters, lambda row: {"id": row[0].id, "name": row[0].name})


@router.get("/advances/{record_id}/eligible-invoices", dependencies=[CashRead])
def eligible_invoices(record_id: UUID, inv: Inventory, filters: Filters, q: str = ""):
    advance = inv.record(PartyAdvance, record_id)
    data = open_items(inv, inv.today, sales=advance.direction == "customer", party_id=advance.party_id)
    items = [{"id": row["id"], "name": f"{row['reference']} ({row['outstanding']:.2f} outstanding)"}
             for row in data["items"] if row["outstanding"] > 0 and q.casefold() in row["reference"].casefold()]
    start = (filters.page - 1) * filters.page_size
    return {"items": items[start:start + filters.page_size], "page": filters.page,
            "page_size": filters.page_size, "total": len(items)}


@expenses.get("/{record_id}/attachments", dependencies=[Depends(require("expenses:read"))])
def expense_attachments(record_id: UUID, inv: Inventory):
    workflow_record(inv, record_id, {"expense"})
    rows = inv.db.execute(select(ExpenseAttachment.id, ExpenseAttachment.filename, ExpenseAttachment.media_type)
                          .filter_by(business_id=inv.business_id, expense_id=record_id))
    return [dict(row._mapping) for row in rows]


@expenses.post("/{record_id}/attachments", status_code=201, dependencies=[Depends(require("expenses:update"))])
async def attach_receipt(record_id: UUID, request: Request, inv: Inventory,
                         filename: str = Query(min_length=1, max_length=160)):
    content = bytearray()
    async for chunk in request.stream():
        if len(content) + len(chunk) > 5 * 1024 * 1024:
            invalid("Receipt attachments cannot exceed 5 MB")
        content.extend(chunk)
    signatures = {b"%PDF-": "application/pdf", b"\x89PNG\r\n\x1a\n": "image/png", b"\xff\xd8\xff": "image/jpeg"}
    media = next((mime for signature, mime in signatures.items() if content.startswith(signature)), None)
    if not media:
        invalid("Receipt attachment must be a PDF, PNG or JPEG")
    if any(character in filename for character in "/\\") or any(ord(character) < 32 for character in filename):
        invalid("Invalid receipt filename")
    lock_business(inv.db, inv.business_id)
    workflow_record(inv, record_id, {"expense"})
    digest = sha256(content).hexdigest()
    row = inv.db.scalar(select(ExpenseAttachment).filter_by(
        business_id=inv.business_id, expense_id=record_id, digest=digest,
    ))
    if row is None:
        row = ExpenseAttachment(business_id=inv.business_id, expense_id=record_id, filename=filename,
                                media_type=media, digest=digest, content=bytes(content))
        inv.db.add(row)
        inv.db.flush()
        audit(inv.db, inv.business_id, inv.actor_id, "accounting.expense.attach", row.id, inv.request_id)
    return {"id": row.id, "filename": row.filename, "media_type": row.media_type}


@expenses.get("/{record_id}/attachments/{attachment_id}", dependencies=[Depends(require("expenses:read"))])
def download_receipt(record_id: UUID, attachment_id: UUID, inv: Inventory):
    row = inv.record(ExpenseAttachment, attachment_id)
    if row.expense_id != record_id:
        invalid("Receipt does not belong to this expense")
    return Response(row.content, media_type=row.media_type, headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(row.filename, safe='')}",
        "X-Content-Type-Options": "nosniff",
    })


@router.get("/party-options/{kind}")
def ledger_party_options(kind: Literal["customer", "supplier"], inv: Inventory, filters: Filters,
                         q: str = "", identity=Depends(require("accounting:read"))):
    from fastapi import HTTPException
    from app.modules.master_data.models import CustomerProfile, SupplierProfile

    if f"{kind}_ledgers:read" not in identity.permissions:
        raise HTTPException(403, "Permission denied")
    profile = CustomerProfile if kind == "customer" else SupplierProfile
    query = select(Party).join(profile, profile.party_id == Party.id).where(
        Party.business_id == inv.business_id, profile.business_id == inv.business_id,
        Party.name.icontains(q, autoescape=True) | Party.code.icontains(q, autoescape=True),
    ).order_by(Party.name, Party.id)
    return paginate(inv, query, filters, lambda row: {"id": row[0].id, "name": row[0].name})


@router.post("/advances/{record_id}/allocations/{allocation_id}/correct",
             dependencies=[Posting, Depends(require("cash_bank:reverse"))])
def correct_advance_allocation(record_id: UUID, allocation_id: UUID, payload: s.AdvanceCorrectionInput, inv: Inventory, key: Key):
    from app.modules.accounting.payment_allocations import correct_allocation

    row = inv.execute(f"accounting.advance.correct.{allocation_id}", key, payload, AdvanceAllocation,
                      lambda: correct_allocation(inv, inv.record(PartyAdvance, record_id),
                                                 inv.record(AdvanceAllocation, allocation_id), payload))
    return view(row)


@router.post("/advances/{record_id}/reverse", dependencies=[Posting, Depends(require("cash_bank:reverse"))])
def undo_advance(record_id: UUID, payload: s.JournalReversalInput, inv: Inventory, key: Key):
    from app.modules.accounting.payment_allocations import reverse_advance

    row = inv.execute(f"accounting.advance.reverse.{record_id}", key, payload, PartyAdvance,
                      lambda: reverse_advance(inv, inv.record(PartyAdvance, record_id), payload))
    return wire(advance_view(inv, row))


@router.post("/reconciliations/{record_id}/match-groups", status_code=201,
             dependencies=[Depends(require("cash_bank:update"))])
def create_match_group(record_id: UUID, payload: s.BankMatchGroupInput, inv: Inventory, key: Key):
    group = inv.execute(f"accounting.bank.group.{record_id}", key, payload, BankMatchGroup,
                        lambda: match_group(inv, inv.record(Reconciliation, record_id), payload))
    return group_view(inv, group)


@router.get("/reconciliations/{record_id}/match-groups", dependencies=[CashRead])
def match_groups(record_id: UUID, inv: Inventory, filters: Filters):
    inv.record(Reconciliation, record_id)
    query = select(BankMatchGroup).filter_by(business_id=inv.business_id, reconciliation_id=record_id).order_by(BankMatchGroup.id)
    return paginate(inv, query, filters, lambda row: group_view(inv, row[0]))


@router.get("/reminders/rules", dependencies=[Depends(require("receivables:read")), Depends(require("settings:update"))])
def reminder_rules(inv: Inventory, filters: Filters):
    from app.core.config import get_settings

    settings = get_settings()
    query = select(ReminderRule).filter_by(business_id=inv.business_id).order_by(ReminderRule.id)
    return {**paginate(inv, query, filters, lambda row: view(row[0])),
            "delivery_enabled": settings.payment_reminders_enabled and settings.reminder_transport_ready}


@router.put("/reminders/rules/{customer_id}",
            dependencies=[Depends(require("receivables:approve")), Depends(require("settings:update"))])
def put_reminder_rule(customer_id: UUID, payload: s.ReminderRuleInput, inv: Inventory, key: Key):
    from app.modules.accounting.reminders import save_rule

    record = inv.execute(f"accounting.reminder.rule.{customer_id}", key, payload, ReminderRule,
                         lambda: save_rule(inv, customer_id, payload))
    return view(record)


@router.get("/reminders/deliveries", dependencies=[Depends(require("receivables:read")), Depends(require("settings:update"))])
def reminders(inv: Inventory, filters: Filters):
    query = select(ReminderDelivery).filter_by(business_id=inv.business_id).order_by(ReminderDelivery.created_at.desc(),
                                                                                   ReminderDelivery.id)
    return paginate(inv, query, filters, lambda row: view(row[0]))


def scoped_party_options(inv, filters, q, profile):
    query = select(Party).join(profile, profile.party_id == Party.id).where(
        Party.business_id == inv.business_id, Party.active.is_(True), profile.business_id == inv.business_id,
        profile.active.is_(True), profile.archived.is_(False),
        Party.name.icontains(q, autoescape=True) | Party.code.icontains(q, autoescape=True),
    ).order_by(Party.name, Party.id)
    return paginate(inv, query, filters, lambda row: {"id": row[0].id, "name": row[0].name})


@router.get("/expense-suppliers", dependencies=[Depends(require("expenses:create"))])
def expense_suppliers(inv: Inventory, filters: Filters, q: str = ""):
    from app.modules.master_data.models import SupplierProfile

    return scoped_party_options(inv, filters, q, SupplierProfile)


@router.get("/reminder-customers", dependencies=[Depends(require("receivables:approve")), Depends(require("settings:update"))])
def reminder_customers(inv: Inventory, filters: Filters, q: str = ""):
    from app.modules.master_data.models import CustomerProfile

    return scoped_party_options(inv, filters, q, CustomerProfile)
