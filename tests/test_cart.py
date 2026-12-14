API = "/api/v1"


def _create(client, admin_headers, product_payload, **overrides) -> dict:
    payload = {**product_payload, **overrides}
    response = client.post(f"{API}/products", json=payload, headers=admin_headers)
    assert response.status_code == 201, response.text
    return response.json()


def _add(client, headers, product_id: str, quantity: int = 1):
    return client.post(
        f"{API}/cart/items",
        json={"product_id": product_id, "quantity": quantity},
        headers=headers,
    )


def test_cart_requires_login(client):
    assert client.get(f"{API}/cart").status_code == 401
    assert (
        client.post(f"{API}/cart/items", json={"product_id": "x"}).status_code
        == 401
    )


def test_empty_cart(client, user_headers):
    response = client.get(f"{API}/cart", headers=user_headers)
    assert response.status_code == 200
    body = response.json()
    assert body["items"] == []
    assert body["item_count"] == 0
    assert body["total_quantity"] == 0
    assert body["subtotal"] == 0.0
    assert body["id"]


def test_add_item_uses_backend_price(
    client, user_headers, admin_headers, product_payload
):
    product = _create(
        client, admin_headers, product_payload, price=120.5, discount_price=110
    )

    # A price sent by the client is ignored: the schema has no price field.
    response = _add(client, user_headers, product["id"], 2)
    assert response.status_code == 201, response.text
    cart = response.json()

    assert cart["item_count"] == 1
    assert cart["total_quantity"] == 2
    item = cart["items"][0]
    assert item["product_id"] == product["id"]
    assert item["quantity"] == 2
    assert item["unit_price"] == 110.0
    assert item["line_total"] == 220.0
    assert item["is_in_stock"] is True
    assert cart["subtotal"] == 220.0


def test_adding_same_product_merges_quantity(
    client, user_headers, admin_headers, product_payload
):
    product = _create(client, admin_headers, product_payload)
    assert _add(client, user_headers, product["id"], 2).status_code == 201

    cart = _add(client, user_headers, product["id"], 3).json()
    assert cart["item_count"] == 1
    assert cart["items"][0]["quantity"] == 5
    assert cart["subtotal"] == 5 * 110.0


def test_stock_and_availability_checks(
    client, user_headers, admin_headers, product_payload
):
    product = _create(client, admin_headers, product_payload, stock_quantity=3)
    assert _add(client, user_headers, product["id"], 4).status_code == 409

    assert _add(client, user_headers, product["id"], 2).status_code == 201
    too_many = _add(client, user_headers, product["id"], 2)
    assert too_many.status_code == 409
    assert too_many.json()["detail"] == "Only 3 left in stock"

    sold_out = _create(
        client, admin_headers, product_payload, name="Sold Out", stock_quantity=0
    )
    assert _add(client, user_headers, sold_out["id"]).status_code == 409

    hidden = _create(
        client,
        admin_headers,
        product_payload,
        name="Hidden",
        is_available=False,
    )
    assert _add(client, user_headers, hidden["id"]).status_code == 409

    missing = _add(client, user_headers, "no-such-product")
    assert missing.status_code == 404


def test_set_quantity_and_remove(
    client, user_headers, admin_headers, product_payload
):
    product = _create(client, admin_headers, product_payload, stock_quantity=10)
    _add(client, user_headers, product["id"], 2)

    updated = client.put(
        f"{API}/cart/items/{product['id']}",
        json={"quantity": 4},
        headers=user_headers,
    )
    assert updated.status_code == 200
    assert updated.json()["items"][0]["quantity"] == 4
    assert updated.json()["items"][0]["line_total"] == 440.0

    over_stock = client.put(
        f"{API}/cart/items/{product['id']}",
        json={"quantity": 11},
        headers=user_headers,
    )
    assert over_stock.status_code == 409

    removed = client.delete(
        f"{API}/cart/items/{product['id']}", headers=user_headers
    )
    assert removed.status_code == 204
    assert client.get(f"{API}/cart", headers=user_headers).json()["items"] == []

    again = client.delete(
        f"{API}/cart/items/{product['id']}", headers=user_headers
    )
    assert again.status_code == 404


def test_clear_cart(client, user_headers, admin_headers, product_payload):
    first = _create(client, admin_headers, product_payload)
    second = _create(client, admin_headers, product_payload, name="Bananas")
    _add(client, user_headers, first["id"])
    _add(client, user_headers, second["id"], 2)

    cart = client.get(f"{API}/cart", headers=user_headers).json()
    assert cart["item_count"] == 2
    assert cart["total_quantity"] == 3

    cleared = client.delete(f"{API}/cart", headers=user_headers)
    assert cleared.status_code == 204
    assert client.get(f"{API}/cart", headers=user_headers).json()["items"] == []


def test_quantity_validation(
    client, user_headers, admin_headers, product_payload
):
    product = _create(client, admin_headers, product_payload, stock_quantity=200)

    assert _add(client, user_headers, product["id"], 0).status_code == 422
    assert _add(client, user_headers, product["id"], 100).status_code == 422

    _add(client, user_headers, product["id"], 1)
    bad_update = client.put(
        f"{API}/cart/items/{product['id']}",
        json={"quantity": 0},
        headers=user_headers,
    )
    assert bad_update.status_code == 422


def test_carts_are_separate_per_user(
    client, user_headers, admin_headers, product_payload
):
    product = _create(client, admin_headers, product_payload)
    _add(client, user_headers, product["id"], 2)

    response = client.post(
        f"{API}/auth/signup",
        json={
            "email": "second@example.com",
            "password": "secret123",
            "full_name": "Second User",
        },
    )
    assert response.status_code == 201, response.text
    other_headers = {
        "Authorization": f"Bearer {response.json()['access_token']}"
    }

    assert client.get(f"{API}/cart", headers=other_headers).json()["items"] == []
    assert (
        client.get(f"{API}/cart", headers=user_headers).json()["total_quantity"]
        == 2
    )
