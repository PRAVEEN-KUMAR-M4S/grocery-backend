import os
import sqlite3
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Must be set before app.core.config is imported.
os.environ["JWT_SECRET"] = "pytest-only-secret-not-for-production"

from app.app import app  # noqa: E402
from app.core.config import settings  # noqa: E402

API = "/api/v1"
PASSWORD = "secret123"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """A TestClient backed by a throw-away database for each test."""
    monkeypatch.setattr(settings, "SQLITE_DB_PATH", str(tmp_path / "test.db"))
    with TestClient(app) as test_client:
        yield test_client


def signup(client, email: str = "user@example.com") -> dict:
    response = client.post(
        f"{API}/auth/signup",
        json={"email": email, "password": PASSWORD, "full_name": "Test User"},
    )
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture()
def user_headers(client):
    tokens = signup(client)
    return {"Authorization": f"Bearer {tokens['access_token']}"}


@pytest.fixture()
def admin_headers(client, user_headers):
    conn = sqlite3.connect(settings.SQLITE_DB_PATH)
    try:
        conn.execute("UPDATE users SET is_admin = 1")
        conn.commit()
    finally:
        conn.close()
    return user_headers


@pytest.fixture()
def product_payload() -> dict:
    return {
        "name": "Test Apples",
        "description": "Crisp red apples",
        "category": "Fruits",
        "price": 120.5,
        "discount_price": 110,
        "image_url": "https://placehold.co/600x400/png?text=Apples",
        "stock_quantity": 25,
        "unit": "kg",
        "is_available": True,
    }
