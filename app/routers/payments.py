import json
from contextlib import closing

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.core import razorpay
from app.core.config import settings
from app.core.errors import db_errors
from app.core.security import CurrentUser, get_current_user
from app.db.sqlite_client import get_sqlite_connection
from app.schemas.payment import PaymentOrderOut, PaymentStatusOut, PaymentVerifyIn
from app.services import payments as payment_service
from app.services.orders import OrderNotFound
from app.services.payments import (
    AlreadyPaid,
    InvalidSignature,
    OrderNotPayable,
    PaymentMismatch,
    PaymentNotFound,
    PaymentProviderError,
    PaymentsNotConfigured,
)

router = APIRouter(tags=["payments"])


def _db():
    return closing(get_sqlite_connection())


@router.post(
    "/orders/{order_id}/payment",
    response_model=PaymentOrderOut,
    status_code=status.HTTP_201_CREATED,
    summary="Create a Razorpay order for my order",
)
async def create_payment(
    order_id: str,
    current_user: CurrentUser = Depends(get_current_user),
) -> PaymentOrderOut:
    with db_errors("create payment order"):
        with _db() as client:
            try:
                return payment_service.create_payment(
                    client, current_user.id, order_id
                )
            except OrderNotFound as exc:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Order {order_id} not found",
                ) from exc
            except OrderNotPayable as exc:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Order is {exc.status}, not pending payment",
                ) from exc
            except PaymentsNotConfigured as exc:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Payments are not configured",
                ) from exc
            except PaymentProviderError as exc:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Could not create the payment order",
                ) from exc


@router.post(
    "/orders/{order_id}/payment/verify",
    response_model=PaymentStatusOut,
    summary="Verify the Checkout signature and mark the order paid",
)
async def verify_payment(
    order_id: str,
    payload: PaymentVerifyIn,
    current_user: CurrentUser = Depends(get_current_user),
) -> PaymentStatusOut:
    with db_errors("verify payment"):
        with _db() as client:
            try:
                return payment_service.verify_payment(
                    client, current_user.id, order_id, payload
                )
            except OrderNotFound as exc:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Order {order_id} not found",
                ) from exc
            except PaymentNotFound as exc:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Payment was not started for this order",
                ) from exc
            except PaymentMismatch as exc:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Payment does not match this order",
                ) from exc
            except InvalidSignature as exc:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invalid payment signature",
                ) from exc
            except AlreadyPaid as exc:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Order is already paid with another payment",
                ) from exc


@router.post(
    "/payments/webhook",
    summary="Razorpay webhook (called by Razorpay, not by the app)",
)
async def razorpay_webhook(request: Request) -> dict:
    if not settings.RAZORPAY_WEBHOOK_SECRET:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Webhook is not configured",
        )

    body = await request.body()
    signature = request.headers.get("X-Razorpay-Signature")
    if not razorpay.verify_webhook_signature(body, signature):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid webhook signature",
        )

    try:
        event_body = json.loads(body)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid webhook payload",
        ) from exc

    entity = (
        (event_body.get("payload") or {}).get("payment") or {}
    ).get("entity") or {}

    with db_errors("handle payment webhook"):
        with _db() as client:
            result = payment_service.handle_webhook(
                client, event_body.get("event", ""), entity
            )
    return {"status": result}
