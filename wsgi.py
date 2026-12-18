"""WSGI entrypoint for deployment platforms (e.g. Vercel) and `flask --app wsgi`.

Vercel's Flask preset looks for a module-level ``app`` callable in files such as
``wsgi.py``. Locally, FLASK_ENV is read from .env (usually development); on a
platform without a .env we default to the hardened production config, which
fails fast with a clear message if secrets or a PostgreSQL DATABASE_URL are
missing.
"""

from __future__ import annotations

import os

from dotenv import load_dotenv

from app import create_app

# Make FLASK_ENV from .env visible before resolving the configuration class.
load_dotenv()

app = create_app(os.environ.get("FLASK_ENV") or "production")


if __name__ == "__main__":
    app.run()
