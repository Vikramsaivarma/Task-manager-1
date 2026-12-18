"""Health check endpoint."""

from flask import Blueprint, jsonify

health_bp = Blueprint("health", __name__, url_prefix="/api/v1")


@health_bp.get("/health")
def health():
    """Liveness probe: confirms the API is running.
    ---
    tags: [Health]
    responses:
      200:
        description: Service is up
        schema:
          type: object
          properties:
            status: {type: string, example: ok}
    """
    return jsonify({"status": "ok"}), 200
