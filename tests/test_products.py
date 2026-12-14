from app.db.sqlite_client import get_sqlite_connection
from scripts.seed_products import PRODUCTS, seed

API = "/api/v1"


def _create(client, headers, product_payload, **overrides):
    payload = {**product_payload, **overrides}
    return client.post(f"{API}/products", json=payload, headers=headers)


def test_list_products_is_public_and_paginated(client, admin_headers, product_payload):
    for index in range(3):
        response = _create(
            client, admin_headers, product_payload, name=f"Item {index}"
        )
        assert response.status_code == 201, response.text

    page = client.get(f"{API}/products", params={"page_size": 2}).json()
    assert page["total"] == 3
    assert page["pages"] == 2
    assert len(page["items"]) == 2
    assert page["page"] == 1

    second = client.get(f"{API}/products", params={"page_size": 2, "page": 2}).json()
    assert len(second["items"]) == 1


def test_get_product_detail_and_unknown_id(client, admin_headers, product_payload):
    created = _create(client, admin_headers, product_payload).json()

    response = client.get(f"{API}/products/{created['id']}")
    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "Test Apples"
    assert body["price"] == 120.5
    assert body["discount_price"] == 110.0
    assert body["effective_price"] == 110.0
    assert body["is_in_stock"] is True
    assert body["unit"] == "kg"

    missing = client.get(f"{API}/products/does-not-exist")
    assert missing.status_code == 404


def test_filter_by_category(client, admin_headers, product_payload):
    _create(client, admin_headers, product_payload, name="Apple")
    _create(
        client, admin_headers, product_payload, name="Carrot", category="Vegetables"
    )

    fruits = client.get(f"{API}/products/category/Fruits").json()
    assert fruits["total"] == 1
    assert fruits["items"][0]["name"] == "Apple"

    # Category match is case-insensitive.
    vegetables = client.get(f"{API}/products/category/vegetables").json()
    assert vegetables["total"] == 1
    assert vegetables["items"][0]["category"] == "Vegetables"


def test_search_products(client, admin_headers, product_payload):
    _create(client, admin_headers, product_payload, name="Amul Gold Milk")
    _create(client, admin_headers, product_payload, name="Fresh Paneer")

    result = client.get(f"{API}/products/search", params={"q": "milk"}).json()
    assert result["total"] == 1
    assert result["items"][0]["name"] == "Amul Gold Milk"

    # A LIKE wildcard in the query is treated as a literal character.
    wildcard = client.get(f"{API}/products/search", params={"q": "%"}).json()
    assert wildcard["total"] == 0

    # Empty query is rejected by validation.
    assert client.get(f"{API}/products/search", params={"q": ""}).status_code == 422


def test_create_product_requires_authentication(client, product_payload):
    assert client.post(f"{API}/products", json=product_payload).status_code == 401


def test_create_product_requires_admin(client, user_headers, product_payload):
    response = _create(client, user_headers, product_payload)
    assert response.status_code == 403
    assert response.json()["detail"] == "Admin access required"


def test_admin_product_crud(client, admin_headers, product_payload):
    created_response = _create(client, admin_headers, product_payload)
    assert created_response.status_code == 201
    created = created_response.json()

    updated = client.put(
        f"{API}/products/{created['id']}",
        json={"price": 99.99, "discount_price": None, "stock_quantity": 0},
        headers=admin_headers,
    )
    assert updated.status_code == 200
    body = updated.json()
    assert body["price"] == 99.99
    assert body["discount_price"] is None
    assert body["effective_price"] == 99.99
    assert body["stock_quantity"] == 0
    assert body["is_in_stock"] is False

    deleted = client.delete(f"{API}/products/{created['id']}", headers=admin_headers)
    assert deleted.status_code == 204
    assert client.get(f"{API}/products/{created['id']}").status_code == 404


def test_product_validation_errors(client, admin_headers, product_payload):
    too_cheap = _create(
        client, admin_headers, product_payload, price=100, discount_price=100
    )
    assert too_cheap.status_code == 422

    negative_stock = _create(client, admin_headers, product_payload, stock_quantity=-1)
    assert negative_stock.status_code == 422

    bad_unit = _create(client, admin_headers, product_payload, unit="litres")
    assert bad_unit.status_code == 422

    zero_price = _create(client, admin_headers, product_payload, price=0)
    assert zero_price.status_code == 422


def test_duplicate_product_name_returns_conflict(
    client, admin_headers, product_payload
):
    assert _create(client, admin_headers, product_payload).status_code == 201
    duplicate = _create(
        client, admin_headers, product_payload, name="test apples"
    )
    assert duplicate.status_code == 409


def test_in_stock_filter(client, admin_headers, product_payload):
    _create(client, admin_headers, product_payload, name="In Stock", stock_quantity=5)
    _create(client, admin_headers, product_payload, name="Sold Out", stock_quantity=0)
    _create(
        client,
        admin_headers,
        product_payload,
        name="Hidden",
        stock_quantity=5,
        is_available=False,
    )

    listed = client.get(f"{API}/products", params={"in_stock": True}).json()
    assert listed["total"] == 1
    assert listed["items"][0]["name"] == "In Stock"


def test_seed_script_is_idempotent(client):
    # get_sqlite_connection applies the migrations first, as the CLI does.
    conn = get_sqlite_connection()
    try:
        inserted, skipped = seed(conn)
        assert inserted == len(PRODUCTS)
        assert skipped == 0

        inserted_again, skipped_again = seed(conn)
        assert inserted_again == 0
        assert skipped_again == len(PRODUCTS)

        total = conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]
        assert total == len(PRODUCTS)
    finally:
        conn.close()

    listing = client.get(f"{API}/products", params={"page_size": 100}).json()
    assert listing["total"] == len(PRODUCTS)
    categories = {item["category"] for item in listing["items"]}
    assert {"Fruits", "Vegetables", "Dairy", "Snacks", "Beverages"}.issubset(
        categories
    )
