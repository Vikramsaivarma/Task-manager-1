"""Tests added by the five-check hardening passes (security, API, UI, ops)."""

from datetime import timedelta

import pytest

from app.services import auth_service, token_service


def _register_web(client, username="harduser", email="hard@example.com", password="password123"):
    return client.post(
        "/register",
        data={
            "username": username,
            "email": email,
            "password": password,
            "confirm": password,
        },
    )


# --------------------------------------------------------------------------- #
# Pass 1 - security & auth hardening
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("sub", ["not-a-number", "0", "-5", "", True, None])
def test_access_token_with_bad_subject_is_rejected(app, client, sub):
    token = token_service._encode(
        {"sub": sub, "type": token_service.TOKEN_TYPE_ACCESS}, timedelta(minutes=5)
    )
    response = client.get("/api/v1/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "invalid_token"


def test_refresh_token_with_bad_subject_is_rejected(app, client):
    token = token_service._encode(
        {"sub": "abc", "type": token_service.TOKEN_TYPE_REFRESH}, timedelta(days=1)
    )
    response = client.post("/api/v1/auth/refresh", json={"refresh_token": token})
    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "invalid_token"


def test_authenticate_checks_a_hash_even_for_unknown_email(app, monkeypatch):
    calls: list[str] = []
    real_check = auth_service.check_password_hash

    def spy(password_hash, password):
        calls.append(password_hash)
        return real_check(password_hash, password)

    monkeypatch.setattr(auth_service, "check_password_hash", spy)
    # Even with the dummy hash's own password, an unknown email authenticates to None.
    assert auth_service.authenticate("ghost@example.com", "timing-equalizer") is None
    assert len(calls) == 1
    assert calls[0] == auth_service._dummy_password_hash()


def test_register_maps_integrity_error_race_to_conflict(app, client, monkeypatch):
    from sqlalchemy.exc import IntegrityError

    from app.extensions import db

    def boom():
        raise IntegrityError("INSERT INTO users", {}, Exception("duplicate key"))

    monkeypatch.setattr(db.session, "commit", boom)
    response = client.post(
        "/api/v1/auth/register",
        json={"username": "racer", "email": "racer@example.com", "password": "password123"},
    )
    assert response.status_code == 409
    assert response.get_json()["error"]["code"] == "conflict"


def test_security_headers_on_pages_api_and_errors(client):
    for path in ("/login", "/api/v1/health", "/does-not-exist", "/api/v1/nope"):
        response = client.get(path)
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert response.headers["X-Frame-Options"] == "DENY"
        assert response.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"


def test_auth_cookies_are_httponly_and_samesite_lax(client):
    response = _register_web(client)
    cookies = [c for c in response.headers.getlist("Set-Cookie") if "tm_" in c]
    assert len(cookies) == 2
    for cookie in cookies:
        assert "HttpOnly" in cookie
        assert "SameSite=Lax" in cookie


# --------------------------------------------------------------------------- #
# Pass 2 - API correctness & validation
# --------------------------------------------------------------------------- #


def test_list_integer_param_errors_name_the_bad_param(client, auth_headers):
    for query, bad in (
        ("per_page=abc", "per_page"),
        ("page=abc", "page"),
        ("page=1&per_page=x", "per_page"),
    ):
        response = client.get(f"/api/v1/tasks?{query}", headers=auth_headers)
        assert response.status_code == 400, query
        error = response.get_json()["error"]
        assert error["details"]["param"] == bad
        assert bad in error["message"]


def test_non_object_json_body_is_rejected(client, auth_headers):
    created = client.post("/api/v1/tasks", json={"title": "Target"}, headers=auth_headers)
    task_id = created.get_json()["id"]
    for body in ([1, 2, 3], "just a string", 42, True):
        post = client.post("/api/v1/tasks", json=body, headers=auth_headers)
        assert post.status_code == 400, body
        assert post.get_json()["error"]["code"] == "bad_request"
        patch = client.patch(f"/api/v1/tasks/{task_id}", json=body, headers=auth_headers)
        assert patch.status_code == 400, body


def test_empty_patch_body_is_a_noop(client, auth_headers):
    created = client.post("/api/v1/tasks", json={"title": "Stable"}, headers=auth_headers)
    task_id = created.get_json()["id"]
    response = client.patch(f"/api/v1/tasks/{task_id}", json={}, headers=auth_headers)
    assert response.status_code == 200
    assert response.get_json()["title"] == "Stable"


def test_soft_deleted_task_is_gone_for_every_verb(app, client, auth_headers):
    from app.extensions import db
    from app.models import Task

    created = client.post("/api/v1/tasks", json={"title": "Doomed"}, headers=auth_headers)
    task_id = created.get_json()["id"]

    assert client.delete(f"/api/v1/tasks/{task_id}", headers=auth_headers).status_code == 204
    assert client.get(f"/api/v1/tasks/{task_id}", headers=auth_headers).status_code == 404
    assert (
        client.patch(
            f"/api/v1/tasks/{task_id}", json={"title": "Back"}, headers=auth_headers
        ).status_code
        == 404
    )
    assert client.delete(f"/api/v1/tasks/{task_id}", headers=auth_headers).status_code == 404

    # The row is kept (soft delete), just stamped with deleted_at.
    row = db.session.get(Task, task_id)
    assert row is not None
    assert row.deleted_at is not None


def test_list_page_beyond_last_page_returns_empty_items(client, auth_headers):
    client.post("/api/v1/tasks", json={"title": "Only one"}, headers=auth_headers)
    response = client.get("/api/v1/tasks?page=5", headers=auth_headers)
    assert response.status_code == 200
    body = response.get_json()
    assert body["items"] == []
    assert body["total"] == 1
    assert body["pages"] == 1


def test_malformed_json_body_is_reported_as_validation_error(client, auth_headers):
    response = client.post(
        "/api/v1/tasks",
        data="{not valid json",
        content_type="application/json",
        headers=auth_headers,
    )
    assert response.status_code == 422
    assert response.get_json()["error"]["code"] == "validation_error"


# --------------------------------------------------------------------------- #
# Pass 3 - web UI, templates & JS
# --------------------------------------------------------------------------- #


def test_board_truncates_at_limit_with_accurate_note(app, client):
    from app.extensions import db
    from app.models import Task, User

    _register_web(client)
    user = User.query.filter_by(username="harduser").one()
    db.session.add_all([Task(user_id=user.id, title=f"Board bulk {i:03d}") for i in range(105)])
    db.session.commit()

    page = client.get("/tasks/board")
    assert page.status_code == 200
    html = page.data
    assert html.count(b'<article class="kb-card') == 100
    assert b"Showing the first 100 of 105 matching tasks." in html


def test_board_without_tasks_renders_three_empty_columns(client):
    _register_web(client)
    page = client.get("/tasks/board")
    assert page.status_code == 200
    assert page.data.count(b'class="kb-column"') == 3
    assert b"Nothing here yet" in page.data


def test_auth_forms_bound_input_lengths(client):
    login = client.get("/login").data
    assert b'maxlength="255"' in login
    assert b'maxlength="128"' in login
    register = client.get("/register").data
    assert register.count(b'maxlength="128"') == 2


def test_static_assets_are_served(client):
    js = client.get("/static/js/app.js")
    css = client.get("/static/css/style.css")
    assert js.status_code == 200
    assert b"dragstart" in js.data
    assert css.status_code == 200
    assert b"kb-column" in css.data


# --------------------------------------------------------------------------- #
# Pass 4 - reliability, config & packaging
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("value", "expected"),
    [("debug", "DEBUG"), ("WARNING", "WARNING"), ("not-a-level", "INFO")],
)
def test_log_level_is_applied_with_safe_fallback(monkeypatch, value, expected):
    import logging

    from app import create_app
    from app.config import TestingConfig

    monkeypatch.setattr(TestingConfig, "LOG_LEVEL", value)
    app = create_app("testing")
    assert app.logger.level == getattr(logging, expected)


def test_models_repr_and_hash_method_outside_app_context():
    from app.models import Task
    from app.models.user import DEFAULT_PASSWORD_HASH_METHOD, User, password_hash_method

    # Runs with no Flask app context: falls back to the default hasher.
    assert password_hash_method() == DEFAULT_PASSWORD_HASH_METHOD
    assert repr(User(username="repruser", email="repr@example.com")) == "<User repruser>"
    assert repr(Task(title="Represent me")) == "<Task None 'Represent me'>"


def test_proxy_middleware_is_wrapped_only_when_trusted(monkeypatch):
    from app import create_app
    from app.config import TestingConfig

    assert type(create_app("testing").wsgi_app).__name__ != "ProxyFix"

    monkeypatch.setattr(TestingConfig, "TRUST_PROXY_HEADERS", True)
    trusted = create_app("testing")
    assert type(trusted.wsgi_app).__name__ == "ProxyFix"


def test_wsgi_entrypoint_exposes_a_flask_app(monkeypatch):
    import importlib

    monkeypatch.setenv("FLASK_ENV", "testing")
    module = importlib.import_module("wsgi")
    assert module.app.testing is True
    assert type(module.app).__name__ == "Flask"


def test_wsgi_reports_configuration_errors_instead_of_crashing(monkeypatch):
    import importlib

    from werkzeug.test import Client

    from app.config import ProductionConfig

    wsgi_module = importlib.import_module("wsgi")
    try:
        monkeypatch.setenv("FLASK_ENV", "production")
        monkeypatch.setattr(ProductionConfig, "SECRET_KEY", None)
        monkeypatch.setattr(ProductionConfig, "JWT_SECRET_KEY", None)
        broken = importlib.reload(wsgi_module)
        response = Client(broken.app).get("/api/v1/health")
        text = response.get_data(as_text=True)
        assert response.status_code == 500
        assert "not configured correctly" in text
        assert "SECRET_KEY" in text
        assert response.headers["Cache-Control"] == "no-store"
    finally:
        monkeypatch.undo()
        monkeypatch.setenv("FLASK_ENV", "testing")
        importlib.reload(wsgi_module)


def test_access_token_for_missing_user_is_rejected(app, client):
    token = token_service._encode(
        {"sub": "99999", "type": token_service.TOKEN_TYPE_ACCESS}, timedelta(minutes=5)
    )
    response = client.get("/api/v1/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "invalid_token"
