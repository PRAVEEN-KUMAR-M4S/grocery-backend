"""Order SQL. No commits here: the service owns the checkout transaction."""

import sqlite3
import uuid
from datetime import datetime, timezone

COLUMNS = (
    "id, user_id, status, total_paise, delivery_name, delivery_phone, "
    "delivery_address, delivery_pincode, created_at, updated_at"
)


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_id() -> str:
    return str(uuid.uuid4())


def get(client: sqlite3.Connection, order_id: str) -> dict | None:
    row = client.execute(
        f"SELECT {COLUMNS} FROM orders WHERE id = ? LIMIT 1", (order_id,)
    ).fetchone()
    return dict(row) if row is not None else None


def list_for_user(
    client: sqlite3.Connection, user_id: str, page: int, page_size: int
) -> tuple[list[dict], int]:
    total = client.execute(
        "SELECT COUNT(*) FROM orders WHERE user_id = ?", (user_id,)
    ).fetchone()[0]
    rows = client.execute(
        f"SELECT {COLUMNS} FROM orders WHERE user_id = ? "
        "ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
        (user_id, page_size, (page - 1) * page_size),
    ).fetchall()
    return [dict(row) for row in rows], total


def set_status(
    client: sqlite3.Connection, order_id: str, status: str
) -> None:
    """Change the order status. No commit: caller commits."""
    client.execute(
        "UPDATE orders SET status = ?, updated_at = ? WHERE id = ?",
        (status, now(), order_id),
    )


def items_for_order(
    client: sqlite3.Connection, order_id: str
) -> list[dict]:
    rows = client.execute(
        """
        SELECT product_id, product_name, unit, unit_price_paise, quantity,
               line_total_paise
        FROM order_items
        WHERE order_id = ?
        ORDER BY product_name COLLATE NOCASE ASC
        """,
        (order_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def create_order(
    client: sqlite3.Connection,
    *,
    order_id: str,
    user_id: str,
    status: str,
    total_paise: int,
    delivery: dict,
    items: list[dict],
    timestamp: str,
) -> None:
    """Write the order and its line items. The caller commits."""
    client.execute(
        """
        INSERT INTO orders (
            id, user_id, status, total_paise, delivery_name, delivery_phone,
            delivery_address, delivery_pincode, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            order_id,
            user_id,
            status,
            total_paise,
            delivery["name"],
            delivery["phone"],
            delivery["address"],
            delivery["pincode"],
            timestamp,
            timestamp,
        ),
    )
    client.executemany(
        """
        INSERT INTO order_items (
            id, order_id, product_id, product_name, unit, unit_price_paise,
            quantity, line_total_paise, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                new_id(),
                order_id,
                line["product_id"],
                line["product_name"],
                line["unit"],
                line["unit_price_paise"],
                line["quantity"],
                line["line_total_paise"],
                timestamp,
            )
            for line in items
        ],
    )
