"""Read models derived directly from journals and dated operational allocations."""
from collections import defaultdict

from sqlalchemy import func, or_, select

from app.modules.credit_debit.models import CommercialNote
from app.db.model_registry import Account, JournalEntry, JournalEntryLine
from app.modules.accounting.models import AdvanceAllocation
from app.modules.accounting.service import ZERO, invalid
from app.modules.master_data.models import Party
from app.modules.purchases.models import PurchaseReturn, SupplierInvoice, SupplierInvoiceLine
from app.modules.sales.models import Payment, PaymentAllocation, SalesInvoice, SalesReturn


def movements(inv, end, start=None, account_id=None, liquid_kind=None):
    query = select(JournalEntry, JournalEntryLine, Account).join(
        JournalEntryLine, JournalEntryLine.entry_id == JournalEntry.id,
    ).join(Account, Account.id == JournalEntryLine.account_id).where(
        JournalEntry.business_id == inv.business_id, JournalEntry.accounting_date <= end,
    )
    if start:
        query = query.where(JournalEntry.accounting_date >= start)
    if account_id:
        query = query.where(Account.id == account_id)
    if liquid_kind:
        query = query.where(Account.liquid_kind == liquid_kind)
    return query


def ledger_book(inv, start, end, filters, account_id=None, liquid_kind=None):
    if start and start > end:
        invalid("Start date must be on or before the end date")
    if account_id:
        inv.record(Account, account_id)
    query = movements(inv, end, None, account_id, liquid_kind)
    amounts = query.with_only_columns(
        JournalEntry.accounting_date.label("date"), JournalEntry.created_at, JournalEntry.id.label("journal_id"),
        JournalEntry.source_type, JournalEntry.source_id, JournalEntry.event,
        Account.code, Account.name, JournalEntryLine.id, JournalEntryLine.debit, JournalEntryLine.credit,
    ).subquery()
    order = (amounts.c.date, amounts.c.created_at, amounts.c.journal_id, amounts.c.id)
    delta = amounts.c.debit - amounts.c.credit
    opening = inv.db.scalar(select(func.coalesce(func.sum(delta), ZERO)).where(amounts.c.date < start)) if start else ZERO
    closing = inv.db.scalar(select(func.coalesce(func.sum(delta), ZERO)))
    rolling = select(amounts, func.sum(delta).over(order_by=order, rows=(None, 0)).label("running_balance")).subquery()
    page = select(rolling)
    if start:
        page = page.where(rolling.c.date >= start)
    total = inv.db.scalar(select(func.count()).select_from(page.subquery()))
    page = page.order_by(rolling.c.date, rolling.c.created_at, rolling.c.journal_id, rolling.c.id)
    items = inv.db.execute(page.offset((filters.page - 1) * filters.page_size).limit(filters.page_size)).mappings()
    return {"items": [dict(row) for row in items], "total": total, "page": filters.page,
            "page_size": filters.page_size, "opening_balance": opening, "closing_balance": closing}


def account_balances(inv, end, start=None):
    query = movements(inv, end, start).with_only_columns(
        Account.id, Account.code, Account.name, Account.kind,
        func.sum(JournalEntryLine.debit), func.sum(JournalEntryLine.credit),
    ).group_by(Account.id).order_by(Account.code)
    return [{"account_id": account, "code": code, "name": name, "kind": kind,
             "debit": debit, "credit": credit, "balance": debit - credit}
            for account, code, name, kind, debit, credit in inv.db.execute(query)]


def statement(inv, kind, start, end):
    if start and start > end:
        invalid("Start date must be on or before the end date")
    if kind == "cash-flow":
        return cash_flow(inv, start, end)
    rows = account_balances(inv, end, start if kind == "profit-loss" else None)
    if kind == "trial-balance":
        for row in rows:
            row["debit"] = max(row["balance"], ZERO)
            row["credit"] = max(-row["balance"], ZERO)
        totals = {key: sum((row[key] for row in rows), ZERO) for key in ("debit", "credit")}
    else:
        groups = defaultdict(lambda: ZERO)
        for row in rows:
            groups[row["kind"]] += row["balance"]
        earnings = -groups["income"] - groups["expense"]
        if kind == "profit-loss":
            rows = [row for row in rows if row["kind"] in {"income", "expense"}]
            totals = {"income": -groups["income"], "expenses": groups["expense"], "net_income": earnings}
        else:
            rows = [row for row in rows if row["kind"] in {"asset", "liability", "equity"}]
            assets, liabilities, equity = groups["asset"], -groups["liability"], -groups["equity"]
            totals = {"assets": assets, "liabilities": liabilities, "posted_equity": equity,
                      "accumulated_earnings": earnings, "equity": equity + earnings,
                      "difference": assets - liabilities - equity - earnings}
    return {"items": rows, "totals": totals, "as_of": end, "from_date": start if kind == "profit-loss" else None}


def cash_flow(inv, start, end):
    entries = defaultdict(list)
    for entry, line, account in inv.db.execute(movements(inv, end, start)):
        entries[entry.id].append((entry.source_type, account, line.debit - line.credit))
    categories = {key: ZERO for key in ("opening_adjustments", "operating", "investing", "financing", "unclassified")}
    for lines in entries.values():
        movement = sum((amount for _, account, amount in lines if account.liquid_kind), ZERO)
        if not movement:  # Includes transfers between two liquid accounts.
            continue
        if lines[0][0] in {"accounting_opening", "party_opening"}:
            categories["opening_adjustments"] += movement
            continue
        offsets = {
            account.cash_flow_category or ("operating" if account.kind in {"income", "expense"} else "unclassified")
            for _, account, _ in lines if not account.liquid_kind
        }
        key = offsets.pop() if len(offsets) == 1 else "unclassified"
        categories[key] += movement
    opening = ZERO
    if start:
        query = movements(inv, end).with_only_columns(func.coalesce(
            func.sum(JournalEntryLine.debit - JournalEntryLine.credit), ZERO,
        )).where(JournalEntry.accounting_date < start, Account.liquid_kind.is_not(None))
        opening = inv.db.scalar(query)
    net = sum(categories.values(), ZERO)
    return {"items": [{"category": key, "amount": amount} for key, amount in categories.items()],
            "totals": {"opening_cash": opening, "net_change": net, "closing_cash": opening + net},
            "as_of": end, "from_date": start}


def note_balance(inv, invoice, *, sales, as_of=None):
    target = CommercialNote.sale_id if sales else CommercialNote.supplier_invoice_id
    query = select(func.coalesce(func.sum(CommercialNote.balance_change), ZERO)).where(
        CommercialNote.business_id == inv.business_id, target == invoice.id,
    )
    if as_of is not None:
        query = query.where(CommercialNote.accounting_date <= as_of)
    return query.correlate(invoice).scalar_subquery()


def open_items(inv, as_of, *, sales, party_id=None, invoice_id=None, include_settled=False):
    invoice = SalesInvoice if sales else SupplierInvoice
    returned = SalesReturn if sales else PurchaseReturn
    party_column = invoice.customer_id if sales else invoice.supplier_id
    allocation_column = PaymentAllocation.sale_id if sales else PaymentAllocation.supplier_invoice_id
    credit = returned.subtotal + returned.tax - returned.refunded if sales else returned.total - returned.reimbursed
    paid = select(func.coalesce(func.sum(PaymentAllocation.amount), ZERO)).join(
        Payment, Payment.id == PaymentAllocation.payment_id,
    ).where(PaymentAllocation.business_id == inv.business_id,
            allocation_column == invoice.id, Payment.accounting_date <= as_of).correlate(invoice).scalar_subquery()
    advance_column = AdvanceAllocation.sale_id if sales else AdvanceAllocation.supplier_invoice_id
    advanced = select(func.coalesce(func.sum(AdvanceAllocation.amount), ZERO)).where(
        AdvanceAllocation.business_id == inv.business_id,
        advance_column == invoice.id, AdvanceAllocation.accounting_date <= as_of,
        or_(AdvanceAllocation.reversed_on.is_(None), AdvanceAllocation.reversed_on > as_of),
    ).correlate(invoice).scalar_subquery()
    paid = paid + advanced
    credited = select(func.coalesce(func.sum(credit), ZERO)).where(
        returned.business_id == inv.business_id, returned.invoice_id == invoice.id, returned.accounting_date <= as_of,
    ).correlate(invoice).scalar_subquery()
    account = invoice.receivable_account_id if sales else invoice.payable_account_id
    query = select(invoice, Party.name, paid, credited, note_balance(inv, invoice, sales=sales, as_of=as_of), account).outerjoin(Party, Party.id == party_column).where(
        invoice.business_id == inv.business_id, invoice.accounting_date <= as_of,
        invoice.status.in_(["posted", "reversed"]) if sales else invoice.posted.is_(True),
    ).order_by(invoice.accounting_date, invoice.reference)
    if party_id:
        query = query.where(party_column == party_id)
    if invoice_id:
        query = query.where(invoice.id == invoice_id)
    rows = []
    buckets = {key: ZERO for key in ("current", "1–30", "31–60", "61–90", "91+")}
    controls = defaultdict(lambda: ZERO)
    for document, name, amount_paid, amount_credited, note_change, account_id in inv.db.execute(query):
        outstanding = document.total - amount_paid - amount_credited + note_change
        if account_id:
            controls[account_id] += outstanding
        if not outstanding and not include_settled:
            continue
        days = max((as_of - document.due_date).days, 0)
        bucket = "current" if not days else "1–30" if days <= 30 else "31–60" if days <= 60 else "61–90" if days <= 90 else "91+"
        buckets[bucket] += outstanding
        rows.append({"id": document.id, "reference": document.reference, "party_name": name,
                     "accounting_date": document.accounting_date, "due_date": document.due_date, "aging_bucket": bucket,
                     "total": document.total, "paid": amount_paid, "credited": amount_credited, "note_adjustment": note_change, "outstanding": outstanding})
    return {"items": rows, "aging": buckets, "as_of": as_of, "outstanding": sum(buckets.values(), ZERO),
            "controls": dict(controls)}


def operational_controls(inv, as_of):
    from app.modules.accounting.service import ledger_balance
    from app.modules.inventory.models import InventoryMovement, InventoryPolicy, InventoryTransaction
    from app.modules.purchases.models import GoodsReceipt, GoodsReceiptLine, PurchasePolicy, PurchaseReturnLine, ReceiptInvoiceMatch
    from app.modules.sales.models import SalesPolicy

    rows = []
    inventory = inv.db.get(InventoryPolicy, inv.business_id)
    if inventory:
        from app.modules.inventory.valuation import inventory_asset, inventory_assets
        from app.modules.master_data.models import Product

        stocks = {account: ZERO for account in inventory_assets(inventory)}
        values = inv.db.execute(select(Product.kind, func.sum(InventoryMovement.value))
                                .join(InventoryTransaction, InventoryTransaction.id == InventoryMovement.transaction_id)
                                .join(Product, Product.id == InventoryMovement.product_id)
                                .where(InventoryMovement.business_id == inv.business_id,
                                       InventoryTransaction.accounting_date <= as_of)
                                .group_by(Product.kind))
        for kind, amount in values:
            stocks[inventory_asset(inventory, kind)] += amount
        for account_id, stock in stocks.items():
            balance = ledger_balance(inv, account_id, as_of)
            rows.append({"control": "inventory", "account_id": account_id,
                         "subledger": stock, "ledger": balance, "difference": balance - stock})

    received = dict(inv.db.execute(select(GoodsReceipt.clearing_account_id, func.sum(GoodsReceiptLine.value))
                    .join(GoodsReceiptLine, GoodsReceiptLine.receipt_id == GoodsReceipt.id)
                    .where(GoodsReceipt.business_id == inv.business_id, GoodsReceipt.accounting_date <= as_of)
                    .group_by(GoodsReceipt.clearing_account_id)).all())
    billed = dict(inv.db.execute(select(GoodsReceipt.clearing_account_id, func.sum(ReceiptInvoiceMatch.value))
                  .join(GoodsReceiptLine, GoodsReceiptLine.receipt_id == GoodsReceipt.id)
                  .join(ReceiptInvoiceMatch, ReceiptInvoiceMatch.receipt_line_id == GoodsReceiptLine.id)
                  .join(SupplierInvoiceLine, SupplierInvoiceLine.id == ReceiptInvoiceMatch.invoice_line_id)
                  .join(SupplierInvoice, SupplierInvoice.id == SupplierInvoiceLine.invoice_id)
                  .where(GoodsReceipt.business_id == inv.business_id, SupplierInvoice.accounting_date <= as_of,
                         SupplierInvoice.posted.is_(True)).group_by(GoodsReceipt.clearing_account_id)).all())
    returned = dict(inv.db.execute(select(GoodsReceipt.clearing_account_id, func.sum(PurchaseReturnLine.stock_value))
                     .join(PurchaseReturn, PurchaseReturn.receipt_id == GoodsReceipt.id)
                     .join(PurchaseReturnLine, PurchaseReturnLine.return_id == PurchaseReturn.id)
                     .where(GoodsReceipt.business_id == inv.business_id, PurchaseReturn.accounting_date <= as_of)
                     .group_by(GoodsReceipt.clearing_account_id)).all())
    purchase = inv.db.get(PurchasePolicy, inv.business_id)
    if purchase:
        received.setdefault(purchase.clearing_account_id, ZERO)
    for account_id, amount in received.items():
        expected = amount - billed.get(account_id, ZERO) - returned.get(account_id, ZERO)
        balance = -ledger_balance(inv, account_id, as_of)
        rows.append({"control": "receipt_clearing", "account_id": account_id,
                     "subledger": expected, "ledger": balance, "difference": balance - expected})

    from app.modules.manufacturing.completion import amounts
    from app.modules.manufacturing.models import ManufacturingOrder, ManufacturingPolicy

    wip_balances = defaultdict(lambda: ZERO)
    manufacturing = inv.db.get(ManufacturingPolicy, inv.business_id)
    if manufacturing:
        wip_balances[manufacturing.wip_account_id] = ZERO
    for order in inv.db.scalars(select(ManufacturingOrder).where(
        ManufacturingOrder.business_id == inv.business_id, ManufacturingOrder.wip_account_id.is_not(None),
    )):
        wip_balances[order.wip_account_id] += amounts(inv, order, as_of)["remaining_wip"]
    for account_id, expected in wip_balances.items():
        balance = ledger_balance(inv, account_id, as_of)
        rows.append({"control": "manufacturing_wip", "account_id": account_id,
                     "subledger": expected, "ledger": balance, "difference": balance - expected})

    for sales, label in [(True, "receivables"), (False, "payables")]:
        controls = open_items(inv, as_of, sales=sales)["controls"]
        policy = inv.db.get(SalesPolicy if sales else PurchasePolicy, inv.business_id)
        if policy:
            controls.setdefault(policy.receivable_account_id if sales else policy.payable_account_id, ZERO)
        for account_id, expected in controls.items():
            balance = ledger_balance(inv, account_id, as_of) * (1 if sales else -1)
            rows.append({"control": label, "account_id": account_id,
                         "subledger": expected, "ledger": balance, "difference": balance - expected})
    return rows


def party_movements(inv, party_id, as_of, *, sales):
    invoice = SalesInvoice if sales else SupplierInvoice
    party = invoice.customer_id if sales else invoice.supplier_id
    returned = SalesReturn if sales else PurchaseReturn
    payment_invoice = PaymentAllocation.sale_id if sales else PaymentAllocation.supplier_invoice_id
    advance_invoice = AdvanceAllocation.sale_id if sales else AdvanceAllocation.supplier_invoice_id
    gross_credit = returned.subtotal + returned.tax if sales else returned.total
    refunded = returned.refunded if sales else returned.reimbursed
    posted = invoice.status.in_(["posted", "reversed"]) if sales else invoice.posted.is_(True)
    header_filter = (invoice.business_id == inv.business_id, party == party_id, posted)
    events = [("invoice", day, reference, amount)
              for day, reference, amount in inv.db.execute(select(
                  invoice.accounting_date, invoice.reference, invoice.total,
              ).where(*header_filter, invoice.accounting_date <= as_of))]
    events.extend(("payment", day, reference, -amount)
                  for day, reference, amount in inv.db.execute(select(
                      Payment.accounting_date, Payment.reference, PaymentAllocation.amount,
                  ).join(PaymentAllocation, PaymentAllocation.payment_id == Payment.id)
                   .join(invoice, invoice.id == payment_invoice).where(*header_filter, Payment.accounting_date <= as_of)))
    events.extend(("advance_allocation", day, reference, -amount)
                  for day, reference, amount in inv.db.execute(select(
                      AdvanceAllocation.accounting_date, invoice.reference, AdvanceAllocation.amount,
                  ).join(invoice, invoice.id == advance_invoice)
                   .where(*header_filter, AdvanceAllocation.accounting_date <= as_of)))
    events.extend(("advance_correction", day, reference, amount)
                  for day, reference, amount in inv.db.execute(select(
                      AdvanceAllocation.reversed_on, invoice.reference, AdvanceAllocation.amount,
                  ).join(invoice, invoice.id == advance_invoice)
                   .where(*header_filter, AdvanceAllocation.reversed_on <= as_of)))
    for day, reference, amount, refund in inv.db.execute(select(
        returned.accounting_date, returned.reference, gross_credit, refunded,
    ).join(invoice, invoice.id == returned.invoice_id).where(*header_filter, returned.accounting_date <= as_of)):
        events.append(("return", day, reference, -amount))
        if refund:
            events.append(("refund" if sales else "reimbursement", day, reference, refund))
    note_invoice = CommercialNote.sale_id if sales else CommercialNote.supplier_invoice_id
    events.extend((f"{kind}_note", day, number, amount)
                  for kind, day, number, amount in inv.db.execute(select(
                      CommercialNote.kind, CommercialNote.accounting_date, CommercialNote.number, CommercialNote.balance_change,
                  ).join(invoice, invoice.id == note_invoice).where(*header_filter, CommercialNote.accounting_date <= as_of))
                  if amount)
    order = {"invoice": 0, "payment": 1, "advance_allocation": 2, "advance_correction": 3, "return": 4, "credit_note": 4, "debit_note": 4, "refund": 5, "reimbursement": 5}
    balance = ZERO
    lines = []
    for event, day, reference, amount in sorted(events, key=lambda item: (item[1], order[item[0]], item[2], item[3])):
        balance += amount
        lines.append({"event": event, "date": day, "reference": reference, "amount": amount, "running_balance": balance})
    return lines
