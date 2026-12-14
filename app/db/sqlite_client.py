import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from app.core.config import settings

MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "migrations"


def _database_path() -> Path:
    path = Path(settings.SQLITE_DB_PATH)
    if not path.is_absolute():
        path = Path.cwd() / path
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def initialize_database(client: sqlite3.Connection) -> None:
    """Apply every .sql file in migrations/ exactly once, in file-name order.

    Applied file names are recorded in `schema_migrations`, so a new migration
    is added by dropping a new .sql file into the folder. This is the SQLite
    replacement for Alembic: the project uses plain sqlite3, not SQLAlchemy.
    """
    client.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            name TEXT PRIMARY KEY,
            applied_at TEXT NOT NULL
        )
        """
    )
    applied = {
        row[0] for row in client.execute("SELECT name FROM schema_migrations")
    }

    for migration in sorted(MIGRATIONS_DIR.glob("*.sql")):
        if migration.name in applied:
            continue
        client.executescript(migration.read_text(encoding="utf-8"))
        client.execute(
            "INSERT INTO schema_migrations (name, applied_at) VALUES (?, ?)",
            (migration.name, datetime.now(timezone.utc).isoformat()),
        )
        client.commit()


def get_sqlite_connection() -> sqlite3.Connection:
    client = sqlite3.connect(
        _database_path(),
        timeout=30,
        check_same_thread=False,
    )
    client.row_factory = sqlite3.Row
    client.execute("PRAGMA foreign_keys = ON")
    initialize_database(client)
    return client
