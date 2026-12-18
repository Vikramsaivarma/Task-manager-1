"""Current-user endpoints."""

from flask import Blueprint, g, jsonify

from app.schemas import UserSchema
from app.security import login_required

users_bp = Blueprint("users", __name__, url_prefix="/api/v1")


@users_bp.get("/me")
@login_required
def me():
    """Return the profile of the authenticated user.
    ---
    tags: [Users]
    security:
      - Bearer: []
    responses:
      200:
        description: Current user
        schema: {$ref: '#/definitions/User'}
      401:
        description: Missing, invalid or expired token
        schema: {$ref: '#/definitions/Error'}
    """
    return jsonify(UserSchema().dump(g.current_user)), 200
