"""HTTP response helpers. The single error format used across the API."""

from flask import jsonify


def error_response(
    message: str, status_code: int, details: dict | None = None, code: str = "error"
):
    """Build the standard error body: {"error": {"code", "message", "details"}}."""
    error: dict = {"code": code, "message": message}
    if details:
        error["details"] = details
    return jsonify({"error": error}), status_code
