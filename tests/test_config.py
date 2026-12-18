"""Tests for configuration loading and the fail-fast secret checks."""

import pytest

from app.config import DevelopmentConfig, ProductionConfig, TestingConfig, get_config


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
    ProductionConfig.check_required_secrets()  # must not raise


def test_testing_config_ignores_its_test_prefixed_secrets():
    # TestingConfig uses "test-..." values on purpose; only Production rejects them.
    TestingConfig.check_required_secrets()  # must not raise
