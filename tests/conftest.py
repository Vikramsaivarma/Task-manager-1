"""Shared pytest fixtures."""

import pytest

from app import create_app
from app.extensions import db as _db


@pytest.fixture()
def app():
    app = create_app("testing")
    with app.app_context():
        _db.create_all()
        yield app
        _db.session.remove()
        _db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


def _register_and_login(client, username, email, password="password123"):
    client.post(
        "/api/v1/auth/register",
        json={"username": username, "email": email, "password": password},
    )
    token = client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}
    ).get_json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def auth_headers(client):
    """Headers for a default logged-in user (alice)."""
    return _register_and_login(client, "alice", "alice@example.com")


@pytest.fixture()
def other_auth_headers(client):
    """Headers for a second, unrelated user (bob)."""
    return _register_and_login(client, "bob", "bob@example.com")


@pytest.fixture()
def make_headers(client):
    """Factory fixture: register + log in an arbitrary user, return headers."""

    def _make(username: str, email: str, password: str = "password123"):
        return _register_and_login(client, username, email, password)

    return _make
