"""Cart business rules.

The server owns price and stock:
- the client never sends a price, so it cannot change the total;
- a product must be available and in stock to enter the cart;
- the requested quantity may not be more than the stock;
- line totals and the subtotal are computed from `effective_price`.
"""

import sqlite3

from app.core.money import to_rupees
from app.repositories import cart as cart_repo
from app.repositories import products as products_repo
from app.schemas.cart import CartItemOut, CartOut, MAX_ITEM_QUANTITY


class ProductNotFound(Exception):
    """No product with this id."""


class ProductNotBuyable(Exception):
    """The product is hidden or sold out."""


class NotEnoughStock(Exception):
    """The requested quantity is more than the stock."""

    def __init__(self, available: int):
        super().__init__(available)
        self.available = available


class QuantityLimit(Exception):
    """The customer tried to hold more than MAX_ITEM_QUANTITY of one product."""


class CartItemNotFound(Exception):
    """This product is not in the cart."""


def _effective_paise(item: dict) -> int:
    """Selling price in paise: the discount when set, otherwise the price."""
    discount = item["discount_price_paise"]
    return discount if discount is not None else item["price_paise"]


def _item_out(item: dict) -> CartItemOut:
    unit_paise = _effective_paise(item)
    line_paise = unit_paise * item["quantity"]
    return CartItemOut(
        product_id=item["product_id"],
        name=item["name"],
        image_url=item["image_url"],
        unit=item["unit"],
        quantity=item["quantity"],
        unit_price=to_rupees(unit_paise),
        line_total=to_rupees(line_paise),
        stock_quantity=item["stock_quantity"],
        is_in_stock=bool(item["is_available"]) and item["stock_quantity"] > 0,
    )


def to_out(cart: dict, items: list[dict]) -> CartOut:
    rows = [_item_out(item) for item in items]
    subtotal_paise = sum(_effective_paise(item) * item["quantity"] for item in items)
    return CartOut(
        id=cart["id"],
        items=rows,
        item_count=len(rows),
        total_quantity=sum(row.quantity for row in rows),
        subtotal=to_rupees(subtotal_paise),
        updated_at=cart["updated_at"],
    )


def get_cart(client: sqlite3.Connection, user_id: str) -> CartOut:
    cart = cart_repo.get_or_create(client, user_id)
    return to_out(cart, cart_repo.list_items(client, cart["id"]))


def _check_product(client: sqlite3.Connection, product_id: str) -> dict:
    product = products_repo.get(client, product_id)
    if product is None:
        raise ProductNotFound(product_id)
    if not product["is_available"] or product["stock_quantity"] <= 0:
        raise ProductNotBuyable(product["name"])
    return product


def add_item(
    client: sqlite3.Connection, user_id: str, product_id: str, quantity: int
) -> CartOut:
    product = _check_product(client, product_id)
    cart = cart_repo.get_or_create(client, user_id)

    existing = cart_repo.get_quantity(client, cart["id"], product_id)
    wanted = quantity + (existing or 0)

    if wanted > MAX_ITEM_QUANTITY:
        raise QuantityLimit()
    if wanted > product["stock_quantity"]:
        raise NotEnoughStock(product["stock_quantity"])

    cart_repo.add_item(client, cart["id"], product_id, quantity)
    return get_cart(client, user_id)


def set_quantity(
    client: sqlite3.Connection, user_id: str, product_id: str, quantity: int
) -> CartOut:
    cart = cart_repo.get_or_create(client, user_id)
    if cart_repo.get_quantity(client, cart["id"], product_id) is None:
        raise CartItemNotFound(product_id)

    product = _check_product(client, product_id)
    if quantity > product["stock_quantity"]:
        raise NotEnoughStock(product["stock_quantity"])

    cart_repo.set_quantity(client, cart["id"], product_id, quantity)
    return get_cart(client, user_id)


def remove_item(
    client: sqlite3.Connection, user_id: str, product_id: str
) -> None:
    cart = cart_repo.get_or_create(client, user_id)
    if not cart_repo.delete_item(client, cart["id"], product_id):
        raise CartItemNotFound(product_id)


def clear(client: sqlite3.Connection, user_id: str) -> None:
    cart = cart_repo.get_or_create(client, user_id)
    cart_repo.clear(client, cart["id"])
