from decimal import Decimal

from tests.integration.test_inventory import API, DAY, get, post
from tests.integration.test_sales import prepare


def account(client, code, kind, **fields):
    return post(client, "/accounting/accounts", {"code": code, "name": code, "kind": kind, **fields})["id"]


def document(client, reference, debit, credit, amount="100", **fields):
    return post(client, "/accounting/journals", {
        "reference": reference, "memo": reference, "accounting_date": DAY,
        "lines": [{"account_id": debit, "debit": amount}, {"account_id": credit, "credit": amount}],
        **fields,
    })


def test_opening_transfers_expenses_and_statements(logged_in):
    c = logged_in
    cash = account(c, "CASH", "asset", liquid_kind="cash")
    bank = account(c, "BANK", "asset", liquid_kind="bank")
    equity = account(c, "CAPITAL", "equity", cash_flow_category="financing")
    rent = account(c, "RENT", "expense")
    post(c, "/accounting/journals", {
        "reference": "INVALID", "memo": "Unbalanced", "accounting_date": DAY,
        "lines": [{"account_id": cash, "debit": "10"}, {"account_id": equity, "credit": "11"}],
    }, expected=422)
    assert get(c, "/accounting/journals")["total"] == 0

    opening = document(c, "OPEN", cash, equity, kind="opening")
    path = f"/accounting/journals/{opening['id']}/post"
    first = post(c, path, None, expected=200, key="opening")
    assert post(c, path, None, expected=200, key="opening") == first
    repeated = document(c, "SECOND", cash, equity, kind="opening")
    post(c, f"/accounting/journals/{repeated['id']}/post", None, expected=422)
    transfer = {"reference": "DEPOSIT", "memo": "Cash to bank", "accounting_date": DAY,
                "from_account_id": cash, "to_account_id": bank, "amount": "40"}
    result = post(c, "/accounting/transfers", transfer, key="deposit")
    assert result == post(c, "/accounting/transfers", transfer, key="deposit")
    assert Decimal(get(c, "/accounting/statements/cash-flow", as_of=DAY)["totals"]["closing_cash"]) == 100
    assert Decimal(get(c, "/accounting/statements/profit-loss", as_of=DAY)["totals"]["net_income"]) == 0

    expense = post(c, "/expenses", {"reference": "RENT", "memo": "Rent", "accounting_date": "2026-01-02",
                                   "expense_account_id": rent, "payment_account_id": bank, "amount": "15"})
    post(c, f"/expenses/{expense['id']}/post", None, expected=200)
    trial = get(c, "/accounting/statements/trial-balance")["totals"]
    assert Decimal(trial["debit"]) == Decimal(trial["credit"]) == 100
    sheet = get(c, "/accounting/statements/balance-sheet")["totals"]
    assert Decimal(sheet["assets"]) == Decimal(sheet["equity"]) == 85
    assert Decimal(sheet["difference"]) == 0
    flow = get(c, "/accounting/statements/cash-flow", from_date="2026-01-02")["totals"]
    assert Decimal(flow["opening_cash"]) == 100
    assert Decimal(flow["net_change"]) == -15
    ledger = get(c, "/accounting/general-ledger", account_id=bank, from_date="2026-01-02")
    assert Decimal(ledger["opening_balance"]) == 40
    assert Decimal(ledger["items"][0]["running_balance"]) == 25


def test_historical_receivables_and_period_locks(logged_in):
    c = logged_in
    payload, method, _ = prepare(c)
    sale = post(c, "/sales/checkout", payload)
    payment = {"method_id": method, "invoice_id": sale["id"], "invoice_type": "sale", "amount": "40",
               "reference": "PAY-AFTER", "accounting_date": "2026-02-02"}
    post(c, "/payments", payment)
    january = get(c, "/accounting/receivables", as_of="2026-01-31")
    february = get(c, "/accounting/receivables", as_of="2026-02-03")
    assert Decimal(january["aging"]["1–30"]) == 100
    assert Decimal(february["aging"]["31–60"]) == 60
    assert Decimal(january["control_reconciliation"][0]["difference"]) == 0
    assert Decimal(february["control_reconciliation"][0]["difference"]) == 0
    activity = get(c, f"/customers/{sale['customer_id']}/ledger", as_of="2026-02-03")["movements"]
    assert [row["event"] for row in activity] == ["invoice", "payment"]
    assert Decimal(activity[-1]["running_balance"]) == 60
    period = post(c, "/accounting/periods", {"name": "January", "starts_on": DAY, "ends_on": "2026-01-31"})
    post(c, f"/accounting/periods/{period['id']}/close", None, expected=200)
    post(c, "/payments", {**payment, "accounting_date": DAY, "reference": "BACKDATE"}, expected=409)
    post(c, f"/accounting/periods/{period['id']}/reopen", None, expected=200)
    post(c, "/payments", {**payment, "accounting_date": DAY, "reference": "REOPENED"})
    assert Decimal(get(c, "/accounting/receivables", as_of=DAY)["outstanding"]) == 60


def test_bank_import_matching_and_cash_count(logged_in):
    c = logged_in
    cash = account(c, "CASH", "asset", liquid_kind="cash")
    bank = account(c, "BANK", "asset", liquid_kind="bank")
    equity = account(c, "CAPITAL", "equity")
    variance = account(c, "SHORTAGE", "expense")
    opening = document(c, "OPEN", cash, equity, kind="opening")
    post(c, f"/accounting/journals/{opening['id']}/post", None, expected=200)
    post(c, "/accounting/transfers", {"reference": "TO-BANK", "memo": "Deposit", "accounting_date": DAY,
                                      "from_account_id": cash, "to_account_id": bank, "amount": "8"})
    post(c, "/accounting/transfers", {"reference": "TO-BANK-2", "memo": "Second deposit", "accounting_date": DAY,
                                      "from_account_id": cash, "to_account_id": bank, "amount": "12"})
    payload = {"account_id": bank, "reference": "BANK-STATEMENT", "starts_on": DAY, "ends_on": DAY,
               "opening_balance": "0", "closing_balance": "20",
               "lines": [{"external_id": "BANK-001", "accounting_date": DAY, "amount": "20", "description": "Deposit"}]}
    imported = post(c, "/accounting/bank-imports", payload, key="import")
    assert post(c, "/accounting/bank-imports", payload, key="import") == imported
    post(c, "/accounting/bank-imports", {**payload, "reference": "DUPLICATE"}, expected=422)
    session = post(c, "/accounting/reconciliations", {"account_id": bank, "bank_import_id": imported["id"],
                   "as_of": DAY, "statement_balance": "20", "memo": "Bank statement"})
    path = f"/accounting/reconciliations/{session['id']}"
    post(c, path + "/finalize", None, expected=422)
    bank_lines = get(c, "/accounting/cash-bank-books/bank", account_id=bank)["items"]
    group = {"statement_line_ids": [imported["lines"][0]["id"]], "journal_line_ids": [line["id"] for line in bank_lines]}
    post(c, path + "/match-groups", {**group, "journal_line_ids": [bank_lines[0]["id"]]}, expected=422)
    matched = post(c, path + "/match-groups", group, key="group-match")
    assert post(c, path + "/match-groups", group, key="group-match") == matched
    post(c, path + "/match-groups", group, expected=422)
    assert post(c, path + "/finalize", None, expected=200)["finalized"]
    closing = post(c, "/accounting/cash-closings", {"account_id": cash, "as_of": DAY, "memo": "Count",
                                                  "statement_balance": "78", "variance_account_id": variance})
    assert Decimal(closing["difference"]) == -2
    assert Decimal(get(c, "/accounting/cash-bank-books/cash")["closing_balance"]) == 78


def test_advance_allocation_does_not_move_cash_twice(logged_in):
    c = logged_in
    payload, _, _ = prepare(c)
    sale = post(c, "/sales/checkout", payload)
    cash = account(c, "ADV-CASH", "asset", liquid_kind="cash")
    liabilities = account(c, "ADV-CUSTOMER", "liability", cash_flow_category="operating")
    advance = post(c, "/accounting/advances", {
        "direction": "customer", "party_id": sale["customer_id"], "liquid_account_id": cash,
        "advance_account_id": liabilities, "reference": "ADV-1", "accounting_date": DAY, "amount": "70",
    })
    path = f"/accounting/advances/{advance['id']}"
    allocation = {"invoice_id": sale["id"], "accounting_date": "2026-02-01", "amount": "40"}
    applied = post(c, path + "/allocate", allocation, key="advance-allocation")
    assert post(c, path + "/allocate", allocation, key="advance-allocation") == applied
    post(c, path + "/allocate", {**allocation, "amount": "31"}, expected=422)
    assert Decimal(get(c, path)["unapplied"]) == 30
    assert Decimal(get(c, "/accounting/cash-bank-books/cash")["closing_balance"]) == 70
    assert Decimal(get(c, "/accounting/receivables", as_of="2026-01-31")["outstanding"]) == 100
    assert Decimal(get(c, "/accounting/receivables", as_of="2026-02-01")["outstanding"]) == 60
    assert all(Decimal(row["difference"]) == 0 for row in
               get(c, "/accounting/statements/balance-sheet")["control_reconciliation"])


def test_expense_receipt_replay_and_readback(logged_in):
    c = logged_in
    cash = account(c, "CASH", "asset", liquid_kind="cash")
    rent = account(c, "RENT", "expense")
    expense = post(c, "/expenses", {"reference": "RENT", "memo": "Rent", "accounting_date": DAY,
                                   "expense_account_id": rent, "payment_account_id": cash, "amount": "15"})
    path = f"/expenses/{expense['id']}/attachments"
    content = b"%PDF-1.4\n% Receipt fixture"
    receipt = c.post(API + path, params={"filename": "receipt.pdf"}, content=content)
    assert receipt.status_code == 201, receipt.text
    replay = c.post(API + path, params={"filename": "receipt.pdf"}, content=content)
    assert replay.json() == receipt.json()
    attachment = c.get(API + path + "/" + receipt.json()["id"])
    assert attachment.status_code == 200 and attachment.content == content
    assert len(get(c, path)) == 1


def test_party_opening_and_supplier_expense_settle_through_controls(logged_in):
    c = logged_in
    sale, method, accounts = prepare(c)
    equity = account(c, "PARTY-OPEN", "equity")
    opening = post(c, "/opening-balance-drafts", {
        "party_id": sale["customer_id"], "role": "customer", "reference": "OPEN-CUST",
        "accounting_date": DAY, "amount": "75", "currency": "PKR",
        "offset_account_id": equity,
    })
    path = f"/opening-balance-drafts/{opening['id']}/post"
    posted = post(c, path, None, key="opening-party", expected=200)
    assert post(c, path, None, key="opening-party", expected=200) == posted
    assert posted["status"] == "posted" and posted["account_id"] == accounts["receivable_account_id"]
    assert Decimal(get(c, "/accounting/receivables", as_of=DAY)["outstanding"]) == 75
    post(c, "/payments", {"invoice_type": "sale", "invoice_id": posted["sale_id"], "method_id": method,
                           "reference": "OPEN-PAY", "accounting_date": DAY, "amount": "25"})

    supplier = post(c, "/suppliers", {"code": "EXP-SUP", "name": "Expense supplier"})
    payable = account(c, "EXP-AP", "liability")
    clearing = account(c, "EXP-GRNI", "liability")
    assert c.put(API + "/purchases/policy", json={
        "payable_account_id": payable, "clearing_account_id": clearing,
    }).status_code == 200
    expense_account = account(c, "EXP-RENT", "expense")
    expense = post(c, "/expenses", {"reference": "SUP-RENT", "memo": "Rent due", "accounting_date": DAY,
                                    "expense_account_id": expense_account, "payment_account_id": payable,
                                    "supplier_id": supplier["id"], "amount": "60"})
    billed = post(c, f"/expenses/{expense['id']}/post", None, expected=200)
    assert Decimal(get(c, "/accounting/payables", as_of=DAY)["outstanding"]) == 60
    post(c, "/payments", {"invoice_type": "purchase", "invoice_id": billed["supplier_invoice_id"],
                           "method_id": method, "reference": "RENT-PAY", "accounting_date": DAY, "amount": "10"})
    assert Decimal(get(c, "/accounting/payables", as_of=DAY)["outstanding"]) == 50
    supplier_opening = post(c, "/opening-balance-drafts", {
        "party_id": supplier["id"], "role": "supplier", "reference": "OPEN-SUP",
        "accounting_date": DAY, "amount": "20", "currency": "PKR", "offset_account_id": equity,
    })
    supplier_posted = post(c, f"/opening-balance-drafts/{supplier_opening['id']}/post", None, expected=200)
    assert supplier_posted["supplier_invoice_id"] and supplier_posted["account_id"] == payable
    assert Decimal(get(c, "/accounting/payables", as_of=DAY)["outstanding"]) == 70
    statement = get(c, "/accounting/statements/balance-sheet", as_of=DAY)
    assert all(Decimal(row["difference"]) == 0 for row in statement["control_reconciliation"])


def test_advance_correction_reallocates_without_cash_movement(logged_in):
    c = logged_in
    payload, _, _ = prepare(c)
    first = post(c, "/sales/checkout", payload)
    second = post(c, "/sales/checkout", {**payload, "reference": "ADV-TARGET"})
    cash = account(c, "CORR-CASH", "asset", liquid_kind="cash")
    liability = account(c, "CORR-ADV", "liability")
    advance = post(c, "/accounting/advances", {
        "direction": "customer", "party_id": first["customer_id"], "liquid_account_id": cash,
        "advance_account_id": liability, "reference": "CORRECT-1", "accounting_date": DAY, "amount": "70",
    })
    path = f"/accounting/advances/{advance['id']}"
    allocation = post(c, path + "/allocate", {"invoice_id": first["id"], "accounting_date": DAY, "amount": "40"})
    payload = {"accounting_date": "2026-02-01", "reason": "Wrong invoice", "replacement_invoice_id": second["id"]}
    correction_path = path + f"/allocations/{allocation['id']}/correct"
    corrected = post(c, correction_path, payload, expected=200, key="advance-correct")
    assert post(c, correction_path, payload, expected=200, key="advance-correct") == corrected
    january = {item["id"]: item["outstanding"] for item in get(c, "/accounting/receivables", as_of=DAY)["items"]}
    february = {item["id"]: item["outstanding"] for item in get(c, "/accounting/receivables", as_of="2026-02-01")["items"]}
    assert Decimal(january[first["id"]]) == Decimal(february[second["id"]]) == 60
    assert Decimal(january[second["id"]]) == Decimal(february[first["id"]]) == 100
    assert Decimal(get(c, "/accounting/cash-bank-books/cash")["closing_balance"]) == 70
    post(c, path + "/reverse", {"accounting_date": "2026-02-01", "reason": "Still applied"}, expected=422)
    replacement = next(line for line in get(c, path)["lines"] if not line["reversed_on"])
    post(c, path + f"/allocations/{replacement['id']}/correct",
         {"accounting_date": "2026-02-02", "reason": "Reverse replacement allocation"}, expected=200)
    result = post(c, path + "/reverse", {"accounting_date": "2026-02-02", "reason": "Undo erroneous receipt"}, expected=200)
    assert result["reversed_on"] == "2026-02-02" and Decimal(result["unapplied"]) == 0
    assert Decimal(get(c, "/accounting/cash-bank-books/cash")["closing_balance"]) == 0


def test_reminders_require_approval_and_deduplicate_queue(logged_in, seeded, monkeypatch):
    from types import SimpleNamespace

    from app.modules.accounting import reminders
    from app.modules.inventory.service import InventoryService

    c = logged_in
    payload, _, _ = prepare(c)
    sale = post(c, "/sales/checkout", payload)
    path = f"/accounting/reminders/rules/{sale['customer_id']}"
    body = {"recipient": "billing@example.com", "subject": "Invoice $invoice", "body": "Balance $amount $currency",
            "grace_days": 0, "repeat_days": 7, "enabled": True}
    response = c.put(API + path, json=body, headers={"Idempotency-Key": "reminder-disabled"})
    assert response.status_code == 422, response.text
    settings = SimpleNamespace(payment_reminders_enabled=True, reminder_transport_ready=True)
    monkeypatch.setattr(reminders, "get_settings", lambda: settings)
    response = c.put(API + path, json=body, headers={"Idempotency-Key": "reminder-enabled"})
    assert response.status_code == 200, response.text
    sessions, _, business_id = seeded
    for _ in range(2):
        with sessions.begin() as db:
            reminders.queue_due(InventoryService(db, business_id))
    deliveries = get(c, "/accounting/reminders/deliveries")
    assert deliveries["total"] == 1
    sent = []
    reminders.deliver_pending(sessions, lambda *args: sent.append(args), settings)
    reminders.deliver_pending(sessions, lambda *args: sent.append(args), settings)
    assert len(sent) == 1 and sent[0][1] == "billing@example.com"
    assert get(c, "/accounting/reminders/deliveries")["items"][0]["status"] == "sent"
