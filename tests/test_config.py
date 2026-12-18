"""Tests for configuration loading and the fail-fast secret checks."""

import pytest

from app.config import (
    ConfigError,
    DevelopmentConfig,
    ProductionConfig,
    TestingConfig,
    _database_url_from_env,
    _env_flag,
    get_config,
)


def test_get_config_resolves_known_names_and_rejects_unknown():
    assert get_config("development") is DevelopmentConfig
    assert get_config("testing") is TestingConfig
    assert get_config("PRODUCTION") is ProductionConfig
    with pytest.raises(RuntimeError, match="Unknown FLASK_ENV"):
        get_config("staging")


def test_production_rejects_missing_secrets(monkeypatch):
    monkeypatch.setattr(ProductionConfig, "SECRET_KEY", None)
    monkeypatch.setattr(ProductionConfig, "JWT_SECRET_KEY", None)
    with pytest.raises(RuntimeError) as excinfo:
        ProductionConfig.check_required_secrets()
    message = str(excinfo.value)
    assert "SECRET_KEY" in message
    assert "JWT_SECRET_KEY" in message


@pytest.mark.parametrize("placeholder", ["change-me-please", "replace-with-xyz", "dev-only-x"])
def test_production_rejects_placeholder_secrets(monkeypatch, placeholder):
    monkeypatch.setattr(ProductionConfig, "SECRET_KEY", "s" * 48)
    monkeypatch.setattr(ProductionConfig, "JWT_SECRET_KEY", placeholder)
    with pytest.raises(RuntimeError, match="JWT_SECRET_KEY"):
        ProductionConfig.check_required_secrets()


def test_production_accepts_strong_secrets(monkeypatch):
    monkeypatch.setattr(ProductionConfig, "SECRET_KEY", "s" * 48)
    monkeypatch.setattr(ProductionConfig, "JWT_SECRET_KEY", "j" * 48)
    monkeypatch.setattr(
        ProductionConfig, "SQLALCHEMY_DATABASE_URI", "postgresql+psycopg://u:p@db:5432/task"
    )
    ProductionConfig.check_required_secrets()  # must not raise


def test_production_rejects_reusing_one_secret_for_both(monkeypatch):
    monkeypatch.setattr(ProductionConfig, "SECRET_KEY", "x" * 48)
    monkeypatch.setattr(ProductionConfig, "JWT_SECRET_KEY", "x" * 48)
    with pytest.raises(RuntimeError, match="must be different"):
        ProductionConfig.check_required_secrets()


@pytest.mark.parametrize("db_url", [None, "", "sqlite:///taskmanager.db", "sqlite:///:memory:"])
def test_production_rejects_missing_or_sqlite_database(monkeypatch, db_url):
    # Serverless / container production filesystems are ephemeral or read-only:
    # production must point DATABASE_URL at a real PostgreSQL server.
    monkeypatch.setattr(ProductionConfig, "SECRET_KEY", "s" * 48)
    monkeypatch.setattr(ProductionConfig, "JWT_SECRET_KEY", "j" * 48)
    monkeypatch.setattr(ProductionConfig, "SQLALCHEMY_DATABASE_URI", db_url)
    with pytest.raises(RuntimeError, match="PostgreSQL"):
        ProductionConfig.check_required_secrets()


@pytest.mark.parametrize(
    ("raw", "default", "expected"),
    [
        (None, True, True),
        ("", True, True),
        ("false", True, False),
        ("YES", False, True),
        (" 1 ", False, True),
        ("0", True, False),
    ],
)
def test_env_flag_parses_booleans(monkeypatch, raw, default, expected):
    if raw is None:
        monkeypatch.delenv("TRUST_PROXY_HEADERS", raising=False)
    else:
        monkeypatch.setenv("TRUST_PROXY_HEADERS", raw)
    assert _env_flag("TRUST_PROXY_HEADERS", default) is expected


def test_testing_config_ignores_its_test_prefixed_secrets():
    # TestingConfig uses "test-..." values on purpose; only Production rejects them.
    TestingConfig.check_required_secrets()  # must not raise


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("postgres://u:p@h:5432/db", "postgresql+psycopg://u:p@h:5432/db"),
        ("postgresql://u:p@h:5432/db", "postgresql+psycopg://u:p@h:5432/db"),
        ('  "postgres://u:p@h/db"  ', "postgresql+psycopg://u:p@h/db"),
        ("postgresql+psycopg://u:p@h/db", "postgresql+psycopg://u:p@h/db"),
        ("sqlite:///taskmanager.db", "sqlite:///taskmanager.db"),
    ],
)
def test_database_url_is_normalized_for_psycopg3(monkeypatch, raw, expected):
    # Supabase/Heroku style URIs (postgres:// or postgresql://) must work even
    # though only psycopg 3 is installed (driver name postgresql+psycopg).
    monkeypatch.setenv("DATABASE_URL", raw)
    assert _database_url_from_env() == expected


def test_blank_database_url_falls_back_to_sqlite(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "   ")
    assert _database_url_from_env() == "sqlite:///taskmanager.db"
    monkeypatch.delenv("DATABASE_URL")
    assert _database_url_from_env() == "sqlite:///taskmanager.db"


def test_production_rejects_non_postgres_or_unparseable_urls(monkeypatch):
    monkeypatch.setattr(ProductionConfig, "SECRET_KEY", "s" * 48)
    monkeypatch.setattr(ProductionConfig, "JWT_SECRET_KEY", "j" * 48)
    for bad_url in (
        "mysql://u:p@h/db",
        "postgresql+psycopg://u:p@h:notaport/db",
        "not a url",
    ):
        monkeypatch.setattr(ProductionConfig, "SQLALCHEMY_DATABASE_URI", bad_url)
        with pytest.raises(RuntimeError, match="PostgreSQL|valid database URL"):
            ProductionConfig.check_required_secrets()


def test_config_error_is_a_runtime_error():
    assert issubclass(ConfigError, RuntimeError)
