"""Проверки миграций.

Самая частая ошибка при работе с Alembic — поменять модель и забыть
сгенерировать миграцию. Локально всё работает, потому что разработчик давно
накатил схему руками; ломается при развёртывании на чистой базе.
"""

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect

from app.database import Base, engine
from tests.conftest import alembic_config


def test_models_and_migrations_agree():
    """После upgrade head схема в базе обязана совпадать с моделями.

    Если тест упал — не правьте его, а выполните
    `alembic revision --autogenerate` и прочитайте, что получилось.
    """
    with engine.connect() as conn:
        context = MigrationContext.configure(
            conn, opts={"compare_type": True, "compare_server_default": True}
        )
        diff = compare_metadata(context, Base.metadata)

    assert diff == [], "Модели разошлись с миграциями: " + "; ".join(str(d) for d in diff)


def test_downgrade_and_upgrade_round_trip():
    """Цепочка миграций должна разворачиваться в обе стороны.

    В бою на downgrade не опираются — данные он не вернёт. Но рабочий
    downgrade нужен в разработке: поправить свою же миграцию и накатить заново.
    """
    config = alembic_config()

    command.downgrade(config, "base")
    with engine.connect() as conn:
        left = set(Base.metadata.tables) & set(inspect(conn).get_table_names())
    assert left == set(), f"после отката остались таблицы: {left}"

    command.upgrade(config, "head")
    with engine.connect() as conn:
        restored = set(inspect(conn).get_table_names())
    assert set(Base.metadata.tables) <= restored
