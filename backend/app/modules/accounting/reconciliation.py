from datetime import timedelta
from decimal import Decimal

from sqlalchemy import func, select

from app.db.model_registry import Account, JournalEntry, JournalEntryLine
from app.modules.accounting import schemas as s
from app.modules.accounting.periods import FiscalPeriodPolicy
from app.modules.accounting.models import BankImport, BankMatch, BankMatchGroup, BankStatementLine, MatchedLedgerLine, MatchedStatementLine, Reconciliation
from app.modules.accounting.service import ZERO, create_document, invalid, ledger_balance, liquid_account, post_document
from app.modules.inventory.routes import view


def bank_import(inv, payload):
    account = liquid_account(inv, payload.account_id)
    if account.liquid_kind != "bank":
        invalid("Select a bank account for statement import")
    if not payload.starts_on <= payload.ends_on <= inv.today:
        invalid("Bank statement dates are invalid")
    if payload.opening_balance + sum((line.amount for line in payload.lines), ZERO) != payload.closing_balance:
        invalid("Statement lines must reconcile the opening and closing balances")
    if inv.db.scalar(select(BankImport.id).filter_by(
        business_id=inv.business_id, account_id=account.id, reference=payload.reference,
    )):
        invalid("Bank statement reference has already been imported")
    ids = {line.external_id for line in payload.lines}
    if len(ids) != len(payload.lines) or inv.db.scalar(select(BankStatementLine.id).where(
        BankStatementLine.business_id == inv.business_id, BankStatementLine.account_id == account.id,
        BankStatementLine.external_id.in_(ids),
    ).limit(1)):
        invalid("Duplicate bank transaction identifiers")
    if any(not payload.starts_on <= line.accounting_date <= payload.ends_on or not line.amount for line in payload.lines):
        invalid("Each statement line requires a date within the statement and a nonzero amount")
    fields = payload.model_dump(exclude={"lines"})
    for key in ("opening_balance", "closing_balance"):
        fields[key] = fields[key].quantize(Decimal("0.01"))
    row = BankImport(business_id=inv.business_id, **fields)
    inv.db.add(row)
    inv.db.flush()
    inv.db.add_all(BankStatementLine(
        business_id=inv.business_id, import_id=row.id, account_id=account.id, **line.model_dump(),
    ) for line in payload.lines)
    return row


def statement_lines(inv, record_id):
    return inv.db.scalars(select(BankStatementLine).filter_by(
        business_id=inv.business_id, import_id=record_id,
    ).order_by(BankStatementLine.accounting_date, BankStatementLine.external_id))


def match_bank_line(inv, session, payload):
    if not session.bank_import_id or session.finalized:
        invalid("A bank reconciliation must be open to match transactions")
    statement = inv.record(BankStatementLine, payload.statement_line_id)
    line = inv.record(JournalEntryLine, payload.journal_line_id)
    header = inv.record(JournalEntry, line.entry_id)
    if statement.import_id != session.bank_import_id or line.account_id != session.account_id:
        invalid("Both lines must belong to the selected statement and bank account")
    imported = inv.record(BankImport, session.bank_import_id)
    if not imported.starts_on <= header.accounting_date <= imported.ends_on:
        invalid("Ledger line is outside the statement period")
    if line.debit - line.credit != statement.amount:
        invalid("The statement amount and ledger amount must agree")
    ensure_unmatched(inv, {statement.id}, {line.id})
    row = BankMatch(business_id=inv.business_id, reconciliation_id=session.id,
                    statement_line_id=statement.id, journal_line_id=line.id)
    inv.db.add(row)
    return row


def check_matches(inv, session):
    imported = inv.record(BankImport, session.bank_import_id)
    previous = ledger_balance(inv, session.account_id, imported.starts_on - timedelta(days=1)) if imported.starts_on > imported.starts_on.min else ZERO
    if previous != imported.opening_balance:
        invalid("Statement opening balance differs from the ledger opening balance")
    counts = (
        inv.db.scalar(select(func.count(BankStatementLine.id)).filter_by(
            business_id=inv.business_id, import_id=imported.id,
        )),
        inv.db.scalar(select(func.count(JournalEntryLine.id)).join(
            JournalEntry, JournalEntry.id == JournalEntryLine.entry_id,
        ).where(JournalEntryLine.business_id == inv.business_id, JournalEntryLine.account_id == session.account_id,
                JournalEntry.accounting_date.between(imported.starts_on, imported.ends_on))),
        inv.db.scalar(select(func.count(BankMatch.id)).filter_by(
            business_id=inv.business_id, reconciliation_id=session.id,
        )),
    )
    members = []
    for model in (MatchedStatementLine, MatchedLedgerLine):
        members.append(inv.db.scalar(select(func.count(model.id)).join(
            BankMatchGroup, BankMatchGroup.id == model.group_id,
        ).where(model.business_id == inv.business_id, BankMatchGroup.reconciliation_id == session.id)))
    if counts[0] != counts[2] + members[0] or counts[1] != counts[2] + members[1]:
        invalid("Match every statement and ledger transaction before finalizing")


def daily_cash_closing(inv, payload):
    account = liquid_account(inv, payload.account_id)
    if account.liquid_kind != "cash" or payload.bank_import_id or payload.as_of > inv.today or payload.statement_balance < 0:
        invalid("Cash closing requires a cash account, valid date and nonnegative count")
    if inv.db.scalar(select(Reconciliation.id).filter_by(
        business_id=inv.business_id, account_id=account.id, as_of=payload.as_of,
    )):
        invalid("An account reconciliation already exists for this date")
    FiscalPeriodPolicy().assert_open(inv.db, inv.business_id, payload.as_of)
    expected = ledger_balance(inv, account.id, payload.as_of)
    variance = payload.statement_balance - expected
    row = Reconciliation(business_id=inv.business_id, account_id=account.id, as_of=payload.as_of,
                         expected_balance=expected, statement_balance=payload.statement_balance,
                         memo=payload.memo, finalized=True)
    if variance:
        if payload.variance_account_id is None or inv.record(Account, payload.variance_account_id).kind not in {"income", "expense"}:
            invalid("A cash variance requires an approved income or expense account")
        journal = s.JournalDraft(reference=f"{account.id}:{payload.as_of}", memo=payload.memo, accounting_date=payload.as_of, lines=[
            s.JournalDraftLine(account_id=account.id, debit=max(variance, ZERO), credit=max(-variance, ZERO)),
            s.JournalDraftLine(account_id=payload.variance_account_id, debit=max(-variance, ZERO), credit=max(variance, ZERO)),
        ])
        document = create_document(inv, journal, journal.lines, "cash_adjustment")
        row.adjustment_journal_id = post_document(inv, document).journal_id
    inv.db.add(row)
    return row


def import_view(inv, record, *, detail=False):
    data = view(record)
    if detail:
        data["lines"] = [view(line) for line in statement_lines(inv, record.id)]
    return data


def ensure_unmatched(inv, statement_ids, ledger_ids):
    legacy = inv.db.scalar(select(BankMatch.id).where(
        BankMatch.business_id == inv.business_id, (BankMatch.statement_line_id.in_(statement_ids) |
                                                  BankMatch.journal_line_id.in_(ledger_ids)),
    ).limit(1))
    if legacy or any(inv.db.scalar(select(model.id).where(
        model.business_id == inv.business_id, model.line_id.in_(ids),
    ).limit(1)) for model, ids in ((MatchedStatementLine, statement_ids), (MatchedLedgerLine, ledger_ids))):
        invalid("One of the selected transactions is already matched")


def match_group(inv, session, payload):
    if not session.bank_import_id or session.finalized:
        invalid("A bank reconciliation must be open to match transactions")
    imported = inv.record(BankImport, session.bank_import_id)
    statement_ids = set(payload.statement_line_ids)
    ledger_ids = set(payload.journal_line_ids)
    if len(statement_ids) != len(payload.statement_line_ids) or len(ledger_ids) != len(payload.journal_line_ids):
        invalid("Each transaction may appear only once within the group")
    statements = list(inv.db.scalars(select(BankStatementLine).where(
        BankStatementLine.business_id == inv.business_id, BankStatementLine.import_id == imported.id,
        BankStatementLine.id.in_(statement_ids),
    )))
    lines = list(inv.db.scalars(select(JournalEntryLine).join(
        JournalEntry, JournalEntry.id == JournalEntryLine.entry_id,
    ).where(JournalEntryLine.business_id == inv.business_id, JournalEntryLine.account_id == session.account_id,
            JournalEntryLine.id.in_(ledger_ids), JournalEntry.accounting_date.between(imported.starts_on, imported.ends_on))))
    if len(statements) != len(statement_ids) or len(lines) != len(ledger_ids):
        invalid("Selected transactions must belong to this statement and bank ledger period")
    amount = sum((line.amount for line in statements), ZERO)
    if amount != sum((line.debit - line.credit for line in lines), ZERO):
        invalid("The signed totals of the bank and ledger selections must agree")
    ensure_unmatched(inv, statement_ids, ledger_ids)
    group = BankMatchGroup(business_id=inv.business_id, reconciliation_id=session.id, amount=amount)
    inv.db.add(group)
    inv.db.flush()
    for model, ids in ((MatchedStatementLine, statement_ids), (MatchedLedgerLine, ledger_ids)):
        inv.db.add_all(model(business_id=inv.business_id, group_id=group.id, line_id=line_id) for line_id in sorted(ids))
    return group


def group_view(inv, group):
    return {**view(group), **{
        key: list(inv.db.scalars(select(model.line_id).where(
            model.business_id == inv.business_id, model.group_id == group.id,
        ).order_by(model.line_id)))
        for model, key in ((MatchedStatementLine, "statement_line_ids"), (MatchedLedgerLine, "journal_line_ids"))
    }}
