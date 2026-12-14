"""Payment SQL. One payment row per order."""

import sqlite3
import uuid
from datetime import datetime, timezone

COLUMNS = (
    "id, order_id, razorpay_order_id, razorpay_payment_id, "
    "razorpay_signature, amount_paise, currency, status, created_at, updated_at"
)


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_id() -> str:
    return str(uuid.uuid4())


def get_by_order(
    client: sqlite3.Connection, order_id: str
) -> dict | None:
    row = client.execute(
        f"SELECT {COLUMNS} FROM payments WHERE order_id = ? LIMIT 1",
        (order_id,),
    ).fetchone()
    return dict(row) if row is not None else None


def get_by_razorpay_order(
    client: sqlite3.Connection, razorpay_order_id: str
) -> dict | None:
    row = client.execute(
        f"SELECT {COLUMNS} FROM payments WHERE razorpay_order_id = ? LIMIT 1",
        (razorpay_order_id,),
    ).fetchone()
    return dict(row) if row is not None else None


def mark_paid(
    client: sqlite3.Connection,
    payment_id: str,
    razorpay_payment_id: str,
    signature: str | None,
) -> None:
    """Store the payment id and signature. No commit: caller commits."""
    client.execute(
        """
        UPDATE payments
        SET razorpay_payment_id = ?,
            razorpay_signature = COALESCE(?, razorpay_signature),
            status = 'paid',
            updated_at = ?
        WHERE id = ?
        """,
        (razorpay_payment_id, signature, now(), payment_id),
    )


def mark_status(
    client: sqlite3.Connection, payment_id: str, status: str
) -> None:
    client.execute(
        "UPDATE payments SET status = ?, updated_at = ? WHERE id = ?",
        (status, now(), payment_id),
    )


def upsert(
    client: sqlite3.Connection,
    *,
    order_id: str,
    razorpay_order_id: str,
    amount_paise: int,
    currency: str,
) -> dict:
    """Create the payment row, or point an existing one at the new Razorpay order."""
    timestamp = now()
    existing = get_by_order(client, order_id)
    if existing is None:
        client.execute(
            """
            INSERT INTO payments (
                id, order_id, razorpay_order_id, amount_paise, currency,
                status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, 'created', ?, ?)
            """,
            (
                new_id(),
                order_id,
                razorpay_order_id,
                amount_paise,
                currency,
                timestamp,
                timestamp,
            ),
        )
    else:
        client.execute(
            """
            UPDATE payments
            SET razorpay_order_id = ?, amount_paise = ?, currency = ?,
                status = 'created', updated_at = ?
            WHERE order_id = ?
            """,
            (
                razorpay_order_id,
                amount_paise,
                currency,
                timestamp,
                order_id,
            ),
        )
    client.commit()
    return get_by_order(client, order_id)
