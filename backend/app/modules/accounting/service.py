"""Accounting commands built on the existing transaction and journal kernel."""
from decimal import Decimal

from sqlalchemy import func, or_, select

from app.db.model_registry import Account, JournalEntry, JournalEntryLine
from app.modules.accounting.models import AccountingDocument, BankMatchGroup, FiscalPeriod, Reconciliation
from app.modules.accounting.periods import FiscalPeriodPolicy
from app.modules.accounting.posting import post_event
from app.modules.accounting.schemas import PostingEvent, PostingLine
from app.modules.inventory.models import InventoryPolicy
from app.modules.inventory.routes import view
from app.modules.purchases.models import GoodsReceipt, PurchasePolicy, SupplierInvoice
from app.modules.sales.models import SalesInvoice, SalesPolicy
from app.shared.errors import BusinessError

ZERO = Decimal(0)


def invalid(message):
    raise BusinessError("invalid_accounting", message, 422)


def account_rows(inv):
    return select(Account).where(Account.business_id == inv.business_id)


def control_accounts(inv):
    from app.modules.manufacturing.models import ManufacturingOrder, ManufacturingPolicy

    policies = (
        (ManufacturingPolicy, ("wip_account_id",)),
        (SalesPolicy, ("receivable_account_id",)),
        (PurchasePolicy, ("payable_account_id", "clearing_account_id")),
        (InventoryPolicy, ("asset_account_id", "raw_material_account_id", "finished_goods_account_id")),
    )
    ids = set()
    for model, fields in policies:
        policy = inv.db.get(model, inv.business_id)
        if policy:
            ids.update(value for field in fields if (value := getattr(policy, field)) is not None)
    for model, column in (
        (SalesInvoice, SalesInvoice.receivable_account_id),
        (SupplierInvoice, SupplierInvoice.payable_account_id),
        (GoodsReceipt, GoodsReceipt.clearing_account_id),
        (ManufacturingOrder, ManufacturingOrder.wip_account_id),
    ):
        ids.update(inv.db.scalars(select(column).where(model.business_id == inv.business_id, column.is_not(None)).distinct()))
    return ids


def save_account(inv, payload, account=None):
    if payload.liquid_kind and payload.kind != "asset":
        invalid("Cash and bank accounts must be assets")
    if payload.liquid_kind and account and account.id in control_accounts(inv):
        invalid("Operational control accounts cannot be classified as cash or bank")
    existing = inv.db.scalar(account_rows(inv).where(Account.code == payload.code))
    if existing and (account is None or existing.id != account.id):
        invalid("Account code is already in use")
    parent_id = payload.parent_id
    while parent_id:
        if account is not None and parent_id == account.id:
            invalid("The account hierarchy cannot contain a cycle")
        parent = inv.record(Account, parent_id)
        if parent.kind != payload.kind:
            invalid("Parent account must have the same account type")
        parent_id = parent.parent_id
    if account is None:
        account = Account(business_id=inv.business_id)
        inv.db.add(account)
    elif account.kind != payload.kind:
        invalid("Account type is fixed after creation")
    for name, value in payload.model_dump().items():
        setattr(account, name, value)
    return account


def liquid_account(inv, account_id):
    account = inv.record(Account, account_id)
    if not account.liquid_kind or not account.active:
        invalid("Select an active account classified as cash or bank")
    return account


def create_document(inv, payload, lines, kind, *, allowed_control=None):
    if payload.accounting_date > inv.today:
        invalid("Accounting date cannot be in the future")
    rows = [line.model_dump(mode="json") for line in lines]
    controls = control_accounts(inv)
    for line in lines:
        account = inv.record(Account, line.account_id)
        if not account.active or (account.id in controls and account.id != allowed_control):
            invalid("Use an active posting account outside the operational control accounts")
        if kind == "opening" and account.kind in {"income", "expense"}:
            invalid("Opening balances require balance sheet accounts")
        if not ((line.debit > 0 and line.credit == 0) or (line.credit > 0 and line.debit == 0)):
            invalid("Each journal line must have exactly one positive side")
    if sum(line.debit for line in lines) != sum(line.credit for line in lines):
        invalid("Journal debits and credits must balance")
    if inv.db.scalar(select(AccountingDocument.id).filter_by(
        business_id=inv.business_id, reference=payload.reference, kind=kind,
    )):
        invalid("Document reference is already in use")
    row = AccountingDocument(
        business_id=inv.business_id, kind=kind, reference=payload.reference, memo=payload.memo,
        accounting_date=payload.accounting_date, lines=rows,
    )
    inv.db.add(row)
    inv.db.flush()
    return row


def post_document(inv, row, *, reversal=None):
    if reversal is None and row.journal_id:
        return row
    if reversal:
        if not row.journal_id or row.reversal_id:
            invalid("Reversal requires a posted document without a prior reversal")
        from app.modules.manufacturing.models import ProductionCost
        if inv.db.scalar(select(ProductionCost.id).join(
            JournalEntryLine, JournalEntryLine.id == ProductionCost.source_line_id,
        ).where(ProductionCost.business_id == inv.business_id, JournalEntryLine.entry_id == row.journal_id).limit(1)):
            invalid("The source expense has already been absorbed into production")
        if not row.accounting_date <= reversal.accounting_date <= inv.today:
            invalid("Reversal date must be on or after the original and cannot be in the future")
    if row.kind == "opening" and not reversal and inv.db.scalar(select(AccountingDocument.id).where(
        AccountingDocument.business_id == inv.business_id, AccountingDocument.kind == "opening",
        AccountingDocument.journal_id.is_not(None), AccountingDocument.reversal_id.is_(None),
    ).limit(1)):
        invalid("Opening balances have already been posted")
    if not reversal and {line["account_id"] for line in row.lines} & {str(value) for value in control_accounts(inv)}:
        from app.modules.accounting.openings import payable_account
        if row.kind != "expense" or not row.supplier_id or {
            line["account_id"] for line in row.lines if line["account_id"] in {str(value) for value in control_accounts(inv)}
        } != {str(payable_account(inv))}:
            invalid("An account is now reserved for operational postings")
    from uuid import UUID
    mappings = {str(index): UUID(line["account_id"]) for index, line in enumerate(row.lines)}
    lines = tuple(PostingLine(
        mapping=str(index), debit=line["credit"] if reversal else line["debit"],
        credit=line["debit"] if reversal else line["credit"],
    ) for index, line in enumerate(row.lines))
    action = "reverse" if reversal else "post"
    journal = post_event(inv.db, PostingEvent(
        business_id=inv.business_id, actor_id=inv.actor_id, source_type=f"accounting_{row.kind}", source_id=str(row.id),
        event=action, accounting_date=reversal.accounting_date if reversal else row.accounting_date,
        currency=inv.settings.currency, lines=lines,
    ), mappings, f"accounting:{row.id}:{action}", request_id=inv.request_id)
    if reversal:
        row.reversal_id = journal
        row.reversal_reason = reversal.reason
        inv.audit("accounting_reversal", journal)
    else:
        row.journal_id = journal
    return row


def create_period(inv, payload):
    if payload.starts_on > payload.ends_on:
        invalid("Fiscal period starts after it ends")
    if inv.db.scalar(select(FiscalPeriod.id).where(
        FiscalPeriod.business_id == inv.business_id,
        or_(FiscalPeriod.name == payload.name, (FiscalPeriod.starts_on <= payload.ends_on) &
            (FiscalPeriod.ends_on >= payload.starts_on)),
    ).limit(1)):
        invalid("Fiscal period name or dates overlap an existing period")
    period = FiscalPeriod(business_id=inv.business_id, **payload.model_dump())
    inv.db.add(period)
    return period


def change_period(inv, period, *, closed):
    if closed:
        if period.ends_on >= inv.today:
            invalid("Only periods ending before today can be closed")
        from app.modules.accounting.ledger import operational_controls
        if any(row["difference"] for row in operational_controls(inv, period.ends_on)):
            invalid("Resolve operational control account differences before closing")
        accounts = inv.db.scalars(account_rows(inv).where(Account.liquid_kind.is_not(None))).all()
        for account in accounts:
            has_activity = inv.db.scalar(select(JournalEntryLine.id).join(
                JournalEntry, JournalEntry.id == JournalEntryLine.entry_id,
            ).where(
                JournalEntryLine.business_id == inv.business_id, JournalEntryLine.account_id == account.id,
                JournalEntry.accounting_date <= period.ends_on,
            ).limit(1))
            if not has_activity:
                continue
            reconciliation = inv.db.scalar(select(Reconciliation).filter_by(
                business_id=inv.business_id, account_id=account.id, as_of=period.ends_on, finalized=True,
            ))
            if reconciliation is None or reconciliation.statement_balance != ledger_balance(inv, account.id, period.ends_on):
                invalid(f"Reconcile {account.code} at the period end before closing")
            if reconciliation.bank_import_id:
                from app.modules.accounting.reconciliation import check_matches
                check_matches(inv, reconciliation)
    period.closed = closed
    return period


def ledger_balance(inv, account_id, as_of):
    return inv.db.scalar(select(func.coalesce(func.sum(JournalEntryLine.debit - JournalEntryLine.credit), ZERO))
                        .join(JournalEntry, JournalEntry.id == JournalEntryLine.entry_id).where(
        JournalEntryLine.business_id == inv.business_id, JournalEntryLine.account_id == account_id,
        JournalEntry.accounting_date <= as_of,
    ))


def reconcile(inv, row):
    if not row.finalized:
        FiscalPeriodPolicy().assert_open(inv.db, inv.business_id, row.as_of)
        if row.bank_import_id:
            from app.modules.accounting.reconciliation import check_matches
            check_matches(inv, row)
        expected = ledger_balance(inv, row.account_id, row.as_of)
        if expected != row.statement_balance:
            invalid("The statement balance differs from the posted ledger balance")
        row.expected_balance = expected
        row.finalized = True
    return row


def reconciliation_view(inv, row):
    expected = row.expected_balance if row.finalized else ledger_balance(inv, row.account_id, row.as_of)
    result = {**view(row), "expected_balance": expected, "difference": row.statement_balance - expected}
    if row.bank_import_id:
        result["match_groups"] = inv.db.scalar(select(func.count(BankMatchGroup.id)).filter_by(
            business_id=inv.business_id, reconciliation_id=row.id,
        ))
    return result
