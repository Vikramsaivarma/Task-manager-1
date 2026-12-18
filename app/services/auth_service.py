"""Authentication business logic."""

from __future__ import annotations

from flask import current_app

from app.exceptions import ConflictError, InvalidTokenError
from app.extensions import db
from app.models import User
from app.services import token_service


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
    db.session.commit()
    return user


def authenticate(email: str, password: str) -> User | None:
    """Return the user if credentials match, otherwise None."""
    user = User.query.filter_by(email=email.strip().lower()).first()
    if user is None or not user.check_password(password):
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
