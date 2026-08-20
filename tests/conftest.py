"""Общая обвязка тестов.

Схема создаётся **миграциями**, а не Base.metadata.create_all. Иначе тесты
проверяли бы схему, собранную из моделей, а прод жил бы по миграциям — и
расхождение между ними осталось бы незамеченным до боевого развёртывания.
"""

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

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.database import Base, engine  # noqa: E402
from app.main import app  # noqa: E402

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def alembic_config() -> Config:
    return Config(os.path.join(REPO_ROOT, "alembic.ini"))


@pytest.fixture(scope="session", autouse=True)
def schema():
    """Один раз за прогон: чистая база, поднятая миграциями."""
    Base.metadata.drop_all(bind=engine)
    with engine.begin() as conn:
        conn.exec_driver_sql("DROP TABLE IF EXISTS alembic_version")
    command.upgrade(alembic_config(), "head")
    yield


@pytest.fixture()
def client():
    """Чистые таблицы перед каждым тестом — дешевле, чем пересоздавать схему."""
    with engine.begin() as conn:
        # В порядке, обратном зависимостям, чтобы не спорить с внешними ключами
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(table.delete())
    with TestClient(app) as c:
        yield c


def register(client, email: str, password: str = "parol-dlinnyi-1") -> str:
    """Регистрирует пользователя и возвращает его токен."""
    res = client.post("/api/v1/auth/register", json={"email": email, "password": password})
    assert res.status_code == 201, res.text
    return res.json()["access_token"]


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}
