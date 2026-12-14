"""Product SQL. Only this module writes product queries.

It knows the table columns; it does not know HTTP or business rules.
"""

import sqlite3
import uuid
from datetime import datetime, timezone

from app.core.money import to_paise

TABLE = "products"
COLUMNS = (
    "id, name, description, category, price_paise, discount_price_paise, "
    "image_url, stock_quantity, unit, is_available, created_at, updated_at"
)

SORT_SQL = {
    "newest": "created_at DESC, name COLLATE NOCASE ASC",
    "name": "name COLLATE NOCASE ASC",
    "price_asc": "COALESCE(discount_price_paise, price_paise) ASC",
    "price_desc": "COALESCE(discount_price_paise, price_paise) DESC",
}


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_id() -> str:
    return str(uuid.uuid4())


def _like(term: str) -> str:
    """Escape LIKE wildcards so a user searching '50%' matches literally."""
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _row(row: sqlite3.Row | None) -> dict | None:
    return dict(row) if row is not None else None


def create(
    client: sqlite3.Connection,
    *,
    name: str,
    description: str,
    category: str,
    price: int,
    discount_price: int | None,
    image_url: str | None,
    stock_quantity: int,
    unit: str,
    is_available: bool,
    product_id: str | None = None,
) -> dict:
    product_id = product_id or new_id()
    timestamp = now()
    client.execute(
        """
        INSERT INTO products (
            id, name, description, category, price_paise, discount_price_paise,
            image_url, stock_quantity, unit, is_available, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            product_id,
            name,
            description,
            category,
            price,
            discount_price,
            image_url,
            stock_quantity,
            unit,
            int(is_available),
            timestamp,
            timestamp,
        ),
    )
    client.commit()
    return get(client, product_id)


def get(client: sqlite3.Connection, product_id: str) -> dict | None:
    row = client.execute(
        f"SELECT {COLUMNS} FROM products WHERE id = ? LIMIT 1", (product_id,)
    ).fetchone()
    return _row(row)


def get_by_name(client: sqlite3.Connection, name: str) -> dict | None:
    row = client.execute(
        f"SELECT {COLUMNS} FROM products WHERE name = ? COLLATE NOCASE LIMIT 1",
        (name,),
    ).fetchone()
    return _row(row)


def list_products(
    client: sqlite3.Connection,
    *,
    q: str | None = None,
    category: str | None = None,
    in_stock_only: bool = False,
    sort: str = "newest",
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[dict], int]:
    """Return one page of products and the total number of matches."""
    where: list[str] = []
    params: list[object] = []

    if q:
        where.append("(name LIKE ? ESCAPE '\\' OR description LIKE ? ESCAPE '\\')")
        params.extend([_like(q), _like(q)])
    if category:
        where.append("category = ? COLLATE NOCASE")
        params.append(category)
    if in_stock_only:
        where.append("is_available = 1 AND stock_quantity > 0")

    where_sql = f"WHERE {' AND '.join(where)}" if where else ""
    total = client.execute(
        f"SELECT COUNT(*) FROM products {where_sql}", params
    ).fetchone()[0]

    offset = (page - 1) * page_size
    rows = client.execute(
        f"SELECT {COLUMNS} FROM products {where_sql} "
        f"ORDER BY {SORT_SQL.get(sort, SORT_SQL['newest'])} LIMIT ? OFFSET ?",
        [*params, page_size, offset],
    ).fetchall()
    return [dict(row) for row in rows], total


def update(
    client: sqlite3.Connection, product_id: str, changes: dict
) -> dict | None:
    """Update the given columns (already named as table columns)."""
    allowed = {
        "name",
        "description",
        "category",
        "price_paise",
        "discount_price_paise",
        "image_url",
        "stock_quantity",
        "unit",
        "is_available",
    }
    fields = {key: value for key, value in changes.items() if key in allowed}
    if not fields:
        return get(client, product_id)

    assignments = ", ".join(f"{key} = ?" for key in fields)
    cursor = client.execute(
        f"UPDATE products SET {assignments}, updated_at = ? WHERE id = ?",
        [*fields.values(), now(), product_id],
    )
    client.commit()
    if cursor.rowcount == 0:
        return None
    return get(client, product_id)


def delete(client: sqlite3.Connection, product_id: str) -> bool:
    cursor = client.execute("DELETE FROM products WHERE id = ?", (product_id,))
    client.commit()
    return cursor.rowcount > 0


def decrement_stock(
    client: sqlite3.Connection, product_id: str, quantity: int
) -> bool:
    """Reduce stock only if enough is left. No commit: the caller owns the
    transaction, so an order and its stock changes commit together."""
    cursor = client.execute(
        "UPDATE products SET stock_quantity = stock_quantity - ?, updated_at = ? "
        "WHERE id = ? AND stock_quantity >= ?",
        (quantity, now(), product_id, quantity),
    )
    return cursor.rowcount > 0


def price_to_paise(amount) -> int:
    return to_paise(amount)
