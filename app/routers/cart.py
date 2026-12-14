from contextlib import closing

from fastapi import APIRouter, Depends, HTTPException, Response, status

from app.core.errors import db_errors
from app.core.security import CurrentUser, get_current_user
from app.db.sqlite_client import get_sqlite_connection
from app.schemas.cart import (
    CartItemAdd,
    CartItemUpdate,
    CartOut,
    MAX_ITEM_QUANTITY,
)
from app.services import cart as cart_service
from app.services.cart import (
    CartItemNotFound,
    NotEnoughStock,
    ProductNotBuyable,
    ProductNotFound,
    QuantityLimit,
)

router = APIRouter(prefix="/cart", tags=["cart"])


def _db():
    return closing(get_sqlite_connection())


def _not_found(product_id: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"Product {product_id} not found",
    )


def _item_not_found(product_id: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"Product {product_id} is not in the cart",
    )


def _stock_conflict(exc: NotEnoughStock) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail=f"Only {exc.available} left in stock",
    )


@router.get("", response_model=CartOut, summary="Get my cart")
async def get_cart(
    current_user: CurrentUser = Depends(get_current_user),
) -> CartOut:
    with db_errors("load cart"):
        with _db() as client:
            return cart_service.get_cart(client, current_user.id)


@router.post(
    "/items",
    response_model=CartOut,
    status_code=status.HTTP_201_CREATED,
    summary="Add an item (merges quantity if already in the cart)",
)
async def add_item(
    payload: CartItemAdd,
    current_user: CurrentUser = Depends(get_current_user),
) -> CartOut:
    with db_errors("add item to cart"):
        with _db() as client:
            try:
                return cart_service.add_item(
                    client, current_user.id, payload.product_id, payload.quantity
                )
            except ProductNotFound as exc:
                raise _not_found(payload.product_id) from exc
            except ProductNotBuyable as exc:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Product '{exc.args[0]}' is not available",
                ) from exc
            except NotEnoughStock as exc:
                raise _stock_conflict(exc) from exc
            except QuantityLimit as exc:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Quantity limit for one item is {MAX_ITEM_QUANTITY}",
                ) from exc


@router.put(
    "/items/{product_id}",
    response_model=CartOut,
    summary="Set the quantity of one item",
)
async def set_quantity(
    product_id: str,
    payload: CartItemUpdate,
    current_user: CurrentUser = Depends(get_current_user),
) -> CartOut:
    with db_errors("update cart item"):
        with _db() as client:
            try:
                return cart_service.set_quantity(
                    client, current_user.id, product_id, payload.quantity
                )
            except CartItemNotFound as exc:
                raise _item_not_found(product_id) from exc
            except ProductNotFound as exc:
                raise _not_found(product_id) from exc
            except ProductNotBuyable as exc:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Product '{exc.args[0]}' is not available",
                ) from exc
            except NotEnoughStock as exc:
                raise _stock_conflict(exc) from exc


@router.delete(
    "/items/{product_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove one item",
)
async def remove_item(
    product_id: str,
    current_user: CurrentUser = Depends(get_current_user),
) -> Response:
    with db_errors("remove cart item"):
        with _db() as client:
            try:
                cart_service.remove_item(client, current_user.id, product_id)
            except CartItemNotFound as exc:
                raise _item_not_found(product_id) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete(
    "", status_code=status.HTTP_204_NO_CONTENT, summary="Empty my cart"
)
async def clear_cart(
    current_user: CurrentUser = Depends(get_current_user),
) -> Response:
    with db_errors("clear cart"):
        with _db() as client:
            cart_service.clear(client, current_user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
