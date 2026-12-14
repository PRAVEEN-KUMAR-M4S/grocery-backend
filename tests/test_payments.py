import hashlib
import hmac
import json
import sqlite3

from app.core.config import settings
from app.core.razorpay import RazorpayError

API = "/api/v1"
DELIVERY = {
    "name": "Test User",
    "phone": "9876543210",
    "address": "12 MG Road, Bengaluru",
    "pincode": "560001",
}


def _setup_order(client, user_headers, admin_headers, product_payload) -> dict:
    created = client.post(
        f"{API}/products", json=product_payload, headers=admin_headers
    )
    assert created.status_code == 201, created.text
    product = created.json()

    added = client.post(
        f"{API}/cart/items",
        json={"product_id": product["id"], "quantity": 2},
        headers=user_headers,
    )
    assert added.status_code == 201, added.text

    placed = client.post(
        f"{API}/orders", json={"delivery": DELIVERY}, headers=user_headers
    )
    assert placed.status_code == 201, placed.text
    return placed.json()


def _pay(client, headers, order_id: str):
    return client.post(f"{API}/orders/{order_id}/payment", headers=headers)


def _set_order_status(order_id: str, status: str) -> None:
    conn = sqlite3.connect(settings.SQLITE_DB_PATH)
    try:
        conn.execute(
            "UPDATE orders SET status = ? WHERE id = ?", (status, order_id)
        )
        conn.commit()
    finally:
        conn.close()


def _configure(monkeypatch) -> None:
    monkeypatch.setattr(settings, "RAZORPAY_KEY_ID", "rzp_test_key")
    monkeypatch.setattr(settings, "RAZORPAY_KEY_SECRET", "test_secret")


def test_payment_requires_login(client):
    assert (
        client.post(f"{API}/orders/some-order/payment").status_code == 401
    )


def test_payment_not_configured_returns_503(
    client, user_headers, admin_headers, product_payload
):
    order = _setup_order(client, user_headers, admin_headers, product_payload)
    response = _pay(client, user_headers, order["id"])
    assert response.status_code == 503
    assert response.json()["detail"] == "Payments are not configured"


def test_create_payment_order(
    client, user_headers, admin_headers, product_payload, monkeypatch
):
    _configure(monkeypatch)
    calls = []

    def fake_create_order(amount_paise, receipt, notes=None):
        calls.append(
            {"amount_paise": amount_paise, "receipt": receipt, "notes": notes}
        )
        return {
            "id": "order_test123",
            "amount": amount_paise,
            "currency": "INR",
            "status": "created",
        }

    monkeypatch.setattr(
        "app.services.payments.razorpay.create_order", fake_create_order
    )

    order = _setup_order(client, user_headers, admin_headers, product_payload)
    response = _pay(client, user_headers, order["id"])
    assert response.status_code == 201, response.text
    body = response.json()

    assert body["order_id"] == order["id"]
    assert body["razorpay_order_id"] == "order_test123"
    assert body["razorpay_key_id"] == "rzp_test_key"
    assert body["amount"] == 220.0
    assert body["currency"] == "INR"
    assert body["status"] == "created"
    assert "test_secret" not in response.text

    # The amount sent to Razorpay is the order total in paise, not rupees.
    assert calls[0]["amount_paise"] == 22000
    assert calls[0]["receipt"] == order["id"]

    # A retry reuses the Razorpay order instead of making a second one.
    again = _pay(client, user_headers, order["id"])
    assert again.status_code == 201
    assert again.json()["razorpay_order_id"] == "order_test123"
    assert len(calls) == 1


def test_payment_rejects_non_pending_order(
    client, user_headers, admin_headers, product_payload, monkeypatch
):
    _configure(monkeypatch)
    order = _setup_order(client, user_headers, admin_headers, product_payload)
    _set_order_status(order["id"], "paid")

    response = _pay(client, user_headers, order["id"])
    assert response.status_code == 409
    assert response.json()["detail"] == "Order is paid, not pending payment"


def test_payment_is_private(
    client, user_headers, admin_headers, product_payload
):
    order = _setup_order(client, user_headers, admin_headers, product_payload)

    signup = client.post(
        f"{API}/auth/signup",
        json={
            "email": "payer@example.com",
            "password": "secret123",
            "full_name": "Other User",
        },
    )
    assert signup.status_code == 201, signup.text
    other_headers = {
        "Authorization": f"Bearer {signup.json()['access_token']}"
    }

    assert _pay(client, other_headers, order["id"]).status_code == 404
    assert _pay(client, other_headers, "no-such-order").status_code == 404


def _payment_signature(razorpay_order_id: str, razorpay_payment_id: str) -> str:
    message = f"{razorpay_order_id}|{razorpay_payment_id}".encode()
    return hmac.new(
        settings.RAZORPAY_KEY_SECRET.encode(), message, hashlib.sha256
    ).hexdigest()


def _start_payment(client, user_headers, admin_headers, product_payload, monkeypatch):
    """Create an order and a Razorpay order, with Razorpay mocked."""
    _configure(monkeypatch)
    monkeypatch.setattr(
        "app.services.payments.razorpay.create_order",
        lambda amount_paise, receipt, notes=None: {
            "id": "order_test123",
            "currency": "INR",
        },
    )
    order = _setup_order(client, user_headers, admin_headers, product_payload)
    payment = _pay(client, user_headers, order["id"])
    assert payment.status_code == 201, payment.text
    return order, payment.json()


def test_verify_payment_marks_order_paid(
    client, user_headers, admin_headers, product_payload, monkeypatch
):
    order, payment = _start_payment(
        client, user_headers, admin_headers, product_payload, monkeypatch
    )
    signature = _payment_signature("order_test123", "pay_test456")

    response = client.post(
        f"{API}/orders/{order['id']}/payment/verify",
        json={
            "razorpay_order_id": "order_test123",
            "razorpay_payment_id": "pay_test456",
            "razorpay_signature": signature,
        },
        headers=user_headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["payment_id"] == payment["payment_id"]
    assert body["razorpay_payment_id"] == "pay_test456"
    assert body["payment_status"] == "paid"
    assert body["order_status"] == "paid"

    order_after = client.get(
        f"{API}/orders/{order['id']}", headers=user_headers
    ).json()
    assert order_after["status"] == "paid"

    # A retry with the same payment id is safe and changes nothing.
    retry = client.post(
        f"{API}/orders/{order['id']}/payment/verify",
        json={
            "razorpay_order_id": "order_test123",
            "razorpay_payment_id": "pay_test456",
            "razorpay_signature": signature,
        },
        headers=user_headers,
    )
    assert retry.status_code == 200
    assert retry.json()["order_status"] == "paid"


def test_verify_rejects_bad_signature(
    client, user_headers, admin_headers, product_payload, monkeypatch
):
    order, _ = _start_payment(
        client, user_headers, admin_headers, product_payload, monkeypatch
    )

    response = client.post(
        f"{API}/orders/{order['id']}/payment/verify",
        json={
            "razorpay_order_id": "order_test123",
            "razorpay_payment_id": "pay_test456",
            "razorpay_signature": "deadbeef",
        },
        headers=user_headers,
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid payment signature"

    order_after = client.get(
        f"{API}/orders/{order['id']}", headers=user_headers
    ).json()
    assert order_after["status"] == "pending"


def test_verify_needs_an_existing_payment(
    client, user_headers, admin_headers, product_payload
):
    order = _setup_order(client, user_headers, admin_headers, product_payload)
    response = client.post(
        f"{API}/orders/{order['id']}/payment/verify",
        json={
            "razorpay_order_id": "order_none",
            "razorpay_payment_id": "pay_none",
            "razorpay_signature": "sig",
        },
        headers=user_headers,
    )
    assert response.status_code == 404


def test_verify_is_private(
    client, user_headers, admin_headers, product_payload, monkeypatch
):
    order, _ = _start_payment(
        client, user_headers, admin_headers, product_payload, monkeypatch
    )
    signup = client.post(
        f"{API}/auth/signup",
        json={
            "email": "verify@example.com",
            "password": "secret123",
            "full_name": "Other User",
        },
    )
    other_headers = {
        "Authorization": f"Bearer {signup.json()['access_token']}"
    }

    response = client.post(
        f"{API}/orders/{order['id']}/payment/verify",
        json={
            "razorpay_order_id": "order_test123",
            "razorpay_payment_id": "pay_test456",
            "razorpay_signature": _payment_signature(
                "order_test123", "pay_test456"
            ),
        },
        headers=other_headers,
    )
    assert response.status_code == 404


WEBHOOK_SECRET = "whsec_test"


def _webhook(client, payload: dict, signature: str):
    return client.post(
        f"{API}/payments/webhook",
        content=json.dumps(payload).encode(),
        headers={
            "Content-Type": "application/json",
            "X-Razorpay-Signature": signature,
        },
    )


def _webhook_signature(body: bytes) -> str:
    return hmac.new(
        WEBHOOK_SECRET.encode(), body, hashlib.sha256
    ).hexdigest()


def _captured_event(razorpay_order_id: str, payment_id: str) -> dict:
    return {
        "event": "payment.captured",
        "payload": {
            "payment": {
                "entity": {
                    "id": payment_id,
                    "order_id": razorpay_order_id,
                    "status": "captured",
                }
            }
        },
    }


def test_webhook_is_not_configured_by_default(client):
    response = _webhook(
        client, _captured_event("order_x", "pay_x"), "whatever"
    )
    assert response.status_code == 503


def test_webhook_marks_order_paid(
    client, user_headers, admin_headers, product_payload, monkeypatch
):
    order, _ = _start_payment(
        client, user_headers, admin_headers, product_payload, monkeypatch
    )
    monkeypatch.setattr(settings, "RAZORPAY_WEBHOOK_SECRET", WEBHOOK_SECRET)

    body = json.dumps(_captured_event("order_test123", "pay_webhook1")).encode()
    response = client.post(
        f"{API}/payments/webhook",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Razorpay-Signature": _webhook_signature(body),
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "paid"

    order_after = client.get(
        f"{API}/orders/{order['id']}", headers=user_headers
    ).json()
    assert order_after["status"] == "paid"

    # Razorpay can deliver the same event twice. The second one is ignored.
    duplicate = client.post(
        f"{API}/payments/webhook",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Razorpay-Signature": _webhook_signature(body),
        },
    )
    assert duplicate.status_code == 200
    assert duplicate.json()["status"] == "ignored"


def test_webhook_rejects_bad_signature(
    client, user_headers, admin_headers, product_payload, monkeypatch
):
    order, _ = _start_payment(
        client, user_headers, admin_headers, product_payload, monkeypatch
    )
    monkeypatch.setattr(settings, "RAZORPAY_WEBHOOK_SECRET", WEBHOOK_SECRET)

    response = _webhook(
        client, _captured_event("order_test123", "pay_bad"), "bad-signature"
    )
    assert response.status_code == 400

    order_after = client.get(
        f"{API}/orders/{order['id']}", headers=user_headers
    ).json()
    assert order_after["status"] == "pending"


def test_webhook_ignores_unknown_payment(
    client, monkeypatch
):
    monkeypatch.setattr(settings, "RAZORPAY_WEBHOOK_SECRET", WEBHOOK_SECRET)
    body = json.dumps(_captured_event("order_unknown", "pay_x")).encode()
    response = client.post(
        f"{API}/payments/webhook",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Razorpay-Signature": _webhook_signature(body),
        },
    )
    assert response.status_code == 200
    assert response.json()["status"] == "ignored"


def test_razorpay_failure_returns_502(
    client, user_headers, admin_headers, product_payload, monkeypatch
):
    _configure(monkeypatch)

    def fail(*args, **kwargs):
        raise RazorpayError("Razorpay rejected the order request")

    monkeypatch.setattr("app.services.payments.razorpay.create_order", fail)

    order = _setup_order(client, user_headers, admin_headers, product_payload)
    response = _pay(client, user_headers, order["id"])
    assert response.status_code == 502
    assert response.json()["detail"] == "Could not create the payment order"
