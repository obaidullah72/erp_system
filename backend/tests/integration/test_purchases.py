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
    history = get(client, f"/suppliers/{supplier_id}/transactions")
    assert history["receipts"]["items"][0]["id"] == received["id"]
    assert any(row["id"] == billed["id"] and row["posted"] for row in history["invoices"]["items"])

    with sessions() as db:
        assert db.scalar(select(func.count()).where(InventoryMovement.business_id == business_id)) == 1
        for account, expected in [("clearing_account_id", 0), ("payable_account_id", -20)]:
            assert db.scalar(select(func.sum(JournalEntryLine.debit - JournalEntryLine.credit)).where(
                JournalEntryLine.account_id == accounts[account],
            )) == expected
