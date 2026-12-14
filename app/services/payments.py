"""Payment rules: create a Razorpay order for one of my orders.

The server sends the amount, never the client. The amount comes from
orders.total_paise, which was fixed at checkout.
"""

import sqlite3

from app.core import razorpay
from app.core.money import to_rupees
from app.core.config import settings
from app.repositories import orders as orders_repo
from app.repositories import payments as payments_repo
from app.schemas.payment import PaymentOrderOut, PaymentStatusOut, PaymentVerifyIn
from app.services import orders as orders_service
from app.services.orders import STATUS_PENDING, OrderNotFound

STATUS_CREATED = "created"
STATUS_PAID = "paid"
STATUS_FAILED = "failed"


class PaymentsNotConfigured(Exception):
    """The server has no Razorpay keys."""


class OrderNotPayable(Exception):
    """Only a pending order can be paid."""

    def __init__(self, status: str):
        super().__init__(status)
        self.status = status


class PaymentProviderError(Exception):
    """Razorpay refused the request or was unreachable."""


class PaymentNotFound(Exception):
    """Payment creation was never started for this order."""


class PaymentMismatch(Exception):
    """The Razorpay order id does not belong to this order."""


class InvalidSignature(Exception):
    """The signature does not match the order, payment and key secret."""


class AlreadyPaid(Exception):
    """This order was already paid with a different payment id."""


def to_out(row: dict) -> PaymentOrderOut:
    return PaymentOrderOut(
        order_id=row["order_id"],
        payment_id=row["id"],
        razorpay_key_id=settings.RAZORPAY_KEY_ID,
        razorpay_order_id=row["razorpay_order_id"],
        amount=to_rupees(row["amount_paise"]),
        currency=row["currency"],
        status=row["status"],
    )


def _status_out(payment: dict, order: dict) -> PaymentStatusOut:
    return PaymentStatusOut(
        order_id=payment["order_id"],
        payment_id=payment["id"],
        razorpay_payment_id=payment["razorpay_payment_id"],
        payment_status=payment["status"],
        order_status=order["status"],
    )


def verify_payment(
    client: sqlite3.Connection,
    user_id: str,
    order_id: str,
    payload: PaymentVerifyIn,
) -> PaymentStatusOut:
    """Check the Checkout signature, then mark the payment and order paid."""
    order = orders_repo.get(client, order_id)
    if order is None or order["user_id"] != user_id:
        raise OrderNotFound(order_id)

    payment = payments_repo.get_by_order(client, order_id)
    if payment is None:
        raise PaymentNotFound(order_id)
    if payment["razorpay_order_id"] != payload.razorpay_order_id:
        raise PaymentMismatch(payload.razorpay_order_id)

    if payment["status"] == STATUS_PAID:
        if payment["razorpay_payment_id"] == payload.razorpay_payment_id:
            return _status_out(payment, order)  # a safe retry
        raise AlreadyPaid()

    if not razorpay.verify_payment_signature(
        payload.razorpay_order_id,
        payload.razorpay_payment_id,
        payload.razorpay_signature,
    ):
        # Nothing is written on a bad signature.
        raise InvalidSignature()

    payments_repo.mark_paid(
        client,
        payment["id"],
        payload.razorpay_payment_id,
        payload.razorpay_signature,
    )
    if order["status"] == STATUS_PENDING:
        orders_repo.set_status(client, order_id, STATUS_PAID)
    client.commit()

    return _status_out(
        payments_repo.get_by_order(client, order_id),
        orders_repo.get(client, order_id),
    )


def handle_webhook(
    client: sqlite3.Connection, event: str, entity: dict
) -> str:
    """Apply one Razorpay webhook event. Returns a short result for the log.

    Razorpay may send the same event more than once, so every change is safe to
    repeat. The signature is already checked by the router.
    """
    razorpay_order_id = entity.get("order_id")
    razorpay_payment_id = entity.get("id")
    if not razorpay_order_id or not razorpay_payment_id:
        return "ignored"

    payment = payments_repo.get_by_razorpay_order(client, razorpay_order_id)
    if payment is None:
        return "ignored"  # not one of our payments

    if event == "payment.failed":
        if payment["status"] == STATUS_CREATED:
            payments_repo.mark_status(client, payment["id"], STATUS_FAILED)
            client.commit()
            return "failed"
        return "ignored"

    if event != "payment.captured":
        return "ignored"

    if payment["status"] == STATUS_PAID:
        return "ignored"

    payments_repo.mark_paid(
        client, payment["id"], razorpay_payment_id, signature=None
    )
    order = orders_repo.get(client, payment["order_id"])
    if order is not None and order["status"] == STATUS_PENDING:
        orders_repo.set_status(client, order["id"], STATUS_PAID)
    client.commit()
    return "paid"


def create_payment(
    client: sqlite3.Connection, user_id: str, order_id: str
) -> PaymentOrderOut:
    order = orders_repo.get(client, order_id)
    # Another user's order looks missing, the same as in the orders module.
    if order is None or order["user_id"] != user_id:
        raise OrderNotFound(order_id)
    if order["status"] != STATUS_PENDING:
        raise OrderNotPayable(order["status"])

    existing = payments_repo.get_by_order(client, order_id)
    if existing is not None and existing["status"] == STATUS_CREATED:
        # The app may retry the request. Reuse the same Razorpay order.
        return to_out(existing)

    if not razorpay.is_configured():
        raise PaymentsNotConfigured()

    try:
        created = razorpay.create_order(
            amount_paise=order["total_paise"],
            receipt=order_id,
            notes={"order_id": order_id},
        )
    except razorpay.RazorpayError as exc:
        raise PaymentProviderError(str(exc)) from exc

    row = payments_repo.upsert(
        client,
        order_id=order_id,
        razorpay_order_id=created["id"],
        amount_paise=order["total_paise"],
        currency=created.get("currency", settings.RAZORPAY_CURRENCY),
    )
    return to_out(row)
