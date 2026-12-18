"""User model."""

from __future__ import annotations

from datetime import UTC, datetime

from flask import current_app, has_app_context
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db

DEFAULT_PASSWORD_HASH_METHOD = "pbkdf2:sha256"


def password_hash_method() -> str:
    """Hasher method from config; tests lower the work factor for speed."""
    if has_app_context():
        return current_app.config.get("PASSWORD_HASH_METHOD", DEFAULT_PASSWORD_HASH_METHOD)
    return DEFAULT_PASSWORD_HASH_METHOD


class User(db.Model):
    """A registered API user. Owns tasks."""

    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False, index=True)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    created_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
    updated_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )

    # Default lazy loading: a User is fetched on every authenticated request,
    # so eager-loading their tasks here would add a query to each one.
    tasks = db.relationship("Task", back_populates="owner")

    def set_password(self, raw_password: str) -> None:
        """Hash a password with a strong, salted algorithm. Never store plain text."""
        self.password_hash = generate_password_hash(raw_password, method=password_hash_method())

    def check_password(self, raw_password: str) -> bool:
        return check_password_hash(self.password_hash, raw_password)

    def __repr__(self) -> str:
        return f"<User {self.username}>"
