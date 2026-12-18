"""Task business logic: CRUD, ownership enforcement, filtering, pagination."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import case, or_

from app.exceptions import BadRequestError, NotFoundError
from app.extensions import db
from app.models import Priority, Status, Task, User
from app.schemas.task import SORT_CHOICES

DEFAULT_SORT = "-created_at"
DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100

# Priority ordering for SQL sorts: urgent first when ascending.
_PRIORITY_RANK = {
    Priority.URGENT: 0,
    Priority.HIGH: 1,
    Priority.MEDIUM: 2,
    Priority.LOW: 3,
}


def get_task_or_404(user: User, task_id: int) -> Task:
    """Fetch a task only if it exists, is not soft-deleted, and belongs to user.

    Another user's task id yields the same 404 as a missing id, so task ids
    cannot be probed across accounts.
    """
    task = Task.query.filter_by(id=task_id, user_id=user.id, deleted_at=None).first()
    if task is None:
        raise NotFoundError("Task not found.")
    return task


def create_task(user: User, data: dict) -> Task:
    task = Task(
        user_id=user.id,
        title=data["title"],
        description=data.get("description"),
        status=data.get("status", Status.TODO),
        priority=data.get("priority", Priority.MEDIUM),
        due_date=data.get("due_date"),
    )
    db.session.add(task)
    db.session.commit()
    return task


_UPDATABLE_FIELDS = frozenset({"title", "description", "status", "priority", "due_date"})


def update_task(user: User, task_id: int, data: dict) -> Task:
    """Apply a partial update: only whitelisted fields may reach the row."""
    unknown = sorted(set(data) - _UPDATABLE_FIELDS)
    if unknown:
        raise BadRequestError(
            f"Unknown task field(s): {', '.join(unknown)}.",
            details={"fields": unknown, "allowed": sorted(_UPDATABLE_FIELDS)},
        )
    task = get_task_or_404(user, task_id)
    for field, value in data.items():
        setattr(task, field, value)
    db.session.commit()
    return task


def delete_task(user: User, task_id: int) -> None:
    """Soft delete: stamp deleted_at, keep the row for history."""
    task = get_task_or_404(user, task_id)
    task.deleted_at = datetime.now(UTC)
    db.session.commit()


def list_tasks(
    user: User,
    *,
    status: Status | None = None,
    priority: Priority | None = None,
    overdue: bool | None = None,
    sort: str = DEFAULT_SORT,
    page: int = 1,
    per_page: int = DEFAULT_PAGE_SIZE,
):
    """Return a page of the user's live tasks with filters applied."""
    if sort not in SORT_CHOICES:
        raise BadRequestError(
            f"Invalid sort field '{sort}'.",
            details={"param": "sort", "allowed": list(SORT_CHOICES)},
        )

    query = Task.query.filter(Task.user_id == user.id, Task.deleted_at.is_(None))

    if status is not None:
        query = query.filter(Task.status == status)
    if priority is not None:
        query = query.filter(Task.priority == priority)
    if overdue is not None:
        now = datetime.now(UTC)
        overdue_condition = (
            Task.due_date.is_not(None),
            Task.due_date < now,
            Task.status != Status.DONE,
        )
        if overdue:
            query = query.filter(*overdue_condition)
        else:
            query = query.filter(
                or_(
                    Task.due_date.is_(None),
                    Task.due_date >= now,
                    Task.status == Status.DONE,
                )
            )

    return query.order_by(*_order_by(sort)).paginate(page=page, per_page=per_page, error_out=False)


def stats(user: User) -> dict[str, int]:
    """Dashboard counters over the user's live (never soft-deleted) tasks."""
    live = Task.query.filter(Task.user_id == user.id, Task.deleted_at.is_(None))
    now = datetime.now(UTC)
    return {
        "total": live.count(),
        "todo": live.filter(Task.status == Status.TODO).count(),
        "in_progress": live.filter(Task.status == Status.IN_PROGRESS).count(),
        "done": live.filter(Task.status == Status.DONE).count(),
        "overdue": live.filter(
            Task.due_date.is_not(None),
            Task.due_date < now,
            Task.status != Status.DONE,
        ).count(),
    }


def _order_by(sort: str) -> list:
    descending = sort.startswith("-")
    field = sort[1:] if descending else sort

    if field == "priority":
        rank = case(
            *((Task.priority == p, rank) for p, rank in _PRIORITY_RANK.items()),
            else_=99,
        )
        order = rank.desc() if descending else rank.asc()
        return [order]

    column = getattr(Task, field)
    order = column.desc() if descending else column.asc()

    if field == "due_date":
        # NULL due dates always sort last, in both directions: the null flag
        # must be the primary sort key, since SQLite sorts NULLs first.
        nulls_last = case((Task.due_date.is_(None), 1), else_=0)
        return [nulls_last, order]
    return [order]
