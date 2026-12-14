from contextlib import closing

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.core.errors import db_errors
from app.core.security import CurrentUser, get_current_user
from app.db.sqlite_client import get_sqlite_connection
from app.schemas.order import OrderCreate, OrderOut, OrderPage
from app.services import orders as order_service
from app.services.orders import (
    EmptyCart,
    ItemUnavailable,
    OrderNotFound,
    StockChanged,
)

router = APIRouter(prefix="/orders", tags=["orders"])

PAGE_SIZE_DEFAULT = 20
PAGE_SIZE_MAX = 100


def _db():
    return closing(get_sqlite_connection())


def _not_found(order_id: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"Order {order_id} not found",
    )


@router.post(
    "",
    response_model=OrderOut,
    status_code=status.HTTP_201_CREATED,
    summary="Place an order from my cart",
)
async def create_order(
    payload: OrderCreate,
    current_user: CurrentUser = Depends(get_current_user),
) -> OrderOut:
    with db_errors("create order"):
        with _db() as client:
            try:
                return order_service.create_order(
                    client, current_user.id, payload
                )
            except EmptyCart as exc:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Cart is empty",
                ) from exc
            except ItemUnavailable as exc:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT, detail=exc.detail
                ) from exc
            except StockChanged as exc:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Stock changed. Check your cart and try again",
                ) from exc


@router.get("", response_model=OrderPage, summary="List my orders")
async def list_orders(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=PAGE_SIZE_DEFAULT, ge=1, le=PAGE_SIZE_MAX),
    current_user: CurrentUser = Depends(get_current_user),
) -> OrderPage:
    with db_errors("load orders"):
        with _db() as client:
            return order_service.list_orders(
                client, current_user.id, page, page_size
            )


@router.get("/{order_id}", response_model=OrderOut, summary="Get one of my orders")
async def get_order(
    order_id: str,
    current_user: CurrentUser = Depends(get_current_user),
) -> OrderOut:
    with db_errors("load order"):
        with _db() as client:
            try:
                return order_service.get_order(
                    client, current_user.id, order_id
                )
            except OrderNotFound as exc:
                raise _not_found(order_id) from exc
