from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import func, select, text, update

from app.db.model_registry import JournalEntry, JournalEntryLine
from app.modules.inventory.models import InventoryMovement


API = "/api/v1"
DAY = "2026-01-01"


def post(client, route, payload, key=None, expected=201):
    response = client.post(API + route, json=payload, headers={"Idempotency-Key": key or str(uuid4())})
    assert response.status_code == expected, response.text
    return response.json()


def get(client, route, **params):
    response = client.get(API + route, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def setup(client, *, fractional=False):
    def master(resource, **payload):
        response = client.post(API + "/" + resource, json=payload)
        assert response.status_code == 201, response.text
        return response.json()["id"]

    unit = master("units", code="EA", name="Each", fractional=fractional, precision=int(fractional))
    product = master("products", sku="STOCK", name="Stock product", base_unit_id=unit, minimum_stock="9")
    first = master("warehouses", code="A", name="Main")
    second = master("warehouses", code="B", name="Secondary")
    accounts = {
        mapping: post(client, "/accounts", {"code": str(index), "name": mapping, "kind": kind})["id"]
        for index, (mapping, kind) in enumerate((
            ("asset_account_id", "asset"), ("opening_account_id", "equity"), ("adjustment_account_id", "expense"),
        ))
    }
    response = client.put(API + "/inventory/policy", json=accounts)
    assert response.status_code == 200, response.text
    return product, unit, first, second


def item(product, unit, warehouse, quantity, **extra):
    return dict(product_id=product, unit_id=unit, warehouse_id=warehouse, quantity=quantity, **extra)


def document(reference, **extra):
    return dict(reference=reference, reason="Inventory test", accounting_date=DAY, **extra)


def test_posting_valuation_counts_retries_and_reversal(logged_in, seeded):
    c = logged_in
    product, unit, first, _ = setup(c)
    opening = document("OPEN", **item(product, unit, first, "100"), unit_cost="3.50")
    opened = post(c, "/inventory/openings", opening, key="open")
    assert post(c, "/inventory/openings", opening, key="open") == opened
    assert opened["journal_id"]
    assert Decimal(opened["value"]) == 350

    counted = post(c, "/inventory/counts", document("COUNT", warehouse_id=first, lines=[
        {"product_id": product, "counted": "98"},
    ]))
    assert counted["lines"][0]["expected_at_cutoff"] == "100.000000"
    issue = post(c, "/inventory/adjustments", document("ISSUE", **item(product, unit, first, "10"), kind="stock_out"))
    assert issue["journal_id"]
    assert Decimal(issue["value"]) == -35

    value = get(c, "/inventory/valuation", as_of=DAY, from_date=DAY)
    assert Decimal(value["items"][0]["closing_quantity"]) == 90
    assert Decimal(value["total_value"]) == 315

    finalized = post(c, f"/inventory/counts/{counted['id']}/finalize", {}, expected=200)
    assert finalized["transaction_id"]
    assert Decimal(get(c, "/inventory/balances")["items"][0]["on_hand"]) == 88

    returned = post(c, "/inventory/transactions/" + issue["id"] + "/reverse", document("UNDO"), expected=200)
    assert returned["journal_id"]
    assert Decimal(get(c, "/inventory/valuation")["total_value"]) == 343

    sessions, _, business = seeded
    with sessions() as db:
        assert db.scalar(select(func.count(JournalEntry.id)).where(JournalEntry.business_id == business)) == 4
        assert db.scalar(select(func.count(JournalEntryLine.id)).where(JournalEntryLine.business_id == business)) == 8
        assert db.scalar(select(func.sum(InventoryMovement.quantity)).where(InventoryMovement.business_id == business)) == 98

    reconciliation = get(c, "/inventory/reconciliation")
    assert reconciliation["balance_differences"] == reconciliation["journal_differences"] == 0
    assert Decimal(reconciliation["value_difference"]) == 0

    # Inject historical corruption only in the throwaway test schema.
    with sessions.begin() as db:
        db.execute(text("ALTER TABLE journal_entry_lines DISABLE TRIGGER immutable_record"))
        db.execute(update(JournalEntryLine).where(JournalEntryLine.entry_id.in_([
            opened["journal_id"], issue["journal_id"],
        ]), JournalEntryLine.debit > 0).values(debit=JournalEntryLine.debit + 1))
        db.execute(update(JournalEntryLine).where(JournalEntryLine.entry_id.in_([
            opened["journal_id"], issue["journal_id"],
        ]), JournalEntryLine.credit > 0).values(credit=JournalEntryLine.credit + 1))
        db.execute(text("ALTER TABLE journal_entry_lines ENABLE TRIGGER immutable_record"))
    reconciliation = get(c, "/inventory/reconciliation")
    assert Decimal(reconciliation["value_difference"]) == 0
    assert reconciliation["journal_differences"] == 2


def test_transfer_rollback_and_parallel_issues(logged_in):
    c = logged_in
    product, unit, first, second = setup(c)
    post(c, "/inventory/openings", document("OPEN", **item(product, unit, first, "10"), unit_cost="4"))
    line = {"product_id": product, "unit_id": unit, "quantity": "4"}
    draft = post(c, "/inventory/transfers", document("BAD", source_warehouse_id=first,
                                                     destination_warehouse_id=second, lines=[line, {**line, "quantity": "8"}]))
    post(c, f"/inventory/transfers/{draft['id']}/post", {}, expected=409)
    assert get(c, "/inventory/movements")["total"] == 1
    assert not get(c, "/inventory/balances", warehouse_id=second)["items"]

    draft = post(c, "/inventory/transfers", document("OK", source_warehouse_id=first,
                                                    destination_warehouse_id=second, lines=[line]))
    post(c, f"/inventory/transfers/{draft['id']}/post", {}, expected=200)
    assert Decimal(get(c, "/inventory/valuation")["total_value"]) == 40

    def issue(index):
        return c.post(API + "/inventory/adjustments",
                      json=document(f"ISSUE-{index}", **item(product, unit, first, "4"), kind="stock_out"),
                      headers={"Idempotency-Key": f"issue-{index}"}).status_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        assert sorted(executor.map(issue, [1, 2])) == [201, 409]
    assert Decimal(get(c, "/inventory/balances", warehouse_id=first)["items"][0]["on_hand"]) == 2
    assert Decimal(get(c, "/inventory/balances", warehouse_id=second)["items"][0]["on_hand"]) == 4


def test_fefo_releases_reserved_stock_and_tracks_alerts(logged_in):
    c = logged_in
    product, unit, first, _ = setup(c)
    cases = [
        ("NONE", None, "eligible"),
        ("LATER", "2099-02-01", "eligible"),
        ("EARLY", "2099-01-01", "eligible"),
        ("BLOCKED", "2098-01-01", "quarantined"),
        ("EXPIRED", "2026-01-01", "eligible"),
    ]
    batch_ids = {}
    for code, expiry, status in cases:
        batch = post(c, "/batches", dict(product_id=product, code=code, status=status, received_date=DAY, expiry_date=expiry))
        batch_ids[code] = batch["id"]
        post(c, "/inventory/openings", document("OPEN-" + code,
             **item(product, unit, first, "5", batch_id=batch["id"]), unit_cost="1"))
    reservation = post(c, "/inventory/reservations", dict(reference="HOLD", **item(product, unit, first, "8")))
    for code, held in [("EARLY", 5), ("LATER", 3), ("NONE", 0), ("BLOCKED", 0), ("EXPIRED", 0)]:
        row = get(c, "/inventory/balances", batch_id=batch_ids[code])["items"][0]
        assert Decimal(row["on_hand"]) == 5
        assert Decimal(row["reserved"]) == held
        if code in {"BLOCKED", "EXPIRED"}:
            assert Decimal(row["available"]) == 0
    assert get(c, "/inventory/alerts")["total"] == 1
    post(c, f"/inventory/reservations/{reservation['id']}/release", None, expected=200)
    assert get(c, "/inventory/alerts")["total"] == 0
    assert get(c, "/inventory/alerts", history=True)["total"] == 2


def test_historical_cost_returns_and_permissions(logged_in):
    c = logged_in
    product, unit, first, _ = setup(c)
    payload = document("OPEN", **item(product, unit, first, "100"), unit_cost="2.50")
    post(c, "/inventory/openings", payload)
    saved = get(c, f"/products/{product}")
    response = c.patch(API + f"/products/{product}", json={"version": saved["version"], "purchase_price": "99"})
    assert response.status_code == 200
    issue = {**document("ISSUE", **item(product, unit, first, "10"), kind="stock_out"), "accounting_date": "2026-01-02"}
    post(c, "/inventory/adjustments", issue)
    original = get(c, "/inventory/movements", kind="stock_out")["items"][0]
    assert Decimal(original["value"]) == -25
    post(c, "/inventory/adjustments", {**issue, "reference": "RETURN", "kind": "customer_return",
                                      "quantity": "4", "original_movement_id": original["id"]})
    value = get(c, "/inventory/valuation", as_of="2026-01-02", from_date="2026-01-02")
    assert Decimal(value["items"][0]["opening_quantity"]) == 100
    assert Decimal(value["total_value"]) == 235
    reconciliation = get(c, "/inventory/reconciliation")
    assert reconciliation["balance_differences"] == 0
    assert Decimal(reconciliation["value_difference"]) == 0

    viewer = next(row for row in get(c, "/roles")["items"] if row["name"] == "Viewer")
    response = c.post(API + "/users", json={"email": "viewer@example.com", "name": "Viewer",
                                           "password": "viewer-password-123", "role_ids": [viewer["id"]]})
    assert response.status_code == 201
    token = c.post(API + "/auth/login", json={"business": "demo", "email": "viewer@example.com",
                                             "password": "viewer-password-123"}).json()["access_token"]
    c.headers["Authorization"] = "Bearer " + token
    post(c, "/inventory/adjustments", issue, expected=403)
    assert c.put(API + "/inventory/policy", json={}).status_code == 403
    assert get(c, "/inventory/policy")["negative_stock"] == "reject"


def test_failed_destination_discards_source_deduction(logged_in):
    c = logged_in
    product, unit, source, destination = setup(c)
    post(c, "/inventory/openings", document("SOURCE", **item(product, unit, source, "10"), unit_cost="8"))
    post(c, "/inventory/openings", document("DEST", **item(product, unit, destination, "99999999999998"), unit_cost="0"))
    draft = post(c, "/inventory/transfers", document("OVERFLOW", source_warehouse_id=source,
                 destination_warehouse_id=destination, lines=[{"product_id": product, "unit_id": unit, "quantity": "4"}]))
    post(c, f"/inventory/transfers/{draft['id']}/post", {}, expected=422)
    assert Decimal(get(c, "/inventory/balances", warehouse_id=source)["items"][0]["on_hand"]) == 10
    assert get(c, "/inventory/movements")["total"] == 2
    assert not get(c, f"/inventory/transfers/{draft['id']}")["transaction_id"]
