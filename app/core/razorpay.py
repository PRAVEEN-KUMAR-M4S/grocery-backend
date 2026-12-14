"""Thin Razorpay API client.

The key secret stays in this module. It is used only in the HTTP Basic Auth
header and is never logged or returned in an API response.
"""

import hashlib
import hmac
import logging

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 10


class RazorpayError(Exception):
    """Razorpay refused the call, or could not be reached."""


def is_configured() -> bool:
    return bool(settings.RAZORPAY_KEY_ID and settings.RAZORPAY_KEY_SECRET)


def verify_payment_signature(
    razorpay_order_id: str, razorpay_payment_id: str, signature: str | None
) -> bool:
    """Check the signature Razorpay Checkout returned to the app.

    Razorpay signs `order_id|payment_id` with HMAC-SHA256 and the key secret.
    Only the server knows the secret, so only the server can check this.
    """
    if not is_configured() or not signature:
        return False
    message = f"{razorpay_order_id}|{razorpay_payment_id}".encode()
    expected = hmac.new(
        settings.RAZORPAY_KEY_SECRET.encode(), message, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, signature)


def verify_webhook_signature(body: bytes, signature: str | None) -> bool:
    """Check the `X-Razorpay-Signature` header against the raw request body."""
    secret = settings.RAZORPAY_WEBHOOK_SECRET
    if not secret or not signature:
        return False
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def create_order(
    amount_paise: int, receipt: str, notes: dict | None = None
) -> dict:
    """Create a Razorpay order and return its JSON body.

    Razorpay expects the amount in paise, the same unit the database uses.
    """
    if not is_configured():
        raise RazorpayError("Razorpay keys are not set")

    try:
        response = httpx.post(
            f"{settings.RAZORPAY_BASE_URL.rstrip('/')}/orders",
            json={
                "amount": amount_paise,
                "currency": settings.RAZORPAY_CURRENCY,
                "receipt": receipt,
                "notes": notes or {},
            },
            auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET),
            timeout=TIMEOUT_SECONDS,
        )
    except httpx.HTTPError as exc:
        logger.error("Razorpay request failed: %s", exc)
        raise RazorpayError("Could not reach Razorpay") from exc

    if response.status_code >= 400:
        # The body can hold details, but no secret. Keep it in the log only.
        logger.error(
            "Razorpay error %s: %s", response.status_code, response.text
        )
        raise RazorpayError("Razorpay rejected the order request")

    body = response.json()
    if not body.get("id"):
        raise RazorpayError("Razorpay response has no order id")
    return body
