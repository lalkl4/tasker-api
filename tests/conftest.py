"""Общая обвязка тестов: каждый тест получает пустую базу в памяти."""

import os
import tempfile

import pytest

# Настройки читаются при импорте приложения, поэтому выставляем их заранее
_tmp = tempfile.mkdtemp(prefix="tasker-tests-")
# Уважаем заданный снаружи адрес базы — так CI гоняет те же тесты против PostgreSQL.
# Проверяем именно значение, а не наличие ключа: в CI переменная приходит пустой.
if not os.environ.get("TASKER_DATABASE_URL"):
    os.environ["TASKER_DATABASE_URL"] = f"sqlite:///{_tmp}/test.db"
os.environ["TASKER_JWT_SECRET"] = "secret-for-tests-only-" + "x" * 32

from fastapi.testclient import TestClient  # noqa: E402

from app.database import Base, engine  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture()
def client():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as c:
        yield c


def register(client, email: str, password: str = "parol-dlinnyi-1") -> str:
    """Регистрирует пользователя и возвращает его токен."""
    res = client.post("/api/v1/auth/register", json={"email": email, "password": password})
    assert res.status_code == 201, res.text
    return res.json()["access_token"]


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}
