"""Tests for the Swagger/OpenAPI documentation."""


def test_swagger_ui_is_served(client):
    response = client.get("/docs/")
    assert response.status_code == 200
    assert b"swagger" in response.data.lower()


def test_api_spec_is_valid_json_with_all_paths(client):
    response = client.get("/apispec.json")
    assert response.status_code == 200
    spec = response.get_json()

    paths = spec["paths"]
    for path in (
        "/api/v1/health",
        "/api/v1/auth/register",
        "/api/v1/auth/login",
        "/api/v1/auth/refresh",
        "/api/v1/me",
        "/api/v1/tasks",
        "/api/v1/tasks/{task_id}",
    ):
        assert path in paths, f"missing path {path}"

    # every endpoint is documented
    assert set(paths["/api/v1/tasks"]) == {"get", "post"}
    assert set(paths["/api/v1/tasks/{task_id}"]) == {"get", "patch", "delete"}

    # shared schemas exist and are referenced
    assert {"Error", "User", "TokenPair", "Task", "TaskList"} <= set(spec["definitions"])
    assert "Bearer" in spec["securityDefinitions"]


def test_spec_marks_protected_endpoints_as_secured(client):
    spec = client.get("/apispec.json").get_json()
    secured = spec["paths"]["/api/v1/tasks"]["get"].get("security")
    assert secured == [{"Bearer": []}]
    # health is public
    assert "security" not in spec["paths"]["/api/v1/health"]["get"]
