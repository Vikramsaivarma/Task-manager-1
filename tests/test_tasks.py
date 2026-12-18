"""Tests for task CRUD, ownership, filters, sorting, pagination, overdue."""

from datetime import UTC, datetime, timedelta

BASE = "/api/v1/tasks"


def create_task(client, headers, **overrides):
    payload = {"title": "Default title"}
    payload.update(overrides)
    return client.post(BASE, json=payload, headers=headers)


# --- create -----------------------------------------------------------------


def test_create_returns_201_with_defaults(client, auth_headers):
    response = create_task(client, auth_headers, title="My task")
    assert response.status_code == 201
    body = response.get_json()
    assert body["title"] == "My task"
    assert body["status"] == "todo"
    assert body["priority"] == "medium"
    assert body["due_date"] is None
    assert body["is_overdue"] is False
    assert body["id"] > 0


def test_create_with_all_fields(client, auth_headers):
    due = "2027-03-01T10:30:00Z"
    response = create_task(
        client,
        auth_headers,
        title="Full",
        description="details",
        status="in_progress",
        priority="urgent",
        due_date=due,
    )
    assert response.status_code == 201
    body = response.get_json()
    assert body["description"] == "details"
    assert body["status"] == "in_progress"
    assert body["priority"] == "urgent"
    assert body["due_date"] == "2027-03-01T10:30:00Z"


def test_create_requires_title(client, auth_headers):
    response = client.post(BASE, json={}, headers=auth_headers)
    assert response.status_code == 422
    assert "title" in response.get_json()["error"]["details"]


def test_create_invalid_status_returns_422(client, auth_headers):
    response = create_task(client, auth_headers, status="finished")
    assert response.status_code == 422
    assert "status" in response.get_json()["error"]["details"]


def test_create_invalid_priority_returns_422(client, auth_headers):
    response = create_task(client, auth_headers, priority="asap")
    assert response.status_code == 422
    assert "priority" in response.get_json()["error"]["details"]


def test_create_invalid_due_date_returns_422(client, auth_headers):
    response = create_task(client, auth_headers, due_date="not-a-date")
    assert response.status_code == 422
    assert "due_date" in response.get_json()["error"]["details"]


def test_create_requires_auth(client):
    response = client.post(BASE, json={"title": "x"})
    assert response.status_code == 401


# --- get --------------------------------------------------------------------


def test_get_own_task(client, auth_headers):
    task_id = create_task(client, auth_headers, title="Mine").get_json()["id"]
    response = client.get(f"{BASE}/{task_id}", headers=auth_headers)
    assert response.status_code == 200
    assert response.get_json()["title"] == "Mine"


def test_get_other_users_task_returns_404(client, auth_headers, other_auth_headers):
    task_id = create_task(client, auth_headers, title="Secret").get_json()["id"]
    response = client.get(f"{BASE}/{task_id}", headers=other_auth_headers)
    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "not_found"


def test_get_missing_task_returns_404(client, auth_headers):
    response = client.get(f"{BASE}/999999", headers=auth_headers)
    assert response.status_code == 404


# --- patch ------------------------------------------------------------------


def test_patch_partial_update(client, auth_headers):
    task_id = create_task(client, auth_headers, title="Old").get_json()["id"]
    response = client.patch(
        f"{BASE}/{task_id}", json={"title": "New", "status": "done"}, headers=auth_headers
    )
    assert response.status_code == 200
    body = response.get_json()
    assert body["title"] == "New"
    assert body["status"] == "done"
    assert body["priority"] == "medium"  # untouched


def test_patch_allows_null_due_date(client, auth_headers):
    task_id = create_task(client, auth_headers, due_date="2027-01-01T00:00:00Z").get_json()["id"]
    response = client.patch(f"{BASE}/{task_id}", json={"due_date": None}, headers=auth_headers)
    assert response.status_code == 200
    assert response.get_json()["due_date"] is None


def test_patch_rejects_unknown_field(client, auth_headers):
    task_id = create_task(client, auth_headers).get_json()["id"]
    response = client.patch(f"{BASE}/{task_id}", json={"titel": "typo"}, headers=auth_headers)
    assert response.status_code == 422


def test_patch_invalid_value_returns_422(client, auth_headers):
    task_id = create_task(client, auth_headers).get_json()["id"]
    response = client.patch(f"{BASE}/{task_id}", json={"priority": "mega"}, headers=auth_headers)
    assert response.status_code == 422


def test_patch_other_users_task_returns_404(client, auth_headers, other_auth_headers):
    task_id = create_task(client, auth_headers).get_json()["id"]
    response = client.patch(
        f"{BASE}/{task_id}", json={"title": "Hacked"}, headers=other_auth_headers
    )
    assert response.status_code == 404


# --- delete -----------------------------------------------------------------


def test_delete_returns_204_and_hides_task(client, auth_headers):
    task_id = create_task(client, auth_headers, title="Bye").get_json()["id"]
    response = client.delete(f"{BASE}/{task_id}", headers=auth_headers)
    assert response.status_code == 204
    assert response.data == b""

    assert client.get(f"{BASE}/{task_id}", headers=auth_headers).status_code == 404
    listing = client.get(BASE, headers=auth_headers).get_json()
    assert listing["total"] == 0


def test_delete_other_users_task_returns_404(client, auth_headers, other_auth_headers):
    task_id = create_task(client, auth_headers).get_json()["id"]
    response = client.delete(f"{BASE}/{task_id}", headers=other_auth_headers)
    assert response.status_code == 404
    # the task still exists for its owner
    assert client.get(f"{BASE}/{task_id}", headers=auth_headers).status_code == 200


# --- list & ownership -------------------------------------------------------


def test_list_shows_only_own_tasks(client, auth_headers, other_auth_headers):
    create_task(client, auth_headers, title="Alice task")
    create_task(client, other_auth_headers, title="Bob task")

    alice_list = client.get(BASE, headers=auth_headers).get_json()
    bob_list = client.get(BASE, headers=other_auth_headers).get_json()

    assert alice_list["total"] == 1
    assert alice_list["items"][0]["title"] == "Alice task"
    assert bob_list["total"] == 1
    assert bob_list["items"][0]["title"] == "Bob task"


def test_list_requires_auth(client):
    assert client.get(BASE).status_code == 401


def test_list_pagination(client, auth_headers):
    for i in range(25):
        create_task(client, auth_headers, title=f"Task {i:02d}")

    page1 = client.get(f"{BASE}?page=1&per_page=10", headers=auth_headers).get_json()
    assert page1["total"] == 25
    assert page1["pages"] == 3
    assert page1["page"] == 1
    assert page1["per_page"] == 10
    assert len(page1["items"]) == 10

    page3 = client.get(f"{BASE}?page=3&per_page=10", headers=auth_headers).get_json()
    assert len(page3["items"]) == 5


def test_list_default_page_size_is_20(client, auth_headers):
    for i in range(25):
        create_task(client, auth_headers, title=f"T{i}")
    body = client.get(BASE, headers=auth_headers).get_json()
    assert body["per_page"] == 20
    assert len(body["items"]) == 20


def test_list_filter_by_status(client, auth_headers):
    create_task(client, auth_headers, title="A", status="todo")
    create_task(client, auth_headers, title="B", status="done")
    body = client.get(f"{BASE}?status=todo", headers=auth_headers).get_json()
    assert body["total"] == 1
    assert body["items"][0]["title"] == "A"


def test_list_filter_by_priority(client, auth_headers):
    create_task(client, auth_headers, title="A", priority="urgent")
    create_task(client, auth_headers, title="B", priority="low")
    body = client.get(f"{BASE}?priority=urgent", headers=auth_headers).get_json()
    assert body["total"] == 1
    assert body["items"][0]["priority"] == "urgent"


def test_list_sort_by_due_date_asc_nulls_last(client, auth_headers):
    create_task(client, auth_headers, title="no due")
    create_task(client, auth_headers, title="later", due_date="2027-06-01T00:00:00Z")
    create_task(client, auth_headers, title="sooner", due_date="2027-01-01T00:00:00Z")

    body = client.get(f"{BASE}?sort=due_date", headers=auth_headers).get_json()
    titles = [t["title"] for t in body["items"]]
    assert titles == ["sooner", "later", "no due"]


def test_list_sort_by_priority_urgent_first(client, auth_headers):
    create_task(client, auth_headers, title="low", priority="low")
    create_task(client, auth_headers, title="urgent", priority="urgent")
    create_task(client, auth_headers, title="medium", priority="medium")

    body = client.get(f"{BASE}?sort=priority", headers=auth_headers).get_json()
    assert [t["title"] for t in body["items"]] == ["urgent", "medium", "low"]

    body = client.get(f"{BASE}?sort=-priority", headers=auth_headers).get_json()
    assert [t["title"] for t in body["items"]] == ["low", "medium", "urgent"]


def test_list_invalid_params_return_400(client, auth_headers):
    for query in (
        "page=0",
        "per_page=999",
        "status=nope",
        "priority=nope",
        "overdue=maybe",
        "sort=weight",
        "page=abc",
    ):
        response = client.get(f"{BASE}?{query}", headers=auth_headers)
        assert response.status_code == 400, query
        assert response.get_json()["error"]["code"] == "bad_request"


# --- overdue ----------------------------------------------------------------


def _add_task_with_due(client, headers, days_from_now, status="todo", title="due task"):
    due = datetime.now(UTC) + timedelta(days=days_from_now)
    return create_task(client, headers, title=title, due_date=due.isoformat(), status=status)


def test_overdue_flag_is_derived(client, auth_headers):
    past = _add_task_with_due(client, auth_headers, -1)
    future = _add_task_with_due(client, auth_headers, 1, title="future")
    done = _add_task_with_due(client, auth_headers, -1, status="done", title="done late")

    assert past.get_json()["is_overdue"] is True
    assert future.get_json()["is_overdue"] is False
    assert done.get_json()["is_overdue"] is False


def test_overdue_filter_lists_only_overdue(client, auth_headers):
    _add_task_with_due(client, auth_headers, -2, title="late1")
    _add_task_with_due(client, auth_headers, -1, title="late2")
    _add_task_with_due(client, auth_headers, 3, title="ok")
    _add_task_with_due(client, auth_headers, -1, status="done", title="finished")
    create_task(client, auth_headers, title="no due date")

    body = client.get(f"{BASE}?overdue=true", headers=auth_headers).get_json()
    assert body["total"] == 2
    assert {t["title"] for t in body["items"]} == {"late1", "late2"}

    not_overdue = client.get(f"{BASE}?overdue=false", headers=auth_headers).get_json()
    assert not_overdue["total"] == 3


def test_overdue_combined_with_status_filter(client, auth_headers):
    _add_task_with_due(client, auth_headers, -1, status="todo", title="late todo")
    _add_task_with_due(client, auth_headers, -1, status="in_progress", title="late wip")

    body = client.get(f"{BASE}?overdue=true&status=in_progress", headers=auth_headers).get_json()
    assert body["total"] == 1
    assert body["items"][0]["title"] == "late wip"
