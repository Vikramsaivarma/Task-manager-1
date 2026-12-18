"""Tests for the User and Task models."""


def test_password_is_hashed_not_stored_plain(app):
    from app.models import User

    user = User(username="alice", email="alice@example.com")
    user.set_password("supersecret123")

    assert "supersecret123" not in user.password_hash
    assert user.check_password("supersecret123") is True
    assert user.check_password("wrong-password") is False


def test_task_defaults_and_soft_delete(app):
    from app.extensions import db
    from app.models import Priority, Status, Task, User

    user = User(username="bob", email="bob@example.com")
    user.set_password("password123")
    db.session.add(user)
    db.session.flush()

    task = Task(user_id=user.id, title="Write tests", due_date=None)
    db.session.add(task)
    db.session.flush()  # column defaults are applied on insert
    db.session.refresh(task)

    assert task.status is Status.TODO
    assert task.priority is Priority.MEDIUM
    assert task.is_deleted is False
    assert task.is_overdue is False

    task.deleted_at = "2026-01-01"  # any truthy value marks soft deletion
    assert task.is_deleted is True


def test_task_is_overdue_only_when_past_due_and_not_done(app):
    from datetime import UTC, datetime, timedelta

    from app.models import Status, Task

    past = datetime.now(UTC) - timedelta(days=1)
    future = datetime.now(UTC) + timedelta(days=1)

    overdue = Task(title="late", due_date=past)
    assert overdue.is_overdue is True

    overdue.status = Status.DONE
    assert overdue.is_overdue is False

    not_due = Task(title="future", due_date=future)
    assert not_due.is_overdue is False

    no_due = Task(title="no due date")
    assert no_due.is_overdue is False
