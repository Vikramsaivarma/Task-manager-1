"""Serialization schema for users."""

from marshmallow import Schema, fields


class UserSchema(Schema):
    """Public representation of a user. Passwords are never exposed."""

    id = fields.Integer(dump_only=True)
    username = fields.String(dump_only=True)
    email = fields.String(dump_only=True)
    created_at = fields.DateTime(dump_only=True)
