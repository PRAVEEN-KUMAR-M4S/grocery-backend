API = "/api/v1"
DELIVERY = {
    "name": "Test User",
    "phone": "9876543210",
    "address": "12 MG Road, Bengaluru",
    "pincode": "560001",
}


def _create_product(client, admin_headers, product_payload, **overrides) -> dict:
    payload = {**product_payload, **overrides}
    response = client.post(f"{API}/products", json=payload, headers=admin_headers)
    assert response.status_code == 201, response.text
    return response.json()


def _add_to_cart(client, headers, product_id: str, quantity: int = 1) -> None:
    response = client.post(
        f"{API}/cart/items",
        json={"product_id": product_id, "quantity": quantity},
        headers=headers,
    )
    assert response.status_code == 201, response.text


def _place_order(client, headers, **overrides):
    return client.post(
        f"{API}/orders", json={"delivery": {**DELIVERY, **overrides}}, headers=headers
    )


def test_orders_require_login(client):
    assert client.get(f"{API}/orders").status_code == 401
    assert client.post(f"{API}/orders", json={"delivery": DELIVERY}).status_code == 401


def test_place_order_from_cart(client, user_headers, admin_headers, product_payload):
    product = _create_product(client, admin_headers, product_payload)
    _add_to_cart(client, user_headers, product["id"], 2)

    response = _place_order(client, user_headers)
    assert response.status_code == 201, response.text
    order = response.json()

    assert order["status"] == "pending"
    assert order["item_count"] == 1
    assert order["total_quantity"] == 2
    assert order["total"] == 220.0
    assert order["delivery"] == DELIVERY
    line = order["items"][0]
    assert line["product_id"] == product["id"]
    assert line["name"] == "Test Apples"
    assert line["unit"] == "kg"
    assert line["quantity"] == 2
    assert line["unit_price"] == 110.0
    assert line["line_total"] == 220.0

    # The cart is empty after checkout and the stock went down.
    assert client.get(f"{API}/cart", headers=user_headers).json()["items"] == []
    stock = client.get(f"{API}/products/{product['id']}").json()["stock_quantity"]
    assert stock == 23


def test_order_keeps_price_snapshot(
    client, user_headers, admin_headers, product_payload
):
    product = _create_product(client, admin_headers, product_payload)
    _add_to_cart(client, user_headers, product["id"])
    order = _place_order(client, user_headers).json()

    # Admin changes the price after the sale.
    updated = client.put(
        f"{API}/products/{product['id']}",
        json={"price": 500, "discount_price": None},
        headers=admin_headers,
    )
    assert updated.status_code == 200

    again = client.get(f"{API}/orders/{order['id']}", headers=user_headers).json()
    assert again["items"][0]["unit_price"] == 110.0
    assert again["total"] == 110.0


def test_checkout_blocks_bad_stock(
    client, user_headers, admin_headers, product_payload
):
    product = _create_product(client, admin_headers, product_payload, stock_quantity=5)
    _add_to_cart(client, user_headers, product["id"], 2)

    # Stock drops before checkout.
    client.put(
        f"{API}/products/{product['id']}",
        json={"stock_quantity": 2},
        headers=admin_headers,
    )
    ok = _place_order(client, user_headers)
    assert ok.status_code == 201

    # Now the item is gone from the cart; add more than the stock.
    over = client.post(
        f"{API}/cart/items",
        json={"product_id": product["id"], "quantity": 2},
        headers=user_headers,
    )
    assert over.status_code == 409
    assert client.get(f"{API}/orders", headers=user_headers).json()["total"] == 1


def test_checkout_blocks_when_stock_drops_below_cart_quantity(
    client, user_headers, admin_headers, product_payload
):
    product = _create_product(client, admin_headers, product_payload, stock_quantity=5)
    _add_to_cart(client, user_headers, product["id"], 3)

    # Stock falls from 5 to 2, below the 3 in the cart.
    client.put(
        f"{API}/products/{product['id']}",
        json={"stock_quantity": 2},
        headers=admin_headers,
    )

    blocked = _place_order(client, user_headers)
    assert blocked.status_code == 409
    assert blocked.json()["detail"] == "Only 2 of 'Test Apples' left in stock"

    # No order was written, the cart is unchanged, and the stock is untouched.
    assert client.get(f"{API}/orders", headers=user_headers).json()["total"] == 0
    cart = client.get(f"{API}/cart", headers=user_headers).json()
    assert cart["total_quantity"] == 3
    stock = client.get(f"{API}/products/{product['id']}").json()["stock_quantity"]
    assert stock == 2


def test_checkout_rejects_unavailable_product(
    client, user_headers, admin_headers, product_payload
):
    product = _create_product(client, admin_headers, product_payload)
    _add_to_cart(client, user_headers, product["id"])

    client.put(
        f"{API}/products/{product['id']}",
        json={"is_available": False},
        headers=admin_headers,
    )
    blocked = _place_order(client, user_headers)
    assert blocked.status_code == 409
    assert blocked.json()["detail"] == "'Test Apples' is not available"

    # Nothing was written and the cart still holds the item.
    assert client.get(f"{API}/orders", headers=user_headers).json()["total"] == 0
    cart = client.get(f"{API}/cart", headers=user_headers).json()
    assert cart["item_count"] == 1
    stock = client.get(f"{API}/products/{product['id']}").json()["stock_quantity"]
    assert stock == 25


def test_empty_cart_cannot_be_ordered(client, user_headers):
    response = _place_order(client, user_headers)
    assert response.status_code == 409
    assert response.json()["detail"] == "Cart is empty"


def test_order_validation(client, user_headers, admin_headers, product_payload):
    product = _create_product(client, admin_headers, product_payload)
    _add_to_cart(client, user_headers, product["id"])

    assert _place_order(client, user_headers, pincode="123").status_code == 422
    assert _place_order(client, user_headers, phone="call me").status_code == 422
    assert _place_order(client, user_headers, name="   ").status_code == 422
    assert _place_order(client, user_headers, address="      ").status_code == 422
    bad_body = client.post(
        f"{API}/orders", json={"delivery": {"name": "x"}}, headers=user_headers
    )
    assert bad_body.status_code == 422


def test_list_and_get_my_orders(
    client, user_headers, admin_headers, product_payload
):
    first = _create_product(client, admin_headers, product_payload)
    second = _create_product(client, admin_headers, product_payload, name="Bananas")

    _add_to_cart(client, user_headers, first["id"])
    first_order = _place_order(client, user_headers).json()
    _add_to_cart(client, user_headers, second["id"], 2)
    second_order = _place_order(client, user_headers).json()

    page = client.get(f"{API}/orders", headers=user_headers).json()
    assert page["total"] == 2
    assert page["pages"] == 1
    assert {item["id"] for item in page["items"]} == {
        first_order["id"],
        second_order["id"],
    }

    found = client.get(f"{API}/orders/{first_order['id']}", headers=user_headers)
    assert found.status_code == 200
    assert found.json()["id"] == first_order["id"]

    assert (
        client.get(f"{API}/orders/no-such-order", headers=user_headers).status_code
        == 404
    )


def test_orders_are_private(client, user_headers, admin_headers, product_payload):
    product = _create_product(client, admin_headers, product_payload)
    _add_to_cart(client, user_headers, product["id"])
    order = _place_order(client, user_headers).json()

    response = client.post(
        f"{API}/auth/signup",
        json={
            "email": "other@example.com",
            "password": "secret123",
            "full_name": "Other User",
        },
    )
    assert response.status_code == 201, response.text
    other_headers = {
        "Authorization": f"Bearer {response.json()['access_token']}"
    }

    assert client.get(f"{API}/orders", headers=other_headers).json()["total"] == 0
    assert (
        client.get(f"{API}/orders/{order['id']}", headers=other_headers).status_code
        == 404
    )
