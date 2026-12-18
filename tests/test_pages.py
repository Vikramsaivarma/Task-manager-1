"""Tests for the server-rendered web UI pages."""

from app.models import Status, Task


def _register_page(client, username="webuser", email="web@example.com", password="password123"):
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
# Landing + authentication pages
# --------------------------------------------------------------------------- #


def test_index_redirects_anonymous_to_login(client):
    response = client.get("/")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")


def test_index_redirects_logged_in_user_to_dashboard(client):
    _register_page(client)
    response = client.get("/")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/tasks")


def test_login_page_renders(client):
    response = client.get("/login")
    assert response.status_code == 200
    assert b'name="email"' in response.data
    assert b'name="password"' in response.data


def test_login_with_wrong_password_shows_error(client):
    _register_page(client)
    client.post("/logout")
    response = client.post(
        "/login", data={"email": "web@example.com", "password": "wrong-password"}
    )
    assert response.status_code == 200
    assert b"Invalid email or password" in response.data


def test_login_success_sets_cookies_and_shows_dashboard(client):
    _register_page(client)
    client.post("/logout")
    response = client.post("/login", data={"email": "web@example.com", "password": "password123"})
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/tasks")
    cookies = "".join(response.headers.getlist("Set-Cookie"))
    assert "tm_access_token=" in cookies
    assert "tm_refresh_token=" in cookies
    dashboard = client.get("/tasks")
    assert dashboard.status_code == 200
    assert b"webuser" in dashboard.data


def test_login_preserves_next_param(client):
    _register_page(client)
    client.post("/logout")
    response = client.post(
        "/login?next=/tasks/new",
        data={"email": "web@example.com", "password": "password123"},
    )
    assert response.headers["Location"].endswith("/tasks/new")


def test_login_next_rejects_offsite_target(client):
    _register_page(client)
    client.post("/logout")
    response = client.post(
        "/login?next=//evil.example/phish",
        data={"email": "web@example.com", "password": "password123"},
    )
    location = response.headers["Location"]
    assert "evil" not in location
    assert location.endswith("/tasks")


def test_register_page_renders(client):
    response = client.get("/register")
    assert response.status_code == 200
    assert b'name="confirm"' in response.data


def test_register_success_creates_account_and_logs_in(client):
    response = _register_page(client)
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/tasks")
    dashboard = client.get("/tasks")
    assert b"webuser" in dashboard.data
    assert b"No tasks yet" in dashboard.data


def test_register_password_mismatch_shows_error(client):
    response = client.post(
        "/register",
        data={
            "username": "alice9",
            "email": "alice9@example.com",
            "password": "password123",
            "confirm": "password124",
        },
    )
    assert response.status_code == 200
    assert b"do not match" in response.data
    assert Task.query.count() == 0


def test_register_duplicate_email_shows_conflict(client):
    _register_page(client)
    client.post("/logout")
    response = client.post(
        "/register",
        data={
            "username": "somebodyelse",
            "email": "web@example.com",
            "password": "password123",
            "confirm": "password123",
        },
    )
    assert response.status_code == 200
    assert b"already registered" in response.data


# --------------------------------------------------------------------------- #
# Dashboard
# --------------------------------------------------------------------------- #


def test_dashboard_requires_login(client):
    response = client.get("/tasks")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_dashboard_shows_stats_and_empty_state(client):
    _register_page(client)
    response = client.get("/tasks")
    assert response.status_code == 200
    assert b"Total" in response.data
    assert b"No tasks yet" in response.data


def test_invalid_filters_are_ignored(client):
    _register_page(client)
    response = client.get("/tasks?status=nope&priority=bogus&overdue=maybe&sort=bogus&page=abc")
    assert response.status_code == 200


def test_active_filters_offers_clear_button(client):
    _register_page(client)
    response = client.get("/tasks?status=done")
    assert response.status_code == 200
    assert b"Clear" in response.data
    assert b"No tasks match your filters" in response.data


def test_pagination_links_preserve_filters_and_clamp_page(client):
    _register_page(client)
    for index in range(11):
        client.post(
            "/tasks/new",
            data={"title": f"Task {index}", "status": "todo", "priority": "medium"},
        )

    # Each create POST flashes a banner; a real browser consumes them on the
    # redirect-following GET, so drain once before asserting on page content.
    client.get("/tasks")

    page_one = client.get("/tasks")
    assert b"page=2" in page_one.data
    assert b"Task 0" not in page_one.data

    page_two = client.get("/tasks?page=2")
    assert page_two.status_code == 200
    assert b"Task 0" in page_two.data

    # A bookmark past the end bounces back into range, keeping the filters.
    beyond = client.get("/tasks?status=todo&page=99")
    assert beyond.status_code == 302
    assert "status=todo" in beyond.headers["Location"]
    assert "page=99" not in beyond.headers["Location"]


# --------------------------------------------------------------------------- #
# Task create / edit / toggle / delete
# --------------------------------------------------------------------------- #


def test_create_task_via_form(client):
    _register_page(client)
    response = client.post(
        "/tasks/new",
        data={
            "title": "Buy milk",
            "description": "Semi-skimmed",
            "status": "todo",
            "priority": "high",
            "due_date": "2027-06-01T09:30",
        },
    )
    assert response.status_code == 302
    task = Task.query.one()
    assert task.title == "Buy milk"
    assert task.priority.value == "high"
    page = client.get("/tasks")
    assert b"Buy milk" in page.data
    assert b"Semi-skimmed" in page.data


def test_create_task_validation_error_re_renders_form(client):
    _register_page(client)
    response = client.post("/tasks/new", data={"title": "", "status": "todo", "priority": "medium"})
    assert response.status_code == 200
    assert b"Title is required" in response.data
    assert Task.query.count() == 0


def test_edit_task_prefills_form(client):
    _register_page(client)
    client.post("/tasks/new", data={"title": "Original title", "status": "todo", "priority": "low"})
    task = Task.query.one()
    response = client.get(f"/tasks/{task.id}/edit")
    assert response.status_code == 200
    assert b'value="Original title"' in response.data


def test_edit_task_saves_changes(client):
    _register_page(client)
    client.post("/tasks/new", data={"title": "Before", "status": "todo", "priority": "low"})
    task = Task.query.one()
    response = client.post(
        f"/tasks/{task.id}/edit",
        data={
            "title": "After",
            "description": "updated",
            "status": "done",
            "priority": "urgent",
            "due_date": "",
        },
    )
    assert response.status_code == 302
    task = Task.query.one()
    assert task.title == "After"
    assert task.status is Status.DONE
    assert task.priority.value == "urgent"


def test_edit_foreign_task_returns_404_page(client):
    _register_page(client, username="alice1", email="alice1@example.com")
    client.post("/tasks/new", data={"title": "Alice only", "status": "todo", "priority": "low"})
    task_id = Task.query.one().id
    client.post("/logout")
    _register_page(client, username="bob1", email="bob1@example.com")
    response = client.get(f"/tasks/{task_id}/edit")
    assert response.status_code == 404
    assert b"Task not found" in response.data


def test_toggle_marks_task_done_and_back(client):
    _register_page(client)
    client.post("/tasks/new", data={"title": "Toggle me", "status": "todo", "priority": "medium"})
    task = Task.query.one()
    client.post(f"/tasks/{task.id}/toggle")
    assert Task.query.one().status is Status.DONE
    client.post(f"/tasks/{task.id}/toggle")
    assert Task.query.one().status is Status.TODO


def test_delete_task_removes_it(client):
    _register_page(client)
    client.post("/tasks/new", data={"title": "Temporary", "status": "todo", "priority": "medium"})
    task = Task.query.one()
    response = client.post(f"/tasks/{task.id}/delete")
    assert response.status_code == 302
    # Soft delete: the row stays behind, stamped and hidden from every view.
    assert Task.query.one().deleted_at is not None
    assert Task.query.filter_by(deleted_at=None).count() == 0
    client.get("/tasks")  # consume the "“Temporary” deleted." banner
    page = client.get("/tasks")
    assert b"Temporary" not in page.data
    assert b"No tasks yet" in page.data


# --------------------------------------------------------------------------- #
# Cookies, logout and error pages
# --------------------------------------------------------------------------- #


def test_logout_clears_cookies(client):
    _register_page(client)
    response = client.post("/logout")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")
    assert client.get("/tasks").status_code == 302


def test_stale_access_cookie_falls_back_to_refresh(client):
    client.post(
        "/api/v1/auth/register",
        json={"username": "apuser", "email": "apuser@example.com", "password": "password123"},
    )
    tokens = client.post(
        "/api/v1/auth/login",
        json={"email": "apuser@example.com", "password": "password123"},
    ).get_json()
    client.set_cookie("tm_access_token", "not-a-valid-jwt")
    client.set_cookie("tm_refresh_token", tokens["refresh_token"])

    response = client.get("/tasks")
    assert response.status_code == 200
    assert any("tm_access_token=" in header for header in response.headers.getlist("Set-Cookie"))


def test_broken_auth_cookies_are_cleared(client):
    client.set_cookie("tm_access_token", "junk")
    client.set_cookie("tm_refresh_token", "junk")
    response = client.get("/tasks")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_unknown_page_renders_html_error(client):
    response = client.get("/no-such-page")
    assert response.status_code == 404
    assert response.content_type.startswith("text/html")
    assert b"Page not found" in response.data


def test_api_unknown_route_keeps_json_error(client):
    response = client.get("/api/v1/no-such-endpoint")
    assert response.status_code == 404
    body = response.get_json()["error"]
    assert body["code"] == "not_found"


# --------------------------------------------------------------------------- #
# Quick-add box and kanban board
# --------------------------------------------------------------------------- #


def test_quick_add_creates_task_and_returns_to_dashboard(client):
    _register_page(client)
    response = client.post(
        "/tasks/new",
        data={"title": "Buy oat milk", "next": "/tasks"},
    )
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/tasks")
    assert Task.query.one().title == "Buy oat milk"
    page = client.get("/tasks")  # consume the success toast
    assert b"Buy oat milk" in page.data


def test_quick_add_invalid_title_bounces_back_with_toast(client):
    _register_page(client)
    client.post("/tasks/new", data={"title": "   ", "next": "/tasks"})
    assert Task.query.filter_by(deleted_at=None).count() == 0
    page = client.get("/tasks")  # consume the error toast
    assert b"Title is required" in page.data
    # The full form page still re-renders inline when no ?next is sent.
    response = client.post("/tasks/new", data={"title": "   "})
    assert response.status_code == 200
    assert b"Title is required" in response.data


def test_board_renders_three_columns(client):
    _register_page(client)
    client.post("/tasks/new", data={"title": "Board todo", "status": "todo", "priority": "low"})
    client.post(
        "/tasks/new",
        data={"title": "Board done", "status": "done", "priority": "medium"},
    )
    page = client.get("/tasks/board")
    assert page.status_code == 200
    assert b"Board todo" in page.data
    assert b"Board done" in page.data
    assert b'class="kb-column" data-status="todo"' in page.data
    assert b'data-status="in_progress"' in page.data
    assert b'data-status="done"' in page.data
    assert b"Move Board todo to in progress" in page.data
    # The list/board segmented toggle is present on both views.
    assert b"/tasks/board" in client.get("/tasks").data


def test_move_task_between_columns(client):
    _register_page(client)
    client.post("/tasks/new", data={"title": "Mover", "status": "todo", "priority": "medium"})
    task = Task.query.one()
    response = client.post(
        f"/tasks/{task.id}/move",
        data={"status": "in_progress", "next": "/tasks/board"},
    )
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/tasks/board")
    assert Task.query.one().status is Status.IN_PROGRESS
    page = client.get("/tasks/board")  # consume the success toast
    assert b"moved to in progress" in page.data


def test_move_rejects_unknown_status(client):
    _register_page(client)
    client.post("/tasks/new", data={"title": "Stayer", "status": "todo", "priority": "medium"})
    task = Task.query.one()
    client.post(f"/tasks/{task.id}/move", data={"status": "banana"})
    assert Task.query.one().status is Status.TODO
    page = client.get("/tasks/board")  # consume the error toast
    assert b"Unknown task status" in page.data


def test_move_foreign_task_shows_error(client):
    _register_page(client, username="alice9", email="alice9@example.com")
    client.post("/tasks/new", data={"title": "Alice board", "status": "todo", "priority": "low"})
    task_id = Task.query.one().id
    client.post("/logout")
    _register_page(client, username="bob9", email="bob9@example.com")
    client.post(f"/tasks/{task_id}/move", data={"status": "done", "next": "/tasks/board"})
    assert Task.query.filter_by(id=task_id).one().status is Status.TODO
    page = client.get("/tasks/board")  # consume the error toast
    assert b"Task not found" in page.data


def test_board_requires_login(client):
    response = client.get("/tasks/board")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]
