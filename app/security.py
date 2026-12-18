"""Authentication decorators for protected routes."""

from __future__ import annotations

from functools import wraps

from flask import g, request

from app.exceptions import InvalidTokenError
from app.extensions import db
from app.models import User
from app.services import token_service


def _extract_bearer_token() -> str:
    header = request.headers.get("Authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise InvalidTokenError("Missing bearer token in the Authorization header.")
    return token.strip()


def login_required(view):
    """Require a valid access token; stash the current user on g.current_user."""

    @wraps(view)
    def wrapper(*args, **kwargs):
        payload = token_service.decode_token(
            _extract_bearer_token(), token_service.TOKEN_TYPE_ACCESS
        )
        user = db.session.get(User, int(payload["sub"]))
        if user is None:
            raise InvalidTokenError("Token subject no longer exists.")
        g.current_user = user
        return view(*args, **kwargs)

    return wrapper
