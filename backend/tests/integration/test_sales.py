from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

from sqlalchemy import func, select

from app.db.model_registry import JournalEntryLine
from tests.integration.test_inventory import API, DAY, get, post, setup


def prepare(client, stock="5", tax_rate="0"):
    product, unit, warehouse, _ = setup(client, fractional=True)
    product_response = client.patch(API + f"/products/{product}", json={
        "version": 1, "retail_price": "100", "wholesale_price": "85", "minimum_selling_price": "80",
    })
    assert product_response.status_code == 200, product_response.text
    control = {
        name: post(client, "/accounts", {"code": code, "name": code, "kind": kind})["id"]
        for name, code, kind in [
            ("receivable_account_id", "AR", "asset"), ("revenue_account_id", "REV", "income"),
            ("cost_account_id", "COGS", "expense"), ("tax_account_id", "TAX", "liability"),
            ("cash", "CASH", "asset"),
        ]
    }
    configured = client.put(API + "/sales/policy", json={
        **{key: value for key, value in control.items() if key != "cash"}, "tax_rate": tax_rate,
    })
    assert configured.status_code == 200, configured.text
    method = client.put(API + "/payments/methods", json={"name": "Cash", "account_id": control["cash"]})
    assert method.status_code == 200, method.text
    customer = client.post(API + "/customers", json={"code": "C1", "name": "Customer", "credit_limit": "200"})
    assert customer.status_code == 201, customer.text
    line = {"product_id": product, "unit_id": unit, "quantity": "1"}
    post(client, "/inventory/openings", {
        **line, "quantity": stock, "warehouse_id": warehouse, "reference": "OPEN-SALES",
        "accounting_date": DAY, "reason": "Initial stock", "unit_cost": "25",
    })
    return {
        "reference": "SALE-1", "customer_id": customer.json()["id"], "warehouse_id": warehouse,
        "accounting_date": DAY, "lines": [line],
    }, method.json()["id"], control


def balance(client):
    return sum(Decimal(row["on_hand"]) for row in get(client, "/inventory/balances")["items"])


def test_credit_settlement_and_historical_return(logged_in, seeded):
    payload, method, accounts = prepare(logged_in)
    draft = post(logged_in, "/sales/invoices", payload)
    assert balance(logged_in) == 5
    path = f"/sales/invoices/{draft['id']}"
    sale = post(logged_in, path + "/post", None, expected=200)
    assert Decimal(sale["cost"]) == 25
    settlement = {
        "invoice_type": "sale", "invoice_id": sale["id"], "method_id": method,
        "amount": "40", "accounting_date": DAY, "reference": "PAY-1",
    }
    first = post(logged_in, "/payments", settlement, key="settle-1")
    assert post(logged_in, "/payments", settlement, key="settle-1") == first
    post(logged_in, "/payments", {**settlement, "amount": "61"}, expected=422)
    assert Decimal(get(logged_in, path)["outstanding"]) == 60
    posted = logged_in.get(API + path + "/print")
    assert posted.status_code == 200 and "60.00" in posted.text
    sessions, _, _ = seeded
    with sessions() as db:
        for account, expected in [("receivable_account_id", 60), ("cash", 40), ("cost_account_id", 25)]:
            assert db.scalar(select(func.sum(JournalEntryLine.debit - JournalEntryLine.credit)).where(
                JournalEntryLine.account_id == accounts[account],
            )) == expected

    old_price = logged_in.patch(API + f"/products/{payload['lines'][0]['product_id']}", json={"version": 2, "purchase_price": "900"})
    assert old_price.status_code == 200
    result = post(logged_in, "/sales/returns", {
        "invoice_id": sale["id"], "reference": "RET-1", "accounting_date": DAY, "reason": "Returned unopened",
        "lines": [{"allocation_id": sale["lines"][0]["allocations"][0]["id"],
                   "quantity": "0.5", "disposition": "resalable"}],
    })
    assert Decimal(result["lines"][0]["cost"]) == Decimal("12.50")
    assert balance(logged_in) == Decimal("4.5")
    assert Decimal(get(logged_in, path)["outstanding"]) == 10
    assert get(logged_in, "/inventory/reconciliation")["journal_differences"] == 0


def test_checkout_concurrent_overselling_and_retry(logged_in):
    payload, method, _ = prepare(logged_in, stock="1")
    checkout = {**payload, "customer_id": None, "payment": {"method_id": method, "reference": "POS", "amount": "100"}}
    with ThreadPoolExecutor(max_workers=2) as executor:
        attempts = list(executor.map(lambda key: logged_in.post(
            API + "/sales/checkout", json={**checkout, "reference": key}, headers={"Idempotency-Key": key},
        ), ["POS-1", "POS-2"]))
    assert sorted(response.status_code for response in attempts) == [201, 409], [item.text for item in attempts]
    sale = next(response.json() for response in attempts if response.status_code == 201)
    replay = post(logged_in, "/sales/checkout", {**checkout, "reference": sale["reference"]}, key=sale["reference"])
    assert replay["id"] == sale["id"]
    assert Decimal(replay["paid"]) == 100
    assert balance(logged_in) == 0
    assert get(logged_in, "/sales/invoices")["total"] == 1


def test_invalid_checkout_payment_rolls_back_stock_and_document(logged_in):
    payload, method, _ = prepare(logged_in)
    checkout = {**payload, "customer_id": None, "payment": {
        "method_id": method, "reference": "POS", "amount": "100",
    }}
    disabled = logged_in.put(API + "/payments/methods", json={
        "name": "Cash", "account_id": get(logged_in, "/payments/methods")[0]["account_id"], "active": False,
    })
    assert disabled.status_code == 200
    post(logged_in, "/sales/checkout", checkout, expected=422)
    assert balance(logged_in) == 5
    assert get(logged_in, "/sales/invoices")["total"] == 0


def test_taxed_cash_return_refunds_original_payment(logged_in, seeded):
    payload, method, accounts = prepare(logged_in, tax_rate="10")
    sale = post(logged_in, "/sales/checkout", {
        **payload, "customer_id": None,
        "payment": {"method_id": method, "reference": "POS-TAX", "amount": "110"},
    })
    returned = post(logged_in, "/sales/returns", {
        "invoice_id": sale["id"], "reference": "RET-CASH", "accounting_date": DAY, "reason": "Box damaged",
        "refund_payment_id": sale["payments"][0]["id"],
        "lines": [{"allocation_id": sale["lines"][0]["allocations"][0]["id"],
                   "quantity": "1", "disposition": "quarantined"}],
    })
    assert Decimal(returned["tax"]) == 10
    assert Decimal(returned["refunded"]) == 110
    assert Decimal(get(logged_in, f"/sales/invoices/{sale['id']}")["outstanding"]) == 0
    assert Decimal(get(logged_in, "/sales/availability", product_id=payload["lines"][0]["product_id"],
                       warehouse_id=payload["warehouse_id"])["available"]) == 4
    assert balance(logged_in) == 5
    sessions, _, _ = seeded
    with sessions() as db:
        for field in ("tax_account_id", "cash", "receivable_account_id", "revenue_account_id", "cost_account_id"):
            assert db.scalar(select(func.sum(JournalEntryLine.debit - JournalEntryLine.credit)).where(
                JournalEntryLine.account_id == accounts[field],
            )) == 0


def test_cashier_can_checkout_but_cannot_discount_or_refund(logged_in):
    payload, method, _ = prepare(logged_in)
    cashier = next(role for role in get(logged_in, "/roles")["items"] if role["name"] == "Cashier")
    user = logged_in.post(API + "/users", json={
        "name": "Checkout operator", "email": "cashier@example.com", "password": "cashier-test-password",
        "role_ids": [cashier["id"]],
    })
    assert user.status_code == 201, user.text
    login = logged_in.post(API + "/auth/login", json={
        "business": "demo", "email": "cashier@example.com", "password": "cashier-test-password",
    })
    assert login.status_code == 200, login.text
    headers = {"Authorization": f"Bearer {login.json()['access_token']}", "Idempotency-Key": "cashier-pos"}
    discounted = logged_in.post(API + "/sales/checkout", headers=headers, json={
        **payload, "lines": [{**payload["lines"][0], "discount": "5"}],
    })
    assert discounted.status_code == 403, discounted.text
    checkout = logged_in.post(API + "/sales/checkout", headers=headers, json={
        **payload, "payment": {"method_id": method, "reference": "CASHIER", "amount": "100"},
    })
    assert checkout.status_code == 201, checkout.text
    invoice = checkout.json()
    rejected = logged_in.post(API + "/sales/returns", headers=headers, json={
        "invoice_id": invoice["id"], "reference": "CASHIER-RET", "accounting_date": DAY, "reason": "Unauthorized",
        "refund_payment_id": invoice["payments"][0]["id"],
        "lines": [{"allocation_id": invoice["lines"][0]["allocations"][0]["id"],
                   "quantity": "1", "disposition": "resalable"}],
    })
    assert rejected.status_code == 403, rejected.text
