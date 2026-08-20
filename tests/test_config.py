"""Проверки настроек, которые должны падать на старте, а не в проде."""

import pytest

from app.config import MIN_SECRET_BYTES, Settings


def test_short_jwt_secret_is_rejected():
    settings = Settings(jwt_secret="korotkiy")
    with pytest.raises(ValueError, match="TASKER_JWT_SECRET"):
        settings.resolved_jwt_secret()


def test_long_jwt_secret_is_accepted():
    secret = "x" * MIN_SECRET_BYTES
    assert Settings(jwt_secret=secret).resolved_jwt_secret() == secret


def test_generated_secret_is_long_enough(tmp_path, monkeypatch):
    """Сгенерированный сервером секрет обязан проходить собственную же проверку."""
    monkeypatch.setattr("app.config.DATA_DIR", tmp_path)
    secret = Settings(jwt_secret="").resolved_jwt_secret()
    assert len(secret.encode()) >= MIN_SECRET_BYTES


def test_cors_origins_are_split():
    assert Settings(cors_origins="https://a.example, https://b.example").origins == [
        "https://a.example",
        "https://b.example",
    ]
