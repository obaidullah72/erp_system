from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

from tests.integration.test_accounting import account
from tests.integration.test_inventory import API, DAY, get, post, setup


def configure(client):
    _, unit, warehouse, _ = setup(client)
    raw = post(client, "/products", {"sku": "RAW-MFG", "name": "Raw material", "base_unit_id": unit, "kind": "raw_material"})["id"]
    product = post(client, "/products", {"sku": "FG-MFG", "name": "Finished goods", "base_unit_id": unit,
                                         "kind": "finished_good", "retail_price": "20"})["id"]
    wip = account(client, "MFG-WIP", "asset")
    loss = account(client, "MFG-LOSS", "expense")
    result = client.put(API + "/manufacturing/policy", json={"wip_account_id": wip, "loss_account_id": loss})
    assert result.status_code == 200, result.text
    bom = post(client, "/manufacturing/boms", {"code": "RECIPE", "name": "Recipe", "product_id": product})
    version = post(client, f"/manufacturing/boms/{bom['id']}/versions", {
        "yield_quantity": "1", "lines": [{"product_id": raw, "unit_id": unit, "quantity": "1"}],
    })
    post(client, f"/manufacturing/bom-versions/{version['id']}/approve", None, expected=200)
    return raw, product, unit, warehouse, bom, version


def receive_raw(c, raw, unit, warehouse, quantity="20"):
    supplier = post(c, "/suppliers", {"code": "MFG-SUP", "name": "Raw supplier"})["id"]
    clearing = account(c, "MFG-GRNI", "liability")
    payable = account(c, "MFG-AP", "liability")
    config = c.put(API + "/purchases/policy", json={"clearing_account_id": clearing, "payable_account_id": payable})
    assert config.status_code == 200, config.text
    order = post(c, "/purchases/orders", {
        "reference": "RAW-PO", "supplier_id": supplier, "warehouse_id": warehouse,
        "lines": [{"product_id": raw, "unit_id": unit, "quantity": quantity, "unit_cost": "3"}],
    })
    post(c, f"/purchases/orders/{order['id']}/approve", None, expected=200)
    batch = post(c, "/batches", {"product_id": raw, "code": "RAW-LOT", "received_date": DAY})
    receipt = post(c, "/purchases/receipts", {
        "order_id": order["id"], "reference": "RAW-RECEIPT", "accounting_date": DAY,
        "lines": [{"order_line_id": order["lines"][0]["id"], "quantity": quantity, "batch_id": batch["id"]}],
    })
    return batch, receipt


def create_order(c, version, warehouse, reference="MFG-ORDER", quantity="10"):
    row = post(c, "/manufacturing/orders", {
        "reference": reference, "bom_version_id": version["id"], "warehouse_id": warehouse,
        "planned_date": DAY, "quantity": quantity,
    })
    return f"/manufacturing/orders/{row['id']}"


def inspect(c, path, output, disposition):
    return post(c, path + "/quality-checks", {
        "output_id": output["id"], "accounting_date": DAY, "disposition": disposition,
        "checks": [{"name": "Visual inspection", "passed": disposition == "pass"}], "notes": "Inspection results",
    })


def test_production_reserves_snapshots_consumes_costs_and_traces_sales(logged_in):
    c = logged_in
    raw, product, unit, warehouse, bom, version = configure(c)
    path = create_order(c, version, warehouse)
    post(c, path + "/release", None, expected=409)
    assert get(c, path)["status"] == "draft"

    batch, receipt = receive_raw(c, raw, unit, warehouse)
    released = post(c, path + "/release", None, key="production-release", expected=200)
    assert Decimal(released["lines"][0]["reserved_quantity"]) == 10
    assert Decimal(released["costs"]["estimated_material_cost"]) == 30
    updated = post(c, f"/manufacturing/boms/{bom['id']}/versions", {
        "yield_quantity": "1", "lines": [{"product_id": raw, "unit_id": unit, "quantity": "2"}],
    })
    post(c, f"/manufacturing/bom-versions/{updated['id']}/approve", None, expected=200)
    assert Decimal(get(c, path)["lines"][0]["planned_quantity"]) == 10

    material = post(c, path + "/consume", {"reference": "RAW-USED", "reason": "Production", "accounting_date": DAY,
                                         "product_id": raw, "unit_id": unit, "quantity": "10", "batch_id": batch["id"]})
    assert Decimal(material["cost"]) == 30
    assert Decimal(get(c, "/inventory/balances", product_id=raw)["items"][0]["on_hand"]) == 10
    assert Decimal(get(c, path)["lines"][0]["remaining_planned_quantity"]) == 0
    issue = next(item for item in get(c, "/manufacturing/daily-summary", day=DAY)["consumption"] if item["id"] == material["id"])
    assert issue["product_id"] == raw
    assert issue["order_reference"] == "MFG-ORDER"
    cash = account(c, "MFG-CASH", "asset", liquid_kind="cash")
    expense_account = account(c, "MFG-WAGES", "expense")
    expense = post(c, "/expenses", {"reference": "MFG-WAGES", "memo": "Source cost", "accounting_date": DAY,
                                   "expense_account_id": expense_account, "payment_account_id": cash, "amount": "15"})
    posted = post(c, f"/expenses/{expense['id']}/post", None, expected=200)
    lines = get(c, f"/accounting/posted-journals/{posted['journal_id']}")["lines"]
    source = next(row["id"] for row in lines if Decimal(row["debit"]) > 0)
    for kind, amount in [("labor", "10"), ("overhead", "5")]:
        post(c, path + "/costs", {"reference": kind, "reason": "Source expense", "accounting_date": DAY,
                                 "source_line_id": source, "amount": amount, "kind": kind})
    post(c, path + "/costs", {"reference": "DUP", "reason": "Exceeds source", "accounting_date": DAY,
                             "source_line_id": source, "amount": "1", "kind": "overhead"}, expected=422)

    first = post(c, path + "/record-output", {"reference": "FIRST", "code": "FG-FIRST", "produced_on": DAY, "quantity": "4"})
    post(c, path + "/complete", {"output_id": first["id"], "accounting_date": DAY}, expected=422)
    assert get(c, "/inventory/balances", product_id=product)["total"] == 0
    rejected = post(c, path + "/record-output", {
        "reference": "REJECT", "code": "FG-REJECTED", "produced_on": DAY, "quantity": "6", "kind": "rejected",
    })
    inspect(c, path, first, "pass")
    post(c, path + "/complete", {"output_id": first["id"], "accounting_date": DAY, "close_order": True,
                                 "reason": "Force a rollback after the tentative posting"}, expected=422)
    assert get(c, f"/batches/{first['batch_id']}")["status"] == "quarantined"
    assert get(c, "/inventory/balances", product_id=product)["total"] == 0
    assert Decimal(get(c, path + "/costs")["remaining_wip"]) == 45
    first_payload = {"output_id": first["id"], "accounting_date": DAY}
    with ThreadPoolExecutor(max_workers=2) as pool:
        first_results = list(pool.map(lambda key: post(c, path + "/complete", first_payload, key=key, expected=200),
                                      ["first", "first-retry"]))
    first_completion = first_results[0]
    assert Decimal(first_completion["costs"]["finished_cost"]) == 18
    assert Decimal(first_completion["costs"]["remaining_wip"]) == 27
    assert first_completion["status"] == "released"
    assert all(Decimal(result["output_quantities"]["accepted_quantity"]) == 4 for result in first_results)
    assert Decimal(first_completion["output_quantities"]["pending_quantity"]) == 6
    assert Decimal(get(c, "/inventory/balances", product_id=product)["items"][0]["on_hand"]) == 4

    inspect(c, path, rejected, "reject")
    payload = {"output_id": rejected["id"], "accounting_date": DAY}
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda key: post(c, path + "/complete", payload, key=key, expected=200), ["reject", "reject-retry"]))
    assert all(result["status"] == "completed" for result in results)
    assert Decimal(results[0]["costs"]["remaining_wip"]) == 0
    assert Decimal(results[0]["costs"]["rejected_output_cost"]) == 27
    assert Decimal(results[0]["output_quantities"]["rejected_quantity"]) == 6
    assert get(c, f"/batches/{rejected['batch_id']}")["status"] == "rejected"
    assert get(c, "/inventory/balances", product_id=product)["total"] == 1

    ar = account(c, "MFG-AR", "asset")
    revenue = account(c, "MFG-REV", "income")
    cogs = account(c, "MFG-COGS", "expense")
    assert c.put(API + "/sales/policy", json={"receivable_account_id": ar, "revenue_account_id": revenue,
                                              "cost_account_id": cogs}).status_code == 200
    method = c.put(API + "/payments/methods", json={"name": "Production cash", "account_id": cash}).json()
    sale = post(c, "/sales/checkout", {
        "reference": "FG-SALE", "warehouse_id": warehouse, "accounting_date": DAY,
        "lines": [{"product_id": product, "unit_id": unit, "quantity": "1", "batch_id": first["batch_id"]}],
        "payment": {"method_id": method["id"], "reference": "FG-PAY", "amount": "20"},
    })
    finished = get(c, f"/batches/{first['batch_id']}/traceability")
    assert finished["upstream"][0]["supplier_receipts"][0]["receipt_id"] == receipt["id"]
    assert finished["sales"][0]["invoice_id"] == sale["id"]
    assert Decimal(finished["remaining_quantity"]) == 3
    assert Decimal(finished["profit"]) == Decimal("15.50")
    assert any(row["output"]["batch_id"] == first["batch_id"] for row in get(c, f"/batches/{batch['id']}/traceability")["downstream"])
    assert all(Decimal(row["difference"]) == 0 for row in get(c, "/accounting/statements/balance-sheet")["control_reconciliation"])


def test_weekday_and_exception_generation_is_idempotent(logged_in):
    c = logged_in
    _, _, _, warehouse, _, version = configure(c)
    schedule = {
        "code": "FRIDAY", "name": "Friday runs", "bom_version_id": version["id"], "warehouse_id": warehouse,
        "quantity": "10", "timezone": "Asia/Karachi", "starts_on": "2026-01-01", "ends_on": "2026-01-16",
        "weekdays": [4], "exceptions": [{"day": "2026-01-09", "action": "skip"}, {"day": "2026-01-10", "action": "run"}],
    }
    row = post(c, "/manufacturing/schedules", schedule)
    payload = {"through": "2026-01-16"}
    path = f"/manufacturing/schedules/{row['id']}/generate"
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda key: post(c, path, payload, key=key, expected=200), ["schedule-1", "schedule-2"]))
    assert [item["planned_date"] for item in get(c, "/manufacturing/orders")["items"]] == [
        "2026-01-16", "2026-01-10", "2026-01-02",
    ]
    schedule["exceptions"].append({"day": "2026-01-03", "action": "run"})
    response = c.patch(f"{API}/manufacturing/schedules/{row['id']}", json=schedule, headers={"Idempotency-Key": "edit-schedule"})
    assert response.status_code == 200, response.text
    assert not get(c, "/manufacturing/calendar", starts_on="2026-01-01", ends_on="2026-01-16")["pending"]


def test_normal_waste_is_absorbed_and_abnormal_loss_is_expensed(logged_in):
    c = logged_in
    raw, product, unit, warehouse, _, version = configure(c)
    batch, _ = receive_raw(c, raw, unit, warehouse)
    path = create_order(c, version, warehouse, quantity="2")
    post(c, path + "/release", None, expected=200)
    post(c, path + "/reserve-material", {
        "product_id": raw, "batch_id": batch["id"], "quantity": "4", "reason": "Approve additional material for waste",
    }, expected=200)
    for use, quantity in [("production", "2"), ("normal_waste", "1"), ("abnormal_loss", "1")]:
        post(c, path + "/consume", {
            "reference": use, "reason": "Record actual material usage", "accounting_date": DAY, "product_id": raw,
            "unit_id": unit, "quantity": quantity, "batch_id": batch["id"], "use": use,
        })
    output = post(c, path + "/record-output", {"reference": "OUT", "code": "FINISHED", "produced_on": DAY, "quantity": "2"})
    inspect(c, path, output, "pass")
    result = post(c, path + "/complete", {"output_id": output["id"], "accounting_date": DAY}, expected=200)
    assert result["status"] == "completed"
    assert Decimal(result["costs"]["finished_cost"]) == 9
    assert Decimal(result["costs"]["abnormal_material_cost"]) == 3
    assert Decimal(result["costs"]["remaining_wip"]) == 0
    assert Decimal(get(c, "/inventory/balances", product_id=product)["items"][0]["value"]) == 9
    assert Decimal(get(c, "/inventory/balances", product_id=raw)["items"][0]["value"]) == 48
