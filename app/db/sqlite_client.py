import sqlite3
from pathlib import Path

from app.core.config import settings


def _database_path() -> Path:
    path = Path(settings.SQLITE_DB_PATH)
    if not path.is_absolute():
        path = Path.cwd() / path
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def initialize_database(client: sqlite3.Connection) -> None:
    client.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY,
            email TEXT NOT NULL UNIQUE COLLATE NOCASE
                CHECK (email = lower(email)),
            password_hash TEXT NOT NULL,
            full_name TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE UNIQUE INDEX IF NOT EXISTS users_email_idx
            ON users(email);
        """
    )


def get_sqlite_connection() -> sqlite3.Connection:
    client = sqlite3.connect(
        _database_path(),
        timeout=30,
        check_same_thread=False,
    )
    client.row_factory = sqlite3.Row
    initialize_database(client)
    return client
