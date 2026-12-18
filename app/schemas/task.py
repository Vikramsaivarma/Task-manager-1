"""Validation and serialization schemas for tasks."""

from marshmallow import Schema, fields, validate

from app.models import Priority, Status
from app.schemas.fields import UTCDateTime

_SORT_FIELDS = ("created_at", "updated_at", "due_date", "priority")
SORT_CHOICES = tuple(f for name in _SORT_FIELDS for f in (name, f"-{name}"))


class TaskCreateSchema(Schema):
    """POST /api/v1/tasks payload."""

    title = fields.String(
        required=True,
        validate=validate.Length(min=1, max=200),
        error_messages={"required": "Title is required."},
    )
    description = fields.String(
        allow_none=True, validate=validate.Length(max=5000), load_default=None
    )
    status = fields.Enum(Status, by_value=True, load_default=Status.TODO)
    priority = fields.Enum(Priority, by_value=True, load_default=Priority.MEDIUM)
    due_date = UTCDateTime(allow_none=True, load_default=None)


class TaskUpdateSchema(Schema):
    """PATCH /api/v1/tasks/<id> payload: only present fields are changed.

    Unknown fields are rejected (marshmallow's default) so typos fail loudly.
    """

    title = fields.String(validate=validate.Length(min=1, max=200))
    description = fields.String(allow_none=True, validate=validate.Length(max=5000))
    status = fields.Enum(Status, by_value=True)
    priority = fields.Enum(Priority, by_value=True)
    due_date = UTCDateTime(allow_none=True)


class TaskReadSchema(Schema):
    """Public representation of a task."""

    id = fields.Integer(dump_only=True)
    title = fields.String()
    description = fields.String(allow_none=True)
    status = fields.Enum(Status, by_value=True)
    priority = fields.Enum(Priority, by_value=True)
    due_date = UTCDateTime(allow_none=True)
    is_overdue = fields.Boolean()
    created_at = UTCDateTime()
    updated_at = UTCDateTime()
