from decimal import Decimal

from sqlalchemy import func, select

from app.db.model_registry import JournalEntryLine
from app.modules.inventory.models import InventoryMovement
from tests.integration.test_inventory import API, DAY, get, post, setup


def test_receive_and_invoice_without_duplicate_stock(logged_in, seeded):
    client = logged_in
    product, unit, warehouse, _ = setup(client)
    supplier = client.post(API + "/suppliers", json={
        "code": "SUP", "name": "Supplier", "payment_terms_days": 15,
    })
    assert supplier.status_code == 201, supplier.text
    supplier_id = supplier.json()["id"]
    accounts = {
        field: post(client, "/accounts", {"code": code, "name": code, "kind": "liability"})["id"]
        for field, code in [("clearing_account_id", "GRNI"), ("payable_account_id", "AP")]
    }
    policy = client.put(API + "/purchases/policy", json=accounts)
    assert policy.status_code == 200, policy.text
    order = post(client, "/purchases/orders", {
        "reference": "PO-1", "supplier_id": supplier_id, "warehouse_id": warehouse,
        "lines": [{"product_id": product, "unit_id": unit, "quantity": "10", "unit_cost": "5"}],
    })
    order_path = "/purchases/orders/" + order["id"]
    post(client, order_path + "/approve", None, expected=200)
    receipt = {
        "order_id": order["id"], "reference": "GR-1", "accounting_date": DAY,
        "lines": [{"order_line_id": order["lines"][0]["id"], "quantity": "4"}],
    }
    received = post(client, "/purchases/receipts", receipt, key="gr-1")
    assert post(client, "/purchases/receipts", receipt, key="gr-1") == received
    assert Decimal(get(client, order_path)["lines"][0]["remaining"]) == 6
    post(client, "/purchases/receipts", {
        **receipt, "reference": "GR-2", "lines": [
            {**receipt["lines"][0], "quantity": "1"}, {**receipt["lines"][0], "quantity": "6"},
        ],
    }, expected=422)
    assert get(client, "/purchases/receipts")["total"] == 1
    assert Decimal(get(client, "/inventory/balances")["items"][0]["on_hand"]) == 4

    sessions, _, business_id = seeded
    with sessions() as db:
        assert db.scalar(select(func.sum(JournalEntryLine.debit - JournalEntryLine.credit)).where(
            JournalEntryLine.account_id == accounts["clearing_account_id"],
        )) == -20

    invoice_payload = {
        "reference": "SUP-1", "supplier_id": supplier_id, "accounting_date": DAY,
        "lines": [{"receipt_line_id": received["lines"][0]["id"], "base_quantity": "4"}],
    }
    invoice = post(client, "/purchases/invoices", invoice_payload)
    assert invoice["due_date"] == "2026-01-16"
    invoice_path = "/purchases/invoices/" + invoice["id"] + "/post"
    billed = post(client, invoice_path, None, key="invoice-1", expected=200)
    assert post(client, invoice_path, None, key="invoice-1", expected=200) == billed
    assert Decimal(billed["total"]) == 20
    duplicate = post(client, "/purchases/invoices", {**invoice_payload, "reference": "SUP-2"})
    post(client, "/purchases/invoices/" + duplicate["id"] + "/post", None, expected=422)
    assert Decimal(get(client, "/inventory/balances")["items"][0]["on_hand"]) == 4
    assert get(client, "/inventory/reconciliation")["journal_differences"] == 0
    control = get(client, "/accounting/statements/balance-sheet")["control_reconciliation"]
    assert {row["control"] for row in control} == {"inventory", "receipt_clearing", "payables"}
    assert all(Decimal(row["difference"]) == 0 for row in control)
    history = get(client, f"/suppliers/{supplier_id}/transactions")
    assert history["receipts"]["items"][0]["id"] == received["id"]
    assert any(row["id"] == billed["id"] and row["posted"] for row in history["invoices"]["items"])

    with sessions() as db:
        assert db.scalar(select(func.count()).where(InventoryMovement.business_id == business_id)) == 1
        for account, expected in [("clearing_account_id", 0), ("payable_account_id", -20)]:
            assert db.scalar(select(func.sum(JournalEntryLine.debit - JournalEntryLine.credit)).where(
                JournalEntryLine.account_id == accounts[account],
            )) == expected


def test_landed_cost_tax_discount_supplier_return_and_payment(logged_in):
    client = logged_in
    product, unit, warehouse, _ = setup(client)
    supplier = client.post(API + "/suppliers", json={"code": "SUP", "name": "Supplier"}).json()
    accounts = {
        field: post(client, "/accounts", {"code": code, "name": code, "kind": kind})["id"]
        for field, code, kind in [
            ("clearing_account_id", "GRNI", "liability"), ("payable_account_id", "AP", "liability"),
            ("tax_account_id", "INPUT", "asset"), ("variance_account_id", "VAR", "expense"),
        ]
    }
    assert client.put(API + "/purchases/policy", json={**accounts, "tax_rate": "10", "over_receipt_percent": "10"}).status_code == 200
    order = post(client, "/purchases/orders", {
        "reference": "PO-LANDED", "supplier_id": supplier["id"], "warehouse_id": warehouse,
        "lines": [{"product_id": product, "unit_id": unit, "quantity": "10", "unit_cost": "5"}],
    })
    path = f"/purchases/orders/{order['id']}"
    post(client, path + "/approve", None, expected=200)
    receipt = post(client, "/purchases/receipts", {
        "order_id": order["id"], "reference": "GR-LANDED", "accounting_date": DAY, "landed_charge": "11",
        "lines": [{"order_line_id": order["lines"][0]["id"], "quantity": "11"}],
    })
    assert Decimal(receipt["lines"][0]["value"]) == 66
    invoice = post(client, "/purchases/invoices", {
        "reference": "SUP-LANDED", "supplier_id": supplier["id"], "accounting_date": DAY, "discount": "11",
        "lines": [{"receipt_line_id": receipt["lines"][0]["id"], "base_quantity": "11"}],
    })
    billed = post(client, f"/purchases/invoices/{invoice['id']}/post", None, expected=200)
    assert Decimal(billed["total"]) == Decimal("60.50")
    returned = post(client, "/purchases/returns", {
        "reference": "RET-SUP", "reason": "Authorized return", "accounting_date": DAY,
        "invoice_id": billed["id"], "lines": [{"invoice_line_id": billed["lines"][0]["id"], "quantity": "1"}],
    })
    assert Decimal(returned["total"]) == Decimal("5.50")
    assert Decimal(get(client, path)["lines"][0]["returned"]) == 1
    assert Decimal(get(client, "/inventory/balances")["items"][0]["value"]) == 60
    cash = post(client, "/accounts", {"code": "BANK", "name": "Bank", "kind": "asset"})
    method = client.put(API + "/payments/methods", json={"name": "Bank", "account_id": cash["id"]}).json()
    post(client, "/payments", {
        "method_id": method["id"], "invoice_type": "purchase", "invoice_id": billed["id"],
        "amount": "55", "reference": "PAY-SUP", "accounting_date": DAY,
    })
    assert Decimal(get(client, f"/purchases/invoices/{invoice['id']}")["outstanding"]) == 0
    assert get(client, "/inventory/reconciliation")["journal_differences"] == 0


def test_unbilled_receipt_return_reduces_clearance_and_matchable_quantity(logged_in):
    client = logged_in
    product, unit, warehouse, _ = setup(client)
    supplier = client.post(API + "/suppliers", json={"code": "SUP", "name": "Supplier"}).json()
    accounts = {
        field: post(client, "/accounts", {"code": code, "name": code, "kind": "liability"})["id"]
        for field, code in [("clearing_account_id", "GRNI"), ("payable_account_id", "AP")]
    }
    assert client.put(API + "/purchases/policy", json=accounts).status_code == 200
    order = post(client, "/purchases/orders", {
        "reference": "PO-RET", "supplier_id": supplier["id"], "warehouse_id": warehouse,
        "lines": [{"product_id": product, "unit_id": unit, "quantity": "10", "unit_cost": "5"}],
    })
    post(client, f"/purchases/orders/{order['id']}/approve", None, expected=200)
    receipt = post(client, "/purchases/receipts", {
        "order_id": order["id"], "reference": "GR-RET", "accounting_date": DAY,
        "lines": [{"order_line_id": order["lines"][0]["id"], "quantity": "4"}],
    })
    line = receipt["lines"][0]["id"]
    returned = post(client, "/purchases/returns/receipt", {
        "receipt_id": receipt["id"], "reference": "GR-RETURN", "reason": "Unbilled return", "accounting_date": DAY,
        "lines": [{"receipt_line_id": line, "quantity": "1"}],
    })
    assert Decimal(returned["total"]) == 5
    assert Decimal(get(client, f"/purchases/receipts/{receipt['id']}")["lines"][0]["unmatched"]) == 3
    draft = post(client, "/purchases/invoices", {
        "reference": "BILL-3", "supplier_id": supplier["id"], "accounting_date": DAY,
        "lines": [{"receipt_line_id": line, "base_quantity": "3"}],
    })
    billed = post(client, f"/purchases/invoices/{draft['id']}/post", None, expected=200)
    assert Decimal(billed["total"]) == 15
    assert Decimal(get(client, "/inventory/balances")["items"][0]["on_hand"]) == 3
    assert get(client, "/inventory/reconciliation")["journal_differences"] == 0
