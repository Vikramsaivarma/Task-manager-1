"""Authentication endpoints: register, login, refresh."""

from flask import Blueprint, current_app, jsonify, request

from app.extensions import limiter
from app.http import error_response
from app.schemas import LoginSchema, RegisterSchema, UserSchema
from app.schemas.auth import RefreshSchema
from app.services import auth_service

auth_bp = Blueprint("auth", __name__, url_prefix="/api/v1/auth")


@auth_bp.post("/register")
@limiter.limit(lambda: current_app.config["AUTH_RATE_LIMIT"])
def register():
    """Create a new user account. Returns 201 with the public user.
    ---
    tags: [Auth]
    parameters:
      - in: body
        name: body
        required: true
        schema:
          type: object
          required: [username, email, password]
          properties:
            username: {type: string, minLength: 3, maxLength: 80, example: alice}
            email: {type: string, format: email, example: alice@example.com}
            password: {type: string, minLength: 8, example: strong-password-1}
    responses:
      201:
        description: Account created
        schema: {$ref: '#/definitions/User'}
      409:
        description: Email or username already taken
        schema: {$ref: '#/definitions/Error'}
      422:
        description: Validation failed
        schema: {$ref: '#/definitions/Error'}
      429:
        description: Rate limit exceeded
        schema: {$ref: '#/definitions/Error'}
    """
    data = RegisterSchema().load(request.get_json(silent=True) or {})
    user = auth_service.register_user(data)
    return jsonify(UserSchema().dump(user)), 201


@auth_bp.post("/login")
@limiter.limit(lambda: current_app.config["AUTH_RATE_LIMIT"])
def login():
    """Exchange email + password for an access/refresh token pair.
    ---
    tags: [Auth]
    parameters:
      - in: body
        name: body
        required: true
        schema:
          type: object
          required: [email, password]
          properties:
            email: {type: string, format: email, example: alice@example.com}
            password: {type: string, example: strong-password-1}
    responses:
      200:
        description: Token pair issued
        schema: {$ref: '#/definitions/TokenPair'}
      401:
        description: Invalid email or password
        schema: {$ref: '#/definitions/Error'}
      422:
        description: Validation failed
        schema: {$ref: '#/definitions/Error'}
      429:
        description: Rate limit exceeded
        schema: {$ref: '#/definitions/Error'}
    """
    data = LoginSchema().load(request.get_json(silent=True) or {})
    user = auth_service.authenticate(data["email"], data["password"])
    if user is None:
        return error_response("Invalid email or password.", 401, code="invalid_credentials")
    return auth_service.issue_tokens(user), 200


@auth_bp.post("/refresh")
def refresh():
    """Exchange a refresh token for a new access token.
    ---
    tags: [Auth]
    parameters:
      - in: body
        name: body
        required: true
        schema:
          type: object
          required: [refresh_token]
          properties:
            refresh_token: {type: string}
    responses:
      200:
        description: New access token
        schema:
          type: object
          properties:
            access_token: {type: string}
            token_type: {type: string, example: Bearer}
            expires_in: {type: integer, example: 900}
      401:
        description: Invalid, expired or wrong-type token
        schema: {$ref: '#/definitions/Error'}
      422:
        description: Validation failed
        schema: {$ref: '#/definitions/Error'}
    """
    data = RefreshSchema().load(request.get_json(silent=True) or {})
    tokens = auth_service.refresh_access_token(data["refresh_token"])
    return jsonify(tokens), 200
