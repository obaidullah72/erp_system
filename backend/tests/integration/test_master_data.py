from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from uuid import uuid4
from PIL import Image
import pytest
from sqlalchemy import select, func, text
from sqlalchemy.exc import IntegrityError
from app.db.model_registry import JournalEntry
from app.modules.master_data.models import Product


def create(client, path, **data):
    response = client.post("/api/v1/" + path, json=data)
    assert response.status_code == 201, response.text
    return response.json()


def unit(client, code="EA", **data):
    return create(client, "units", code=code, name=code, **data)


def product(client, **data):
    values = dict(
        sku="SKU1",
        name="Test product",
        base_unit_id=unit(client)["id"],
        retail_price="12.50",
    )
    values.update(data)
    return create(client, "products", **values)


def test_catalog_crud_filter_history_archive(logged_in):
    c = logged_in
    category = create(c, "categories", code="parts", name="Parts")
    brand = create(c, "brands", code="brand", name="Brand")
    manufacturer = create(c, "manufacturers", code="maker", name="Maker")
    p = product(
        c,
        category_id=category["id"],
        brand_id=brand["id"],
        manufacturer_id=manufacturer["id"],
        barcode="123456",
        qr_code="QR-1",
        attributes={"colour": "red"},
    )
    assert p["sku"] == "SKU1" and p["retail_price"] == "12.50"
    assert c.get("/api/v1/products/" + p["id"]).json()["name"] == "Test product"
    assert (
        c.get(
            "/api/v1/products",
            params={
                "q": "Test",
                "category_id": category["id"],
                "sort": "-name",
                "page_size": 1,
            },
        ).json()["total"]
        == 1
    )
    assert (
        c.get("/api/v1/products", params={"sort": "sql injection"}).status_code == 422
    )
    assert (
        c.patch(
            "/api/v1/products/" + p["id"], json={"version": 1, "current_stock": "123"}
        ).status_code
        == 422
    )
    assert (
        c.patch(
            "/api/v1/products/" + p["id"], json={"version": 1, "retail_price": "-1"}
        ).status_code
        == 422
    )
    updated = c.patch(
        "/api/v1/products/" + p["id"],
        json={"version": 1, "name": "Updated", "retail_price": "14.25"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["version"] == 2
    assert (
        c.patch(
            "/api/v1/products/" + p["id"], json={"version": 1, "name": "Stale"}
        ).status_code
        == 409
    )
    history = c.get("/api/v1/products/" + p["id"] + "/history").json()
    assert history["total"] == 2 and any(
        "retail_price" in h["changes"] for h in history["items"]
    )
    assert (
        c.post(
            "/api/v1/categories/" + category["id"] + "/archive", json={"version": 1}
        ).status_code
        == 409
    )
    assert (
        c.post(
            "/api/v1/products/" + p["id"] + "/archive", json={"version": 2}
        ).status_code
        == 200
    )
    assert c.get("/api/v1/products").json()["total"] == 0
    assert c.get("/api/v1/products", params={"archived": True}).json()["total"] == 1
    assert (
        c.patch(
            "/api/v1/products/" + p["id"], json={"version": 3, "active": True}
        ).status_code
        == 409
    )
    assert (
        c.post(
            "/api/v1/categories/" + category["id"] + "/archive", json={"version": 1}
        ).status_code
        == 200
    )


@pytest.mark.parametrize("field", ["sku", "barcode", "qr_code"])
def test_identifier_uniqueness(logged_in, field):
    p = product(logged_in, barcode="123", qr_code="QR")
    payload = {
        "sku": "SKU2",
        "name": "Second",
        "base_unit_id": p["base_unit_id"],
        "barcode": "456",
        "qr_code": "QR2",
    }
    payload[field] = p[field]
    assert logged_in.post("/api/v1/products", json=payload).status_code == 409
    assert logged_in.get("/api/v1/products").json()["total"] == 1


def test_hierarchy_and_units(logged_in):
    c = logged_in
    a = create(c, "categories", code="a", name="A")
    b = create(c, "categories", code="b", name="B", parent_id=a["id"])
    assert (
        c.patch(
            "/api/v1/categories/" + a["id"], json={"version": 1, "parent_id": b["id"]}
        ).status_code
        == 422
    )
    assert (
        c.patch(
            "/api/v1/categories/" + a["id"], json={"version": 1, "parent_id": a["id"]}
        ).status_code
        == 422
    )
    p = product(c)
    box = unit(c, "BOX")
    conversion = create(
        c,
        "product-unit-conversions",
        product_id=p["id"],
        unit_id=box["id"],
        factor="12",
    )
    assert (
        c.patch(
            "/api/v1/product-unit-conversions/" + conversion["id"],
            json={"version": 1, "factor": "24"},
        ).status_code
        == 409
    )
    assert (
        c.post(
            "/api/v1/product-unit-conversions",
            json={"product_id": p["id"], "unit_id": box["id"], "factor": "0"},
        ).status_code
        == 422
    )
    assert (
        c.patch(
            "/api/v1/products/" + p["id"],
            json={"version": 1, "base_unit_id": box["id"]},
        ).status_code
        == 409
    )
    assert (
        c.patch(
            "/api/v1/products/" + p["id"], json={"version": 1, "minimum_stock": "0.1"}
        ).status_code
        == 422
    )
    assert (
        c.post(
            "/api/v1/units/" + p["base_unit_id"] + "/archive", json={"version": 1}
        ).status_code
        == 409
    )
    assert (
        c.patch(
            "/api/v1/units/" + p["base_unit_id"],
            json={"version": 1, "fractional": True, "precision": 2},
        ).status_code
        == 409
    )


def test_shared_party_and_opening_drafts(logged_in, seeded):
    c = logged_in
    customer = create(
        c,
        "customers",
        code="shared",
        name="Shared identity",
        credit_limit="1000",
        payment_terms_days=30,
        contacts=[
            {"name": "Accounts", "email": "accounts@example.com", "phone": "123"}
        ],
        addresses=[{"kind": "billing", "address": "Main street"}],
    )
    supplier = create(c, "suppliers", party_id=customer["id"], payment_terms_days=15)
    assert supplier["id"] == customer["id"] and set(supplier["roles"]) == {
        "customer",
        "supplier",
    }
    vendor = create(c, "vendors", party_id=customer["id"])
    assert vendor["id"] == customer["id"]
    draft = create(
        c,
        "opening-balance-drafts",
        party_id=customer["id"],
        role="customer",
        reference="OPEN1",
        accounting_date="2026-01-01",
        amount="125.50",
        currency="PKR",
    )
    assert draft["status"] == "draft"
    assert (
        c.post(
            "/api/v1/opening-balance-drafts",
            json={
                k: draft[k]
                for k in (
                    "party_id",
                    "role",
                    "reference",
                    "accounting_date",
                    "amount",
                    "currency",
                )
            },
        ).status_code
        == 409
    )
    summary = c.get("/api/v1/parties/" + customer["id"] + "/summary").json()
    assert summary["roles"]["customer"]["opening_drafts"] == "125.500000"
    assert summary["roles"]["supplier"]["posted_balance"] is None
    assert (
        c.patch(
            "/api/v1/opening-balance-drafts/" + draft["id"],
            json={"version": 1, "status": "posted"},
        ).status_code
        == 422
    )
    assert (
        c.post(
            "/api/v1/customers/" + customer["id"] + "/archive", json={"version": 3}
        ).status_code
        == 409
    )
    sessions, _, _ = seeded
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(JournalEntry)) == 0
    p = product(c, supplier_ids=[customer["id"]])
    assert p["supplier_ids"] == [customer["id"]]
    assert (
        c.post(
            "/api/v1/suppliers/" + customer["id"] + "/archive", json={"version": 3}
        ).status_code
        == 409
    )


def test_images_and_printing(logged_in):
    c = logged_in
    p = product(c)
    base = "/api/v1/products/" + p["id"]
    assert (
        c.post(
            base + "/images",
            content=b"<svg>script</svg>",
            headers={"Content-Type": "image/png"},
        ).status_code
        == 422
    )
    data = BytesIO()
    Image.new("RGB", (10, 10), "red").save(data, format="PNG")
    result = c.post(
        base + "/images", content=data.getvalue(), headers={"Content-Type": "image/png"}
    )
    assert result.status_code == 201, result.text
    iid = result.json()["id"]
    assert c.get(base + "/images/" + iid).headers["content-type"] == "image/png"
    assert c.get(base + "/barcode").status_code == 200
    assert "<svg" in c.get(base + "/barcode", params={"format": "qr"}).text
    assert c.delete(base + "/images/" + iid).status_code == 204
    assert c.get(base + "/images/" + iid).status_code == 404
    assert c.get(base + "/images").json() == []


def test_permission_tenant_and_references(logged_in, seeded):
    c = logged_in
    assert (
        c.post(
            "/api/v1/products",
            json={"sku": "X", "name": "X", "base_unit_id": str(uuid4())},
        ).status_code
        == 404
    )
    viewer = next(
        r for r in c.get("/api/v1/roles").json()["items"] if r["name"] == "Viewer"
    )
    create(
        c,
        "users",
        email="v@example.com",
        name="Viewer",
        password="viewer-password-123",
        role_ids=[viewer["id"]],
    )
    token = c.post(
        "/api/v1/auth/login",
        json={
            "business": "demo",
            "email": "v@example.com",
            "password": "viewer-password-123",
        },
    ).json()["access_token"]
    c.headers["Authorization"] = "Bearer " + token
    assert (
        c.post("/api/v1/units", json={"code": "EA", "name": "Each"}).status_code == 403
    )
    assert (
        c.post("/api/v1/products/" + str(uuid4()) + "/images", content=b"x").status_code
        == 403
    )
    assert (
        c.post(
            "/api/v1/products/" + str(uuid4()) + "/archive", json={"version": 1}
        ).status_code
        == 403
    )
    assert c.get("/api/v1/customers").status_code == 403


def test_direct_constraints_and_concurrent_sku(logged_in, seeded):
    p = product(logged_in)
    sessions, uid, bid = seeded

    def insert(_):
        try:
            with sessions.begin() as db:
                db.add(
                    Product(
                        business_id=bid,
                        created_by=uid,
                        updated_by=uid,
                        sku="RACE",
                        name="Concurrent",
                        base_unit_id=p["base_unit_id"],
                    )
                )
            return "created"
        except IntegrityError:
            return "conflict"

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(insert, range(2))) == ["conflict", "created"]
    a = create(logged_in, "categories", code="a", name="A")
    b = create(logged_in, "categories", code="b", name="B", parent_id=a["id"])
    with pytest.raises(IntegrityError):
        with sessions.begin() as db:
            db.execute(
                text("UPDATE categories SET parent_id=:parent WHERE id=:id"),
                {"parent": b["id"], "id": a["id"]},
            )
    with pytest.raises(IntegrityError):
        with sessions.begin() as db:
            db.execute(text("DELETE FROM products WHERE id=:id"), {"id": p["id"]})


def test_warehouses_status_and_version(logged_in):
    c = logged_in
    w = create(c, "warehouses", code="W1", name="Main warehouse", address="Street 1")
    response = c.patch(
        "/api/v1/warehouses/" + w["id"],
        json={"version": 1, "active": False, "address": "Street 2"},
    )
    assert response.status_code == 200 and response.json()["address"] == "Street 2"
    assert c.get("/api/v1/warehouses", params={"active": False}).json()["total"] == 1
    assert (
        c.post(
            "/api/v1/warehouses/" + w["id"] + "/archive", json={"version": 2}
        ).status_code
        == 200
    )
