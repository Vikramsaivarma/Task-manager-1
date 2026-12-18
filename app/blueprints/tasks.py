"""Task CRUD endpoints. All routes require authentication."""

from flask import Blueprint, g, jsonify, request

from app.exceptions import BadRequestError
from app.models import Priority, Status
from app.schemas.task import (
    SORT_CHOICES,
    TaskCreateSchema,
    TaskReadSchema,
    TaskUpdateSchema,
)
from app.security import login_required
from app.services import task_service

tasks_bp = Blueprint("tasks", __name__, url_prefix="/api/v1/tasks")


def _json_body() -> dict:
    """Parsed JSON object body; missing/invalid JSON becomes {} for schema errors."""
    data = request.get_json(silent=True)
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise BadRequestError("Request body must be a JSON object.")
    return data


def _parse_list_params() -> dict:
    """Parse and validate query-string parameters for the list endpoint."""
    args = request.args
    params: dict = {}

    for name, default in (("page", 1), ("per_page", task_service.DEFAULT_PAGE_SIZE)):
        raw = args.get(name)
        if raw is None:
            params[name] = default
            continue
        try:
            params[name] = int(raw)
        except ValueError as exc:
            raise BadRequestError(f"{name} must be an integer.", details={"param": name}) from exc

    if params["page"] < 1:
        raise BadRequestError("page must be >= 1.", details={"param": "page"})
    if not 1 <= params["per_page"] <= task_service.MAX_PAGE_SIZE:
        raise BadRequestError(
            f"per_page must be between 1 and {task_service.MAX_PAGE_SIZE}.",
            details={"param": "per_page"},
        )

    if (raw := args.get("status")) is not None:
        try:
            params["status"] = Status(raw)
        except ValueError as exc:
            raise BadRequestError(
                f"Invalid status '{raw}'.",
                details={"param": "status", "allowed": [s.value for s in Status]},
            ) from exc

    if (raw := args.get("priority")) is not None:
        try:
            params["priority"] = Priority(raw)
        except ValueError as exc:
            raise BadRequestError(
                f"Invalid priority '{raw}'.",
                details={"param": "priority", "allowed": [p.value for p in Priority]},
            ) from exc

    if (raw := args.get("overdue")) is not None:
        if raw not in ("true", "false"):
            raise BadRequestError(
                "overdue must be 'true' or 'false'.", details={"param": "overdue"}
            )
        params["overdue"] = raw == "true"

    if (raw := args.get("sort")) is not None:
        if raw not in SORT_CHOICES:
            raise BadRequestError(
                f"Invalid sort '{raw}'.",
                details={"param": "sort", "allowed": list(SORT_CHOICES)},
            )
        params["sort"] = raw

    return params


@tasks_bp.get("")
@login_required
def list_tasks():
    """List the current user's tasks with filters, sorting and pagination.
    ---
    tags: [Tasks]
    security:
      - Bearer: []
    parameters:
      - name: page
        in: query
        type: integer
        default: 1
        minimum: 1
      - name: per_page
        in: query
        type: integer
        default: 20
        minimum: 1
        maximum: 100
      - name: status
        in: query
        type: string
        enum: [todo, in_progress, done]
      - name: priority
        in: query
        type: string
        enum: [low, medium, high, urgent]
      - name: overdue
        in: query
        type: boolean
        description: Only overdue (true) or only not-overdue (false) tasks
      - name: sort
        in: query
        type: string
        default: -created_at
        enum: [created_at, -created_at, updated_at, -updated_at, due_date, -due_date, priority, -priority]
    responses:
      200:
        description: One page of tasks (null due dates sort last)
        schema: {$ref: '#/definitions/TaskList'}
      400:
        description: Invalid query parameter
        schema: {$ref: '#/definitions/Error'}
      401:
        description: Missing or invalid token
        schema: {$ref: '#/definitions/Error'}
    """
    pagination = task_service.list_tasks(g.current_user, **_parse_list_params())
    return jsonify(
        {
            "items": TaskReadSchema().dump(pagination.items, many=True),
            "page": pagination.page,
            "per_page": pagination.per_page,
            "total": pagination.total,
            "pages": pagination.pages,
        }
    ), 200


@tasks_bp.post("")
@login_required
def create_task():
    """Create a task owned by the current user.
    ---
    tags: [Tasks]
    security:
      - Bearer: []
    parameters:
      - in: body
        name: body
        required: true
        schema:
          type: object
          required: [title]
          properties:
            title: {type: string, minLength: 1, maxLength: 200, example: Write tests}
            description: {type: string, maxLength: 5000, nullable: true}
            status: {type: string, enum: [todo, in_progress, done], default: todo}
            priority: {type: string, enum: [low, medium, high, urgent], default: medium}
            due_date:
              type: string
              format: date-time
              nullable: true
              example: 2027-03-01T10:30:00Z
    responses:
      201:
        description: Task created
        schema: {$ref: '#/definitions/Task'}
      401:
        description: Missing or invalid token
        schema: {$ref: '#/definitions/Error'}
      422:
        description: Validation failed
        schema: {$ref: '#/definitions/Error'}
    """
    data = TaskCreateSchema().load(_json_body())
    task = task_service.create_task(g.current_user, data)
    return jsonify(TaskReadSchema().dump(task)), 201


@tasks_bp.get("/<int:task_id>")
@login_required
def get_task(task_id: int):
    """Fetch a single task. 404 for missing or foreign tasks.
    ---
    tags: [Tasks]
    security:
      - Bearer: []
    parameters:
      - name: task_id
        in: path
        type: integer
        required: true
    responses:
      200:
        description: The task
        schema: {$ref: '#/definitions/Task'}
      401:
        description: Missing or invalid token
        schema: {$ref: '#/definitions/Error'}
      404:
        description: Task not found (or owned by another user)
        schema: {$ref: '#/definitions/Error'}
    """
    task = task_service.get_task_or_404(g.current_user, task_id)
    return jsonify(TaskReadSchema().dump(task)), 200


@tasks_bp.patch("/<int:task_id>")
@login_required
def update_task(task_id: int):
    """Partially update a task: only the fields sent are changed.
    ---
    tags: [Tasks]
    security:
      - Bearer: []
    parameters:
      - name: task_id
        in: path
        type: integer
        required: true
      - in: body
        name: body
        required: true
        schema:
          type: object
          properties:
            title: {type: string, minLength: 1, maxLength: 200}
            description: {type: string, maxLength: 5000, nullable: true}
            status: {type: string, enum: [todo, in_progress, done]}
            priority: {type: string, enum: [low, medium, high, urgent]}
            due_date: {type: string, format: date-time, nullable: true}
    responses:
      200:
        description: Updated task
        schema: {$ref: '#/definitions/Task'}
      401:
        description: Missing or invalid token
        schema: {$ref: '#/definitions/Error'}
      404:
        description: Task not found (or owned by another user)
        schema: {$ref: '#/definitions/Error'}
      422:
        description: Validation failed (including unknown fields)
        schema: {$ref: '#/definitions/Error'}
    """
    data = TaskUpdateSchema().load(_json_body())
    task = task_service.update_task(g.current_user, task_id, data)
    return jsonify(TaskReadSchema().dump(task)), 200


@tasks_bp.delete("/<int:task_id>")
@login_required
def delete_task(task_id: int):
    """Soft-delete a task. The row is kept but disappears from all listings.
    ---
    tags: [Tasks]
    security:
      - Bearer: []
    parameters:
      - name: task_id
        in: path
        type: integer
        required: true
    responses:
      204:
        description: Task deleted
      401:
        description: Missing or invalid token
        schema: {$ref: '#/definitions/Error'}
      404:
        description: Task not found (or owned by another user)
        schema: {$ref: '#/definitions/Error'}
    """
    task_service.delete_task(g.current_user, task_id)
    return "", 204
