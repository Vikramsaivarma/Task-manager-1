"""Validation schemas for authentication requests."""

from marshmallow import Schema, fields, validate


class RegisterSchema(Schema):
    """POST /api/v1/auth/register payload."""

    username = fields.String(
        required=True,
        validate=validate.Length(min=3, max=80),
        error_messages={"required": "Username is required."},
    )
    email = fields.Email(
        required=True,
        validate=validate.Length(max=255),
        error_messages={"required": "Email is required."},
    )
    password = fields.String(
        required=True,
        load_only=True,
        validate=validate.Length(min=8, max=128),
        error_messages={"required": "Password is required."},
    )


class LoginSchema(Schema):
    """POST /api/v1/auth/login payload."""

    email = fields.Email(required=True, error_messages={"required": "Email is required."})
    password = fields.String(
        required=True, load_only=True, error_messages={"required": "Password is required."}
    )


class RefreshSchema(Schema):
    """POST /api/v1/auth/refresh payload."""

    refresh_token = fields.String(
        required=True, error_messages={"required": "Refresh token is required."}
    )
