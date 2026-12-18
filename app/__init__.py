"""Task Manager API application factory."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from dotenv import load_dotenv
from flask import Flask, flash, g, redirect, render_template, request, url_for
from marshmallow import ValidationError
from werkzeug.middleware.proxy_fix import ProxyFix

from app.http import error_response

SWAGGER_CONFIG = {
    "title": "Task Manager API",
    "version": "1.0.0",
    "uiversion": 3,
    "swagger_ui": True,
    "specs_route": "/docs/",
    "static_url_path": "/flasgger_static",
    "headers": [],
    "specs": [
        {
            "endpoint": "apispec_1",
            "route": "/apispec.json",
            "rule_filter": lambda rule: True,  # document every route
            "model_filter": lambda tag: True,
        }
    ],
}

SWAGGER_TEMPLATE = {
    "info": {
        "title": "Task Manager API",
        "description": (
            "Backend REST API for managing personal tasks.\n\n"
            "Authenticate via `POST /api/v1/auth/register` or `/api/v1/auth/login`, "
            "then send the access token as `Authorization: Bearer <token>`."
        ),
        "version": "1.0.0",
    },
    "securityDefinitions": {
        "Bearer": {
            "type": "apiKey",
            "name": "Authorization",
            "in": "header",
            "description": "Access token prefixed with 'Bearer ', e.g. `Bearer eyJ...`",
        }
    },
    "definitions": {
        "Error": {
            "type": "object",
            "properties": {
                "error": {
                    "type": "object",
                    "properties": {
                        "code": {"type": "string", "example": "validation_error"},
                        "message": {"type": "string", "example": "Validation failed."},
                        "details": {"type": "object"},
                    },
                }
            },
        },
        "User": {
            "type": "object",
            "properties": {
                "id": {"type": "integer", "example": 1},
                "username": {"type": "string", "example": "alice"},
                "email": {"type": "string", "format": "email", "example": "alice@example.com"},
                "created_at": {"type": "string", "format": "date-time"},
            },
        },
        "TokenPair": {
            "type": "object",
            "properties": {
                "access_token": {"type": "string"},
                "refresh_token": {"type": "string"},
                "token_type": {"type": "string", "example": "Bearer"},
                "expires_in": {"type": "integer", "example": 900},
            },
        },
        "Task": {
            "type": "object",
            "properties": {
                "id": {"type": "integer", "example": 1},
                "title": {"type": "string", "maxLength": 200, "example": "Write tests"},
                "description": {"type": "string", "nullable": True},
                "status": {"type": "string", "enum": ["todo", "in_progress", "done"]},
                "priority": {"type": "string", "enum": ["low", "medium", "high", "urgent"]},
                "due_date": {
                    "type": "string",
                    "format": "date-time",
                    "nullable": True,
                    "example": "2027-03-01T10:30:00Z",
                },
                "is_overdue": {"type": "boolean"},
                "created_at": {"type": "string", "format": "date-time"},
                "updated_at": {"type": "string", "format": "date-time"},
            },
        },
        "TaskList": {
            "type": "object",
            "properties": {
                "items": {"type": "array", "items": {"$ref": "#/definitions/Task"}},
                "page": {"type": "integer", "example": 1},
                "per_page": {"type": "integer", "example": 20},
                "total": {"type": "integer", "example": 42},
                "pages": {"type": "integer", "example": 3},
            },
        },
    },
}

_ERROR_TITLES = {
    400: "Bad request",
    401: "Authentication required",
    403: "Access denied",
    404: "Page not found",
    405: "Method not allowed",
    409: "Conflict",
    422: "Validation failed",
    429: "Too many attempts",
    500: "Server error",
}


def create_app(config_name: str | None = None) -> Flask:
    """Create and configure the Flask application.

    Configuration, extensions and blueprints are wired here so tests and
    scripts can build isolated app instances.
    """
    # Load .env before reading any environment variables.
    load_dotenv()

    from app.config import get_config
    from app.extensions import db, limiter, migrate

    config_cls = get_config(config_name)
    config_cls.check_required_secrets()

    app = Flask(__name__)
    app.config.from_object(config_cls)
    app.config["SWAGGER"] = SWAGGER_CONFIG

    # Honour LOG_LEVEL (unknown values fall back to INFO).
    log_level = str(app.config.get("LOG_LEVEL", "INFO")).upper()
    app.logger.setLevel(getattr(logging, log_level, logging.INFO))

    if app.config.get("TRUST_PROXY_HEADERS"):
        # Trust one hop of reverse-proxy headers (Vercel edge, nginx, TLS terminator)
        # so request.is_secure (Secure cookies), client IP and host are accurate.
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_port=1)

    # Extensions
    db.init_app(app)
    migrate.init_app(app, db)
    limiter.init_app(app)

    # Register models on the SQLAlchemy metadata (needed by migrations/tests).
    # API documentation (Swagger UI at /docs/, spec at /apispec.json)
    from flasgger import Swagger

    from app import models  # noqa: F401

    Swagger(app, config=SWAGGER_CONFIG, template=SWAGGER_TEMPLATE)

    # Blueprints
    from app.blueprints.auth import auth_bp
    from app.blueprints.health import health_bp
    from app.blueprints.pages import pages_bp
    from app.blueprints.tasks import tasks_bp
    from app.blueprints.users import users_bp

    app.register_blueprint(health_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(users_bp)
    app.register_blueprint(tasks_bp)
    app.register_blueprint(pages_bp)

    _register_template_helpers(app)
    _register_error_handlers(app)

    @app.after_request
    def _security_headers(response):
        # Lightweight hardening headers that are safe for pages, API and docs.
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response

    return app


def _register_template_helpers(app: Flask) -> None:
    """Template filters and globals shared by every rendered page."""

    @app.context_processor
    def _inject_current_user():
        """Templates see the cookie-authenticated user (None outside the web UI)."""
        return {"current_user": g.get("current_user")}

    @app.template_filter("datetime")
    def _fmt_datetime(value):
        """Format any stored datetime as 'Mar 1, 2027 · 10:30 UTC' (naive = UTC)."""
        if not value:
            return ""
        dt = value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
        return f"{dt.strftime('%b')} {dt.day}, {dt.year} · {dt:%H:%M} UTC"

    @app.template_filter("duerel")
    def _fmt_duerel(value):
        """Relative due hint: 'Overdue by 2 days' / 'Due in 3 hours'."""
        if not value:
            return ""
        dt = value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
        seconds = (dt - datetime.now(UTC)).total_seconds()
        minutes = abs(seconds) / 60
        if minutes < 1:
            amount = "less than a minute"
        elif minutes < 60:
            count = int(minutes)
            amount = f"{count} minute" + ("s" if count != 1 else "")
        elif minutes < 60 * 24:
            count = int(minutes / 60)
            amount = f"{count} hour" + ("s" if count != 1 else "")
        else:
            count = int(minutes / (60 * 24))
            amount = f"{count} day" + ("s" if count != 1 else "")
        return f"Overdue by {amount}" if seconds < 0 else f"Due in {amount}"


def _wants_html() -> bool:
    """Browser pages get a friendly HTML error; /api/ keeps the JSON envelope."""
    return not request.path.startswith("/api/")


def _respond(
    message: str,
    status: int,
    *,
    details: dict | None = None,
    code: str = "error",
    title: str | None = None,
):
    """One error path: HTML page for browsers, standard JSON body for API clients."""
    if _wants_html():
        heading = title or _ERROR_TITLES.get(status, "Something went wrong")
        return render_template(
            "errors/error.html", code=status, title=heading, message=message
        ), status
    return error_response(message, status, details=details, code=code)


def _register_error_handlers(app: Flask) -> None:
    """Translate framework/service exceptions into HTML pages or the error body."""
    from flask_limiter import RateLimitExceeded
    from werkzeug.exceptions import HTTPException

    from app.exceptions import ServiceError

    @app.errorhandler(ValidationError)
    def handle_validation_error(exc: ValidationError):
        return _respond("Validation failed.", 422, details=exc.messages, code="validation_error")

    @app.errorhandler(ServiceError)
    def handle_service_error(exc: ServiceError):
        return _respond(exc.message, exc.status_code, details=exc.details, code=exc.code)

    @app.errorhandler(RateLimitExceeded)
    def handle_rate_limit(exc: RateLimitExceeded):
        if _wants_html():
            flash("Too many attempts — please wait a minute before trying again.", "error")
            return redirect(url_for("pages.index"))
        return error_response(
            "Too many requests. Please slow down.", 429, code="rate_limit_exceeded"
        )

    @app.errorhandler(404)
    def handle_not_found(exc):
        return _respond("Resource not found.", 404, code="not_found", title="Page not found")

    @app.errorhandler(405)
    def handle_method_not_allowed(exc):
        return _respond("Method not allowed.", 405, code="method_not_allowed")

    @app.errorhandler(HTTPException)
    def handle_http_exception(exc: HTTPException):
        return _respond(exc.description or "Request failed.", exc.code or 500)

    @app.errorhandler(500)
    def handle_internal_error(exc):
        return _respond("Internal server error.", 500, code="server_error")

    @app.errorhandler(Exception)
    def handle_unexpected_error(exc: Exception):
        app.logger.exception("Unhandled exception")
        return _respond("Internal server error.", 500, code="server_error")


__all__ = ["create_app"]
