"""Custom Marshmallow fields shared by schemas."""

from datetime import UTC

from marshmallow import fields


class UTCDateTime(fields.DateTime):
    """ISO 8601 datetime.

    Input: naive values are treated as UTC, aware values are converted to UTC.
    Output: always UTC with a trailing 'Z'.
    """

    def _deserialize(self, value, attr, data, **kwargs):
        dt = super()._deserialize(value, attr, data, **kwargs)
        if dt.tzinfo is None:
            return dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC)

    def _serialize(self, value, attr, obj, **kwargs):
        if value is None:
            return None
        # SQLite stores UTC without an offset; normalize before formatting.
        value = value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
        return value.isoformat().replace("+00:00", "Z")
