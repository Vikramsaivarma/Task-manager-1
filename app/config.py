"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from datetime import timedelta


class BaseConfig:
    """Shared settings for all environments. Secrets come from env vars only."""

    SECRET_KEY = os.environ.get("SECRET_KEY")
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL", "sqlite:///taskmanager.db")
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    JWT_SECRET_KEY = os.environ.get("JWT_SECRET_KEY")
    JWT_ACCESS_TOKEN_LIFETIME = timedelta(
        minutes=int(os.environ.get("JWT_ACCESS_TOKEN_MINUTES", "15"))
    )
    JWT_REFRESH_TOKEN_LIFETIME = timedelta(days=int(os.environ.get("JWT_REFRESH_TOKEN_DAYS", "7")))

    LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO")

    # Rate limiting (Flask-Limiter)
    RATELIMIT_STORAGE_URI = os.environ.get("RATELIMIT_STORAGE_URI", "memory://")
    AUTH_RATE_LIMIT = os.environ.get("AUTH_RATE_LIMIT", "5 per minute")

    @classmethod
    def check_required_secrets(cls) -> None:
        """Fail fast when a required secret is missing or still a placeholder."""
        rejected = ("change-me", "replace-with")
        if cls is ProductionConfig:
            rejected += ("dev-only", "test-")
        missing = [
            name
            for name in ("SECRET_KEY", "JWT_SECRET_KEY")
            if not getattr(cls, name) or str(getattr(cls, name)).startswith(rejected)
        ]
        if missing:
            raise RuntimeError(
                f"Missing required environment variables: {', '.join(missing)}. "
                "Set them in your .env (see .env.example)."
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


class ProductionConfig(BaseConfig):
    DEBUG = False


CONFIG_MAP = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}


def get_config(name: str | None = None) -> type[BaseConfig]:
    """Resolve a config class from the FLASK_ENV environment variable."""
    env = (name or os.environ.get("FLASK_ENV", "development")).lower()
    if env not in CONFIG_MAP:
        raise RuntimeError(f"Unknown FLASK_ENV '{env}'. Expected one of: {', '.join(CONFIG_MAP)}")
    return CONFIG_MAP[env]
