"""Cart SQL. Only this module writes cart queries.

No HTTP and no business rules here. Stock and price checks live in the service.
"""

import sqlite3
import uuid
from datetime import datetime, timezone

CART_COLUMNS = "id, user_id, created_at, updated_at"


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_id() -> str:
    return str(uuid.uuid4())


def _touch(client: sqlite3.Connection, cart_id: str) -> None:
    client.execute(
        "UPDATE carts SET updated_at = ? WHERE id = ?", (now(), cart_id)
    )


def get_or_create(client: sqlite3.Connection, user_id: str) -> dict:
    """Return the user's cart, creating it on the first call."""
    timestamp = now()
    client.execute(
        """
        INSERT INTO carts (id, user_id, created_at, updated_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(user_id) DO NOTHING
        """,
        (new_id(), user_id, timestamp, timestamp),
    )
    client.commit()
    row = client.execute(
        f"SELECT {CART_COLUMNS} FROM carts WHERE user_id = ? LIMIT 1", (user_id,)
    ).fetchone()
    return dict(row)


def list_items(client: sqlite3.Connection, cart_id: str) -> list[dict]:
    """Cart rows joined with live product data (name, price, stock)."""
    rows = client.execute(
        """
        SELECT
            ci.product_id, ci.quantity, ci.created_at, ci.updated_at,
            p.name, p.image_url, p.unit, p.price_paise, p.discount_price_paise,
            p.stock_quantity, p.is_available
        FROM cart_items ci
        JOIN products p ON p.id = ci.product_id
        WHERE ci.cart_id = ?
        ORDER BY ci.created_at ASC, p.name COLLATE NOCASE ASC
        """,
        (cart_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def get_quantity(
    client: sqlite3.Connection, cart_id: str, product_id: str
) -> int | None:
    row = client.execute(
        "SELECT quantity FROM cart_items WHERE cart_id = ? AND product_id = ?",
        (cart_id, product_id),
    ).fetchone()
    return row[0] if row is not None else None


def add_item(
    client: sqlite3.Connection, cart_id: str, product_id: str, quantity: int
) -> None:
    """Insert the item, or add to its quantity if it is already in the cart."""
    timestamp = now()
    client.execute(
        """
        INSERT INTO cart_items (
            id, cart_id, product_id, quantity, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(cart_id, product_id) DO UPDATE SET
            quantity = cart_items.quantity + excluded.quantity,
            updated_at = excluded.updated_at
        """,
        (new_id(), cart_id, product_id, quantity, timestamp, timestamp),
    )
    _touch(client, cart_id)
    client.commit()


def set_quantity(
    client: sqlite3.Connection, cart_id: str, product_id: str, quantity: int
) -> bool:
    cursor = client.execute(
        "UPDATE cart_items SET quantity = ?, updated_at = ? "
        "WHERE cart_id = ? AND product_id = ?",
        (quantity, now(), cart_id, product_id),
    )
    _touch(client, cart_id)
    client.commit()
    return cursor.rowcount > 0


def delete_item(
    client: sqlite3.Connection, cart_id: str, product_id: str
) -> bool:
    cursor = client.execute(
        "DELETE FROM cart_items WHERE cart_id = ? AND product_id = ?",
        (cart_id, product_id),
    )
    _touch(client, cart_id)
    client.commit()
    return cursor.rowcount > 0


def clear_items(client: sqlite3.Connection, cart_id: str) -> None:
    """Empty the cart without committing, for use inside a bigger transaction."""
    client.execute("DELETE FROM cart_items WHERE cart_id = ?", (cart_id,))
    _touch(client, cart_id)


def clear(client: sqlite3.Connection, cart_id: str) -> None:
    clear_items(client, cart_id)
    client.commit()
