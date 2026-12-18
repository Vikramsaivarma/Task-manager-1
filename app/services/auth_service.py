"""Authentication business logic."""

from __future__ import annotations

from functools import lru_cache

from flask import current_app
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from app.exceptions import ConflictError, InvalidTokenError
from app.extensions import db
from app.models import User
from app.models.user import password_hash_method
from app.services import token_service


@lru_cache(maxsize=4)
def _dummy_hash(method: str) -> str:
    return generate_password_hash("timing-equalizer", method=method)


def _dummy_password_hash() -> str:
    """A real-format hash checked when the email is unknown (timing equalizer)."""
    return _dummy_hash(password_hash_method())


def register_user(data: dict) -> User:
    """Create a new user, enforcing unique username and email."""
    email = data["email"].strip().lower()
    username = data["username"].strip()

    if User.query.filter_by(email=email).first() is not None:
        raise ConflictError("Email is already registered.", details={"field": "email"})
    if User.query.filter_by(username=username).first() is not None:
        raise ConflictError("Username is already taken.", details={"field": "username"})

    user = User(username=username, email=email)
    user.set_password(data["password"])
    db.session.add(user)
    try:
        db.session.commit()
    except IntegrityError as exc:
        # Concurrent registrations can both pass the checks above; the unique
        # constraints decide the winner and the loser still gets a clean 409.
        db.session.rollback()
        raise ConflictError("Email or username is already registered.") from exc
    return user


def authenticate(email: str, password: str) -> User | None:
    """Return the user if credentials match, otherwise None.

    The hash is always verified (against a dummy hash when the email is unknown)
    so response timing does not reveal whether an account is registered.
    """
    user = User.query.filter_by(email=email.strip().lower()).first()
    password_hash = user.password_hash if user is not None else _dummy_password_hash()
    valid = check_password_hash(password_hash, password)
    if user is None or not valid:
        return None
    return user


def issue_tokens(user: User) -> dict:
    """Mint a fresh access + refresh token pair for the user."""
    return {
        "access_token": token_service.create_access_token(user.id),
        "refresh_token": token_service.create_refresh_token(user.id),
        "token_type": "Bearer",
        "expires_in": int(current_app.config["JWT_ACCESS_TOKEN_LIFETIME"].total_seconds()),
    }


def refresh_access_token(refresh_token: str) -> dict:
    """Validate a refresh token and mint a new access token."""
    payload = token_service.decode_token(refresh_token, token_service.TOKEN_TYPE_REFRESH)
    user = db.session.get(User, int(payload["sub"]))
    if user is None:
        raise InvalidTokenError("Token subject no longer exists.")
    return {
        "access_token": token_service.create_access_token(user.id),
        "token_type": "Bearer",
        "expires_in": int(current_app.config["JWT_ACCESS_TOKEN_LIFETIME"].total_seconds()),
    }
