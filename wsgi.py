"""WSGI entrypoint for deployment platforms (e.g. Vercel) and `flask --app wsgi`.

Vercel's Flask preset looks for a module-level ``app`` callable in files such as
``wsgi.py``. Locally, FLASK_ENV is read from .env (usually development); on a
platform without a .env we default to the hardened production config, which
fails fast if secrets or a PostgreSQL DATABASE_URL are missing.

If the configuration is invalid, ``app`` is replaced by a tiny WSGI callable that
answers every request with 500 and the configuration error text (variable names
only, never values). That makes a misconfigured deployment self-diagnosing
instead of showing Vercel's opaque FUNCTION_INVOCATION_FAILED.
"""

from __future__ import annotations

import os

from dotenv import load_dotenv

from app import create_app
from app.config import ConfigError

# Make FLASK_ENV from .env visible before resolving the configuration class.
load_dotenv()


def _misconfigured_app(message: str):
    """WSGI app that reports a startup configuration error on every request."""
    body = (
        "Task Manager is not configured correctly:\n"
        f"{message}\n\n"
        "Set the missing/invalid variables in your hosting provider's environment "
        "variables (see README section 4) and redeploy.\n"
    ).encode()

    def application(environ, start_response):
        start_response(
            "500 Internal Server Error",
            [
                ("Content-Type", "text/plain; charset=utf-8"),
                ("Content-Length", str(len(body))),
                ("Cache-Control", "no-store"),
            ],
        )
        return [body]

    return application


try:
    app = create_app(os.environ.get("FLASK_ENV") or "production")
except ConfigError as exc:
    app = _misconfigured_app(str(exc))


if __name__ == "__main__":
    app.run()
