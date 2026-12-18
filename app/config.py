"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from datetime import timedelta

from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

_TRUTHY = {"1", "true", "yes", "on"}
DEFAULT_DATABASE_URL = "sqlite:///taskmanager.db"


class ConfigError(RuntimeError):
    """Invalid/missing configuration. Messages name variables only, never values."""


def _env_flag(name: str, default: bool = False) -> bool:
    """Read a boolean environment flag; blank/unset falls back to `default`."""
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in _TRUTHY


def _database_url_from_env() -> str:
    """DATABASE_URL normalised for SQLAlchemy + psycopg 3.

    Hosting dashboards (Supabase, Heroku, Render) commonly hand out URIs starting
    with ``postgres://`` or ``postgresql://``; both are rewritten to the
    ``postgresql+psycopg://`` driver this project ships. Blank/unset falls back
    to the development SQLite file; production rejects SQLite explicitly.
    """
    raw = (os.environ.get("DATABASE_URL") or "").strip().strip("\"'")
    if not raw:
        return DEFAULT_DATABASE_URL
    for prefix in ("postgres://", "postgresql://"):
        if raw.startswith(prefix):
            return "postgresql+psycopg://" + raw[len(prefix) :]
    return raw


class BaseConfig:
    """Shared settings for all environments. Secrets come from env vars only."""

    SECRET_KEY = os.environ.get("SECRET_KEY")
    SQLALCHEMY_DATABASE_URI = _database_url_from_env()
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    JWT_SECRET_KEY = os.environ.get("JWT_SECRET_KEY")
    # Werkzeug hasher spec, e.g. "pbkdf2:sha256" or "pbkdf2:sha256:600000".
    PASSWORD_HASH_METHOD = os.environ.get("PASSWORD_HASH_METHOD", "pbkdf2:sha256")
    JWT_ACCESS_TOKEN_LIFETIME = timedelta(
        minutes=int(os.environ.get("JWT_ACCESS_TOKEN_MINUTES", "15"))
    )
    JWT_REFRESH_TOKEN_LIFETIME = timedelta(days=int(os.environ.get("JWT_REFRESH_TOKEN_DAYS", "7")))

    LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO")

    # Trust X-Forwarded-* headers from one reverse-proxy hop (off in dev/tests).
    TRUST_PROXY_HEADERS = _env_flag("TRUST_PROXY_HEADERS", False)

    # Rate limiting (Flask-Limiter)
    RATELIMIT_STORAGE_URI = os.environ.get("RATELIMIT_STORAGE_URI", "memory://")
    AUTH_RATE_LIMIT = os.environ.get("AUTH_RATE_LIMIT", "5 per minute")

    @classmethod
    def check_required_secrets(cls) -> None:
        """Fail fast when required secrets/configuration are missing or unsafe."""
        rejected = ("change-me", "replace-with")
        if cls is ProductionConfig:
            rejected += ("dev-only", "test-")
        missing = [
            name
            for name in ("SECRET_KEY", "JWT_SECRET_KEY")
            if not getattr(cls, name) or str(getattr(cls, name)).startswith(rejected)
        ]
        if missing:
            raise ConfigError(
                f"Missing required environment variables: {', '.join(missing)}. "
                "Set them in your .env (see .env.example)."
            )
        if cls is ProductionConfig:
            if cls.SECRET_KEY == cls.JWT_SECRET_KEY:
                raise ConfigError(
                    "SECRET_KEY and JWT_SECRET_KEY must be different values (see .env.example)."
                )
            database_url = str(cls.SQLALCHEMY_DATABASE_URI or "")
            if not database_url or database_url.startswith("sqlite"):
                raise ConfigError(
                    "Production requires DATABASE_URL pointing to PostgreSQL "
                    "(SQLite is development-only; see .env.example)."
                )
            try:
                backend = make_url(database_url).get_backend_name()
            except (ArgumentError, ValueError) as exc:
                raise ConfigError(
                    "DATABASE_URL is not a valid database URL. Expected a PostgreSQL URI "
                    "such as postgresql+psycopg://user:password@host:5432/dbname."
                ) from exc
            if backend != "postgresql":
                raise ConfigError(
                    "Production requires a PostgreSQL DATABASE_URL (see .env.example)."
                )


class DevelopmentConfig(BaseConfig):
    DEBUG = True


class TestingConfig(BaseConfig):
    TESTING = True
    DEBUG = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SECRET_KEY = "test-secret-key-0123456789abcdef0123456789abcdef"
    JWT_SECRET_KEY = "test-jwt-secret-key-0123456789abcdef0123456789abcdef"
    AUTH_RATE_LIMIT = "10000 per minute"  # keep normal tests from tripping limits
    PASSWORD_HASH_METHOD = "pbkdf2:sha256:1000"  # weak work factor: tests run fast


class ProductionConfig(BaseConfig):
    DEBUG = False
    # Production deployments sit behind a proxy or serverless edge (Vercel, nginx).
    # Set TRUST_PROXY_HEADERS=false only when the app is exposed directly to clients.
    TRUST_PROXY_HEADERS = _env_flag("TRUST_PROXY_HEADERS", True)


CONFIG_MAP = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}


def get_config(name: str | None = None) -> type[BaseConfig]:
    """Resolve a config class from the FLASK_ENV environment variable."""
    env = (name or os.environ.get("FLASK_ENV", "development")).lower()
    if env not in CONFIG_MAP:
        raise ConfigError(f"Unknown FLASK_ENV '{env}'. Expected one of: {', '.join(CONFIG_MAP)}")
    return CONFIG_MAP[env]
