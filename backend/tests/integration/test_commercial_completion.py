from decimal import Decimal

from tests.integration.test_accounting import account
from tests.integration.test_inventory import API, DAY, get, post, setup
from tests.integration.test_sales import prepare


def test_paid_sale_credit_creates_non_cash_balance_and_reconciles(logged_in):
    c = logged_in
    data, method, accounts = prepare(c, tax_rate="10")
    first = post(c, "/sales/checkout", {
        **data, "payment": {"method_id": method, "reference": "PAYMENT-A", "amount": "110"},
    })
    credit_account = account(c, "NOTE-CREDITS", "liability")
    payload = {
        "invoice_type": "sale", "invoice_id": first["id"], "kind": "credit", "number": "CN-001",
        "accounting_date": "2026-02-01", "net": "20", "reason": "Post-sale price reduction", "use_original_tax": True,
        "adjustment_account_id": accounts["revenue_account_id"], "credit_account_id": credit_account,
    }
    credit = post(c, "/commercial-notes", payload, key="note-1")
    assert post(c, "/commercial-notes", payload, key="note-1") == credit
    assert Decimal(credit["tax"]) == 2
    assert Decimal(credit["unapplied"]) == 22 and Decimal(credit["balance_change"]) == 0
    detailed = get(c, f"/sales/invoices/{first['id']}")
    line = detailed["lines"][0]
    post(c, "/sales/returns", {
        "invoice_id": first["id"], "reference": "OVER-CREDIT", "reason": "Refund already credited invoice",
        "accounting_date": "2026-02-01", "refund_payment_id": detailed["payments"][0]["id"],
        "lines": [{"allocation_id": line["allocations"][0]["id"], "quantity": "1", "disposition": "resalable"}],
    }, expected=422)
    advance = next(row for row in get(c, "/accounting/advances")["items"] if row["commercial_note_id"] == credit["id"])
    assert advance["liquid_account_id"] is None
    next_sale = post(c, "/sales/checkout", {**data, "reference": "NEXT-SALE", "accounting_date": "2026-02-02"})
    applied = post(c, f"/accounting/advances/{advance['id']}/allocate", {
        "invoice_id": next_sale["id"], "accounting_date": "2026-02-02", "amount": "22",
    })
    assert Decimal(get(c, f"/sales/invoices/{next_sale['id']}")["outstanding"]) == 88
    debit = post(c, "/commercial-notes", {
        **payload, "invoice_id": next_sale["id"], "kind": "debit", "number": "DN-001",
        "accounting_date": "2026-02-03", "net": "5",
    })
    assert Decimal(debit["balance_change"]) == Decimal("5.50")
    assert Decimal(get(c, "/accounting/receivables", as_of="2026-02-02")["outstanding"]) == 88
    assert Decimal(get(c, "/accounting/receivables", as_of="2026-02-03")["outstanding"]) == Decimal("93.50")
    reverse = {"number": "CN-UNDO", "accounting_date": "2026-02-04", "reason": "Revoke price reduction"}
    post(c, f"/commercial-notes/{credit['id']}/reverse", reverse, expected=422)
    post(c, f"/accounting/advances/{advance['id']}/allocations/{applied['id']}/correct", {
        "accounting_date": "2026-02-04", "reason": "Undo application",
    }, expected=200)
    post(c, f"/commercial-notes/{credit['id']}/reverse", reverse, expected=200)
    assert Decimal(get(c, f"/accounting/advances/{advance['id']}")["unapplied"]) == 0
    assert Decimal(get(c, f"/sales/invoices/{first['id']}")["outstanding"]) == 0
    assert Decimal(get(c, f"/sales/invoices/{next_sale['id']}")["outstanding"]) == Decimal("115.50")
    assert all(Decimal(row["difference"]) == 0 for row in get(c, "/accounting/statements/balance-sheet")["control_reconciliation"])


def test_third_party_freight_capitalizes_and_remains_a_separate_payable(logged_in):
    c = logged_in
    product, unit, warehouse, _ = setup(c)
    goods = post(c, "/suppliers", {"code": "GOODS", "name": "Goods company"})
    carrier = post(c, "/suppliers", {"code": "FREIGHT", "name": "Freight company"})
    payable = account(c, "FREIGHT-AP", "liability")
    clearing = account(c, "FREIGHT-CLEAR", "liability")
    variance = account(c, "FREIGHT-RETURN", "expense")
    configured = c.put(API + "/purchases/policy", json={
        "payable_account_id": payable, "clearing_account_id": clearing, "variance_account_id": variance,
    })
    assert configured.status_code == 200, configured.text
    order = post(c, "/purchases/orders", {
        "reference": "FREIGHT-PO", "supplier_id": goods["id"], "warehouse_id": warehouse,
        "lines": [{"product_id": product, "unit_id": unit, "quantity": "10", "unit_cost": "5"}],
    })
    post(c, f"/purchases/orders/{order['id']}/approve", None, expected=200)
    payload = {"order_id": order["id"], "reference": "FREIGHT-RECEIPT", "accounting_date": DAY,
               "external_freight": {"supplier_id": carrier["id"], "reference": "CARRIER-1", "amount": "20"},
               "lines": [{"order_line_id": order["lines"][0]["id"], "quantity": "10"}]}
    receipt = post(c, "/purchases/receipts", payload, key="freight-1")
    assert post(c, "/purchases/receipts", payload, key="freight-1") == receipt
    bill = get(c, f"/purchases/invoices/{receipt['freight_invoice_id']}")
    assert bill["supplier_id"] == carrier["id"] and bill["source_kind"] == "freight"
    assert Decimal(bill["outstanding"]) == 20
    assert Decimal(get(c, "/inventory/balances")["items"][0]["value"]) == 70
    line_id = receipt["lines"][0]["id"]
    returned = post(c, "/purchases/returns/receipt", {
        "reference": "FREIGHT-RET", "reason": "Partial return", "accounting_date": DAY, "receipt_id": receipt["id"],
        "lines": [{"receipt_line_id": line_id, "quantity": "2"}],
    })
    assert Decimal(returned["total"]) == 10
    assert Decimal(returned["lines"][0]["freight_expensed"]) == 4
    assert Decimal(get(c, "/inventory/balances")["items"][0]["value"]) == 56
    invoice = post(c, "/purchases/invoices", {
        "reference": "GOODS-1", "supplier_id": goods["id"], "accounting_date": DAY,
        "lines": [{"receipt_line_id": line_id, "base_quantity": "8"}],
    })
    billed = post(c, f"/purchases/invoices/{invoice['id']}/post", None, expected=200)
    assert Decimal(billed["total"]) == 40
    debit = post(c, "/commercial-notes", {
        "invoice_type": "purchase", "invoice_id": billed["id"], "kind": "debit", "number": "SUP-DN-1",
        "reason": "Supplier concession", "accounting_date": DAY, "net": "5", "adjustment_account_id": variance,
    })
    assert Decimal(debit["balance_change"]) == -5
    assert Decimal(get(c, "/accounting/payables", as_of=DAY)["outstanding"]) == 55
    assert Decimal(get(c, "/inventory/balances")["items"][0]["value"]) == 56
    assert get(c, "/inventory/reconciliation")["journal_differences"] == 0
    assert all(Decimal(row["difference"]) == 0 for row in get(c, "/accounting/statements/balance-sheet")["control_reconciliation"])
