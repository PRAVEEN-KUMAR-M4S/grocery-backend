"""Order business rules.

Checkout turns the cart into an order in one transaction:

1. read the cart and check every product is available with enough stock;
2. copy name, unit and price into order_items (a snapshot);
3. reduce product stock;
4. write the order and its items;
5. empty the cart;
6. commit once, or roll back all of the above on any failure.

The client sends no prices or totals. They come from the products table.
"""

import sqlite3

from app.core.money import to_rupees
from app.repositories import cart as cart_repo
from app.repositories import orders as orders_repo
from app.repositories import products as products_repo
from app.schemas.order import (
    DeliveryIn,
    OrderCreate,
    OrderItemOut,
    OrderOut,
    OrderPage,
)

STATUS_PENDING = "pending"


class EmptyCart(Exception):
    """Checkout needs at least one item."""


class ItemUnavailable(Exception):
    """A cart item is hidden, sold out, or has less stock than the quantity."""

    def __init__(self, name: str, available: int, is_available: bool = True):
        super().__init__(name, available)
        if not is_available:
            self.detail = f"'{name}' is not available"
        elif available <= 0:
            self.detail = f"'{name}' is out of stock"
        else:
            self.detail = f"Only {available} of '{name}' left in stock"


class StockChanged(Exception):
    """Stock ran out between the check and the update."""


class OrderNotFound(Exception):
    """No order with this id for this user."""


def _unit_paise(item: dict) -> int:
    discount = item["discount_price_paise"]
    return discount if discount is not None else item["price_paise"]


def to_out(row: dict, items: list[dict]) -> OrderOut:
    lines = [
        OrderItemOut(
            product_id=item["product_id"],
            name=item["product_name"],
            unit=item["unit"],
            quantity=item["quantity"],
            unit_price=to_rupees(item["unit_price_paise"]),
            line_total=to_rupees(item["line_total_paise"]),
        )
        for item in items
    ]
    return OrderOut(
        id=row["id"],
        status=row["status"],
        items=lines,
        item_count=len(lines),
        total_quantity=sum(line.quantity for line in lines),
        total=to_rupees(row["total_paise"]),
        delivery=DeliveryIn(
            name=row["delivery_name"],
            phone=row["delivery_phone"],
            address=row["delivery_address"],
            pincode=row["delivery_pincode"],
        ),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def get_order(
    client: sqlite3.Connection, user_id: str, order_id: str
) -> OrderOut:
    row = orders_repo.get(client, order_id)
    # Another user's order is reported as missing, not as forbidden: do not
    # reveal that the id exists.
    if row is None or row["user_id"] != user_id:
        raise OrderNotFound(order_id)
    return to_out(row, orders_repo.items_for_order(client, order_id))


def list_orders(
    client: sqlite3.Connection, user_id: str, page: int, page_size: int
) -> OrderPage:
    rows, total = orders_repo.list_for_user(client, user_id, page, page_size)
    pages = (total + page_size - 1) // page_size
    return OrderPage(
        items=[
            to_out(row, orders_repo.items_for_order(client, row["id"]))
            for row in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
        pages=pages,
    )


def create_order(
    client: sqlite3.Connection, user_id: str, payload: OrderCreate
) -> OrderOut:
    cart = cart_repo.get_or_create(client, user_id)
    cart_items = cart_repo.list_items(client, cart["id"])
    if not cart_items:
        raise EmptyCart()

    lines: list[dict] = []
    total_paise = 0
    for item in cart_items:
        if not item["is_available"] or item["stock_quantity"] < item["quantity"]:
            raise ItemUnavailable(
                item["name"], item["stock_quantity"], item["is_available"]
            )
        unit_paise = _unit_paise(item)
        line_paise = unit_paise * item["quantity"]
        total_paise += line_paise
        lines.append(
            {
                "product_id": item["product_id"],
                "product_name": item["name"],
                "unit": item["unit"],
                "unit_price_paise": unit_paise,
                "quantity": item["quantity"],
                "line_total_paise": line_paise,
            }
        )

    order_id = orders_repo.new_id()
    timestamp = orders_repo.now()

    try:
        for line in lines:
            # The WHERE clause makes the stock check part of the update, so two
            # checkouts cannot sell the same last unit.
            if not products_repo.decrement_stock(
                client, line["product_id"], line["quantity"]
            ):
                raise StockChanged()

        orders_repo.create_order(
            client,
            order_id=order_id,
            user_id=user_id,
            status=STATUS_PENDING,
            total_paise=total_paise,
            delivery=payload.delivery.model_dump(),
            items=lines,
            timestamp=timestamp,
        )
        cart_repo.clear_items(client, cart["id"])
        client.commit()
    except Exception:
        client.rollback()
        raise

    return get_order(client, user_id, order_id)
