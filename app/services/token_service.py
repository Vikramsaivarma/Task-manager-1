"""JWT creation and verification (access + refresh tokens)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import jwt
from flask import current_app

from app.exceptions import InvalidTokenError

ALGORITHM = "HS256"
TOKEN_TYPE_ACCESS = "access"
TOKEN_TYPE_REFRESH = "refresh"


def _encode(payload: dict, lifetime: timedelta) -> str:
    now = datetime.now(UTC)
    body = {**payload, "iat": now, "exp": now + lifetime, "type": payload["type"]}
    return jwt.encode(body, current_app.config["JWT_SECRET_KEY"], algorithm=ALGORITHM)


def create_access_token(user_id: int) -> str:
    return _encode(
        {"sub": str(user_id), "type": TOKEN_TYPE_ACCESS},
        current_app.config["JWT_ACCESS_TOKEN_LIFETIME"],
    )


def create_refresh_token(user_id: int) -> str:
    return _encode(
        {"sub": str(user_id), "type": TOKEN_TYPE_REFRESH},
        current_app.config["JWT_REFRESH_TOKEN_LIFETIME"],
    )


def decode_token(token: str, expected_type: str) -> dict:
    """Decode and verify a token, raising InvalidTokenError on any problem."""
    try:
        payload = jwt.decode(
            token,
            current_app.config["JWT_SECRET_KEY"],
            algorithms=[ALGORITHM],
            options={"require": ["exp", "iat", "sub", "type"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise InvalidTokenError("Token has expired.") from exc
    except jwt.PyJWTError as exc:
        raise InvalidTokenError("Token is invalid.") from exc

    if payload.get("type") != expected_type:
        raise InvalidTokenError("Token has the wrong type.")
    return payload
