"""Tests for rate limiting on the auth endpoints."""

import pytest

from app.extensions import limiter


@pytest.fixture()
def limited_app(app):
    """App with a tight limit and a fresh limiter storage."""
    app.config["AUTH_RATE_LIMIT"] = "3 per minute"
    limiter.storage.reset()
    yield app
    limiter.storage.reset()


def test_login_hits_rate_limit(limited_app, client):
    limited_app.config["AUTH_RATE_LIMIT"] = "3 per minute"
    payload = {"email": "nobody@example.com", "password": "password123"}

    statuses = [client.post("/api/v1/auth/login", json=payload).status_code for _ in range(4)]
    assert statuses[:3] == [401, 401, 401]  # allowed attempts fail normally
    assert statuses[3] == 429


def test_rate_limit_uses_standard_error_format(limited_app, client):
    payload = {"email": "nobody@example.com", "password": "password123"}
    for _ in range(4):
        response = client.post("/api/v1/auth/login", json=payload)
    assert response.status_code == 429
    body = response.get_json()["error"]
    assert body["code"] == "rate_limit_exceeded"
    assert body["message"]


def test_register_hits_rate_limit(limited_app, client):
    payload = {"username": "u1", "email": "u1@example.com", "password": "password123"}
    statuses = [client.post("/api/v1/auth/register", json=payload).status_code for _ in range(4)]
    assert statuses[3] == 429
