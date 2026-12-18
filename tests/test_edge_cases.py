"""Edge-case tests: template filters, error handlers, page validation branches."""

from datetime import UTC, datetime, timedelta, timezone

import pytest
from werkzeug.exceptions import abort

from app.exceptions import BadRequestError, NotFoundError
from app.extensions import db, limiter
from app.models import Status, Task, User
from app.services import task_service

PAGE_USER = {"username": "edgeuser", "email": "edge@example.com", "password": "password123"}


def _register_page(client, **overrides):
    data = {**PAGE_USER, **overrides}
    data.setdefault("confirm", data["password"])
    return client.post("/register", data=data)


def _add_task(client, **fields):
    data = {"title": "Task", "status": "todo", "priority": "low", **fields}
    return client.post("/tasks/new", data=data)


# --------------------------------------------------------------------------- #
# Template filters
# --------------------------------------------------------------------------- #


def test_datetime_filter_formats_utc_and_handles_empty(app):
    fmt = app.jinja_env.filters["datetime"]
    assert fmt(None) == ""
    # Naive values are treated as UTC; aware values are converted to UTC.
    assert fmt(datetime(2027, 3, 1, 10, 30)) == "Mar 1, 2027 · 10:30 UTC"
    tz = timezone(timedelta(hours=2))
    assert fmt(datetime(2027, 3, 1, 12, 30, tzinfo=tz)) == "Mar 1, 2027 · 10:30 UTC"


def test_duerel_filter_reports_all_magnitudes(app):
    rel = app.jinja_env.filters["duerel"]
    base = datetime.now(UTC)
    assert rel(None) == ""
    # Past due: overdue wording (singular and plural intact).
    assert rel(base - timedelta(seconds=30)) == "Overdue by less than a minute"
    assert rel(base - timedelta(minutes=5, seconds=30)) == "Overdue by 5 minutes"
    assert rel(base - timedelta(days=2, hours=12)) == "Overdue by 2 days"
    # Future: due-in wording with pluralisation for minutes / hours / days.
    assert rel(base + timedelta(seconds=30)) == "Due in less than a minute"
    assert rel(base + timedelta(minutes=1, seconds=30)) == "Due in 1 minute"
    assert rel(base + timedelta(minutes=5, seconds=30)) == "Due in 5 minutes"
    assert rel(base + timedelta(hours=1, minutes=30)) == "Due in 1 hour"
    assert rel(base + timedelta(hours=2, minutes=30)) == "Due in 2 hours"
    assert rel(base + timedelta(days=1, hours=12)) == "Due in 1 day"
    assert rel(base + timedelta(days=3, hours=12)) == "Due in 3 days"
    # Naive datetimes are interpreted as UTC, matching stored values.
    naive_past = rel(datetime(2020, 1, 1))
    assert naive_past.startswith("Overdue by ")
    assert naive_past.endswith(" days")


# --------------------------------------------------------------------------- #
# Error handlers
# --------------------------------------------------------------------------- #


def test_html_405_renders_friendly_page(client):
    response = client.post("/tasks")  # /tasks only accepts GET
    assert response.status_code == 405
    assert response.content_type.startswith("text/html")
    assert b"Method not allowed" in response.data


def test_api_405_uses_error_envelope(client):
    response = client.put("/api/v1/tasks")
    assert response.status_code == 405
    assert response.get_json()["error"]["code"] == "method_not_allowed"


def test_generic_http_exception_uses_html_page(app, client):
    @app.get("/_teapot")
    def teapot():
        abort(418)

    response = client.get("/_teapot")
    assert response.status_code == 418
    assert b"418" in response.data


def test_explicit_abort_500_uses_server_error_handler(app, client):
    @app.get("/api/v1/_abort500")
    def abort500():
        abort(500)

    response = client.get("/api/v1/_abort500")
    assert response.status_code == 500
    assert response.get_json()["error"]["code"] == "server_error"


def test_unexpected_exception_returns_envelope_for_api(app, client):
    @app.get("/api/v1/_explode")
    def explode():
        raise RuntimeError("kaboom")

    response = client.get("/api/v1/_explode")
    assert response.status_code == 500
    assert response.get_json()["error"]["code"] == "server_error"


def test_unexpected_exception_returns_html_for_pages(app, client):
    @app.get("/_explode")
    def explode():
        raise RuntimeError("kaboom")

    response = client.get("/_explode")
    assert response.status_code == 500
    assert response.content_type.startswith("text/html")
    assert b"Server error" in response.data


def test_page_rate_limit_flashes_toast_and_redirects(app, client):
    app.config["AUTH_RATE_LIMIT"] = "2 per minute"
    limiter.storage.reset()
    payload = {"email": "nobody@example.com", "password": "password123"}
    try:
        client.post("/login", data=payload)
        client.post("/login", data=payload)
        response = client.post("/login", data=payload, follow_redirects=True)
        assert response.status_code == 200
        assert b"Too many attempts" in response.data
    finally:
        limiter.storage.reset()


# --------------------------------------------------------------------------- #
# Service guards
# --------------------------------------------------------------------------- #


def test_api_missing_bearer_token_returns_401(client):
    response = client.get("/api/v1/tasks")
    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "invalid_token"


def test_refresh_rejects_token_for_deleted_user(client):
    _register_page(client)
    refresh_token = client.get_cookie("tm_refresh_token").value
    User.query.delete()
    db.session.commit()

    response = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_token})
    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "invalid_token"


def test_list_tasks_service_rejects_unknown_sort(app):
    user = User(username="sorter", email="sorter@example.com")
    user.set_password("password123")
    db.session.add(user)
    db.session.commit()

    with pytest.raises(BadRequestError):
        task_service.list_tasks(user, sort="title")


def test_update_task_rejects_unknown_fields(app):
    user = User(username="guard", email="guard@example.com")
    user.set_password("password123")
    db.session.add(user)
    db.session.commit()
    task = task_service.create_task(user, {"title": "Guarded"})

    with pytest.raises(BadRequestError) as excinfo:
        task_service.update_task(user, task.id, {"user_id": 123})
    assert "user_id" in excinfo.value.details["fields"]

    assert task_service.get_task_or_404(user, task.id).title == "Guarded"
    assert task_service.get_task_or_404(user, task.id).user_id == user.id


# --------------------------------------------------------------------------- #
# Page validation and error branches
# --------------------------------------------------------------------------- #


def test_login_page_redirects_logged_in_user_to_next(client):
    _register_page(client)
    response = client.get("/login?next=/tasks/new")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/tasks/new")


def test_login_rejects_empty_fields(client):
    response = client.post("/login", data={"email": "", "password": ""})
    assert response.status_code == 200
    assert b"Please fill in both your email and password." in response.data


def test_login_rejects_malformed_email(client):
    response = client.post("/login", data={"email": "not-an-email", "password": "password123"})
    assert response.status_code == 200
    assert b"Not a valid email address" in response.data


def test_register_page_redirects_logged_in_user(client):
    _register_page(client)
    response = client.get("/register")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/tasks")


def test_register_validation_error_rerenders_form(client):
    response = _register_page(client, username="ab")
    assert response.status_code == 200
    assert b"Length must be between 3 and 80" in response.data


def test_new_task_form_renders(client):
    _register_page(client)
    response = client.get("/tasks/new")
    assert response.status_code == 200
    assert b"New task" in response.data


def test_quick_add_rejects_overlong_title(client):
    _register_page(client)
    response = client.post("/tasks/new", data={"title": "x" * 201, "next": "/tasks"})
    assert response.status_code == 302
    page = client.get(response.headers["Location"])
    assert b"Length must be between 1 and 200" in page.data


def test_new_task_rejects_unparseable_due_date(client):
    _register_page(client)
    response = _add_task(client, title="Bad date", due_date="not-a-date")
    assert response.status_code == 200
    assert b"due date could not be read" in response.data


def test_edit_form_prefills_due_date(client):
    _register_page(client)
    _add_task(client, title="Dated", due_date="2027-06-01T09:30")
    task = Task.query.one()
    response = client.get(f"/tasks/{task.id}/edit")
    assert response.status_code == 200
    assert b'value="2027-06-01T09:30"' in response.data


def test_edit_rejects_overlong_description(client):
    _register_page(client)
    _add_task(client, title="Desc")
    task = Task.query.one()
    response = client.post(
        f"/tasks/{task.id}/edit",
        data={
            "title": "Desc",
            "description": "d" * 5001,
            "status": "todo",
            "priority": "low",
            "due_date": "",
        },
    )
    assert response.status_code == 200
    assert b"Longer than maximum length 5000" in response.data
    assert Task.query.one().description is None


def test_edit_requires_title(client):
    _register_page(client)
    _add_task(client, title="Needs title")
    task = Task.query.one()
    response = client.post(
        f"/tasks/{task.id}/edit",
        data={
            "title": "   ",
            "description": "",
            "status": "todo",
            "priority": "low",
            "due_date": "",
        },
    )
    assert response.status_code == 200
    assert b"Title is required." in response.data
    assert Task.query.one().title == "Needs title"


def test_edit_handles_task_vanishing_mid_save(client, monkeypatch):
    _register_page(client)
    _add_task(client, title="Vanishing")
    task = Task.query.one()

    def fake_update(user, task_id, data):
        raise NotFoundError("Task not found.")

    monkeypatch.setattr(task_service, "update_task", fake_update)
    response = client.post(
        f"/tasks/{task.id}/edit",
        data={
            "title": "Vanishing",
            "description": "",
            "status": "todo",
            "priority": "low",
            "due_date": "",
        },
    )
    assert response.status_code == 200
    assert b"Task not found." in response.data


def test_toggle_foreign_task_flashes_error(client):
    _register_page(client)
    _add_task(client, title="Alice's task")
    task_id = Task.query.one().id
    client.post("/logout")

    _register_page(client, username="mallory", email="mallory@example.com")
    client.post(f"/tasks/{task_id}/toggle")
    page = client.get("/tasks")  # consume the error toast
    assert b"Task not found." in page.data
    assert Task.query.filter_by(id=task_id).one().status is Status.TODO


def test_delete_foreign_task_flashes_error(client):
    _register_page(client)
    _add_task(client, title="Alice's task")
    task_id = Task.query.one().id
    client.post("/logout")

    _register_page(client, username="mallory", email="mallory@example.com")
    client.post(f"/tasks/{task_id}/delete")
    page = client.get("/tasks")  # consume the error toast
    assert b"Task not found." in page.data
    assert Task.query.filter_by(id=task_id).one().deleted_at is None


def test_overdue_true_and_false_filters(client):
    _register_page(client)
    _add_task(client, title="Long overdue", due_date="2020-01-01T00:00")
    _add_task(client, title="Far future", due_date="2030-01-01T00:00")
    client.get("/tasks")  # consume the creation toasts before asserting

    only_overdue = client.get("/tasks?overdue=true")
    assert b"Long overdue" in only_overdue.data
    assert b"Far future" not in only_overdue.data

    not_overdue = client.get("/tasks?overdue=false")
    assert b"Far future" in not_overdue.data
    assert b"Long overdue" not in not_overdue.data


def test_non_default_sort_is_preserved_in_links(client):
    _register_page(client)
    _add_task(client, title="Sorted task")
    response = client.get("/tasks?sort=due_date")
    assert response.status_code == 200
    assert b"sort=due_date" in response.data


def test_pagination_links_include_ellipsis_for_many_pages(client):
    _register_page(client)
    user = User.query.filter_by(username=PAGE_USER["username"]).one()
    db.session.add_all([Task(user_id=user.id, title=f"Bulk {i:02d}") for i in range(55)])
    db.session.commit()

    response = client.get("/tasks")
    assert response.status_code == 200
    assert b"page=2" in response.data
    assert b"page=6" in response.data
    assert "…" in response.data.decode()
