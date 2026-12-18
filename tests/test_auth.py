"""Tests for register, login, refresh, and protected /me endpoint."""

import jwt


def register(client, **overrides):
    payload = {
        "username": "alice",
        "email": "alice@example.com",
        "password": "supersecret1",
    }
    payload.update(overrides)
    return client.post("/api/v1/auth/register", json=payload)


def login(client, email="alice@example.com", password="supersecret1"):
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


# --- register ---------------------------------------------------------------


def test_register_returns_201_without_password(client):
    response = register(client)
    assert response.status_code == 201
    body = response.get_json()
    assert body["username"] == "alice"
    assert body["email"] == "alice@example.com"
    assert "password" not in body
    assert "password_hash" not in body
    assert "id" in body


def test_register_duplicate_email_returns_409(client):
    register(client)
    response = register(client, username="someoneelse")
    assert response.status_code == 409
    assert response.get_json()["error"]["details"]["field"] == "email"


def test_register_duplicate_username_returns_409(client):
    register(client)
    response = register(client, email="other@example.com")
    assert response.status_code == 409
    assert response.get_json()["error"]["details"]["field"] == "username"


def test_register_weak_password_returns_422(client):
    response = register(client, password="short")
    assert response.status_code == 422
    assert "password" in response.get_json()["error"]["details"]


def test_register_missing_fields_returns_422(client):
    response = client.post("/api/v1/auth/register", json={})
    assert response.status_code == 422
    details = response.get_json()["error"]["details"]
    assert set(details) == {"username", "email", "password"}


def test_register_invalid_email_returns_422(client):
    response = register(client, email="not-an-email")
    assert response.status_code == 422
    assert "email" in response.get_json()["error"]["details"]


# --- login ------------------------------------------------------------------


def test_login_returns_token_pair(client):
    register(client)
    response = login(client)
    assert response.status_code == 200
    body = response.get_json()
    assert body["token_type"] == "Bearer"
    assert body["expires_in"] > 0
    assert isinstance(body["access_token"], str)
    assert isinstance(body["refresh_token"], str)


def test_login_wrong_password_returns_401(client):
    register(client)
    response = login(client, password="wrongpassword")
    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "invalid_credentials"


def test_login_unknown_email_returns_401(client):
    response = login(client)
    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "invalid_credentials"


# --- protected route --------------------------------------------------------


def _access_token(client):
    register(client)
    return login(client).get_json()["access_token"]


def test_me_returns_current_user(client):
    token = _access_token(client)
    response = client.get("/api/v1/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.get_json()["email"] == "alice@example.com"


def test_me_without_token_returns_401(client):
    response = client.get("/api/v1/me")
    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "invalid_token"


def test_me_with_garbage_token_returns_401(client):
    response = client.get("/api/v1/me", headers={"Authorization": "Bearer nonsense"})
    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "invalid_token"


def test_me_with_refresh_token_returns_401(client):
    """A refresh token must not work as an access token."""
    register(client)
    refresh = login(client).get_json()["refresh_token"]
    response = client.get("/api/v1/me", headers={"Authorization": f"Bearer {refresh}"})
    assert response.status_code == 401


# --- refresh ----------------------------------------------------------------


def test_refresh_returns_new_access_token(client):
    register(client)
    refresh = login(client).get_json()["refresh_token"]
    response = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh})
    assert response.status_code == 200
    body = response.get_json()
    assert body["token_type"] == "Bearer"
    assert "access_token" in body
    # the new access token actually works
    me = client.get("/api/v1/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200


def test_refresh_with_access_token_returns_401(client):
    token = _access_token(client)
    response = client.post("/api/v1/auth/refresh", json={"refresh_token": token})
    assert response.status_code == 401


def test_refresh_with_expired_token_returns_401(app, client):
    import time

    expired = jwt.encode(
        {
            "sub": "1",
            "type": "refresh",
            "iat": int(time.time()) - 7200,
            "exp": int(time.time()) - 3600,
        },
        app.config["JWT_SECRET_KEY"],
        algorithm="HS256",
    )
    response = client.post("/api/v1/auth/refresh", json={"refresh_token": expired})
    assert response.status_code == 401
    assert response.get_json()["error"]["message"] == "Token has expired."


def test_refresh_missing_token_returns_422(client):
    response = client.post("/api/v1/auth/refresh", json={})
    assert response.status_code == 422
