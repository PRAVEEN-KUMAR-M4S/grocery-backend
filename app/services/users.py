"""SQLite user accounts stored with scrypt password hashes."""

import sqlite3
import uuid
from datetime import datetime, timezone

from app.core.passwords import hash_password

TABLE = "users"
AUTH_COLUMNS = (
    "id, email, full_name, created_at, updated_at, password_hash, is_admin"
)
PUBLIC_COLUMNS = "id, email, full_name, created_at, updated_at, is_admin"


class UserExists(Exception):
    """An account already uses this email address."""


class UserNotFound(Exception):
    """No account with this id."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _row_to_dict(row: sqlite3.Row | None) -> dict | None:
    return dict(row) if row is not None else None


def create_user(
    client: sqlite3.Connection,
    email: str,
    password: str,
    full_name: str | None,
) -> dict:
    """Insert an account and return it (including password_hash)."""
    user_id = str(uuid.uuid4())
    now = _now()
    try:
        client.execute(
            """
            INSERT INTO users (
                id, email, password_hash, full_name, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                email.lower(),
                hash_password(password),
                full_name,
                now,
                now,
            ),
        )
        client.commit()
    except sqlite3.IntegrityError as exc:
        raise UserExists(email) from exc

    row = client.execute(
        f"SELECT {AUTH_COLUMNS} FROM users WHERE id = ?", (user_id,)
    ).fetchone()
    if row is None:
        raise RuntimeError("Database returned no row for the new user")
    return _row_to_dict(row)


def get_user_by_email(
    client: sqlite3.Connection, email: str
) -> dict | None:
    row = client.execute(
        f"SELECT {AUTH_COLUMNS} FROM users WHERE email = ? LIMIT 1",
        (email.lower(),),
    ).fetchone()
    return _row_to_dict(row)


def get_user(client: sqlite3.Connection, user_id: str) -> dict | None:
    row = client.execute(
        f"SELECT {PUBLIC_COLUMNS} FROM users WHERE id = ? LIMIT 1",
        (user_id,),
    ).fetchone()
    return _row_to_dict(row)


def update_password(
    client: sqlite3.Connection, user_id: str, new_password: str
) -> None:
    cursor = client.execute(
        "UPDATE users SET password_hash = ?, updated_at = ? WHERE id = ?",
        (hash_password(new_password), _now(), user_id),
    )
    client.commit()
    if cursor.rowcount == 0:
        raise UserNotFound(user_id)
