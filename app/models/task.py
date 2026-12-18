"""Task model."""

from __future__ import annotations

import enum
from datetime import UTC, datetime

from app.extensions import db


class Status(enum.Enum):
    TODO = "todo"
    IN_PROGRESS = "in_progress"
    DONE = "done"


class Priority(enum.Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    URGENT = "urgent"


def _enum_values(enum_cls: type[enum.Enum]) -> list[str]:
    return [member.value for member in enum_cls]


class Task(db.Model):
    """A single task owned by a user. Soft-deleted via `deleted_at`."""

    __tablename__ = "tasks"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=True)
    status = db.Column(
        db.Enum(Status, values_callable=_enum_values, native_enum=False, length=20),
        nullable=False,
        default=Status.TODO,
    )
    priority = db.Column(
        db.Enum(Priority, values_callable=_enum_values, native_enum=False, length=20),
        nullable=False,
        default=Priority.MEDIUM,
    )
    due_date = db.Column(db.DateTime(timezone=True), nullable=True)
    created_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
    updated_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )
    deleted_at = db.Column(db.DateTime(timezone=True), nullable=True, index=True)

    owner = db.relationship("User", back_populates="tasks")

    @property
    def is_overdue(self) -> bool:
        """Derived, never stored: past due and not finished."""
        if self.deleted_at is not None or self.due_date is None:
            return False
        if self.status is Status.DONE:
            return False
        due = self.due_date
        if due.tzinfo is None:  # SQLite drops timezone info on storage
            due = due.replace(tzinfo=UTC)
        return due < datetime.now(UTC)

    @property
    def is_deleted(self) -> bool:
        return self.deleted_at is not None

    def __repr__(self) -> str:
        return f"<Task {self.id} {self.title!r}>"
