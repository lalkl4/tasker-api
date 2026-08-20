"""Настройка Alembic.

Адрес базы берётся из тех же настроек, что и у приложения, а не из alembic.ini:
два источника правды разъезжаются, и однажды миграции уезжают не в ту базу.
"""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

# models импортируется ради побочного эффекта: без него в Base.metadata
# не окажется ни одной таблицы и autogenerate предложит удалить всю схему
from app import models  # noqa: F401
from app.config import get_settings
from app.database import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

config.set_main_option("sqlalchemy.url", get_settings().database_url)

target_metadata = Base.metadata


def _common_options() -> dict:
    return {
        "target_metadata": target_metadata,
        # Без этого Alembic не заметит смену типа колонки
        "compare_type": True,
        # И смену server_default
        "compare_server_default": True,
        # SQLite не умеет ALTER COLUMN: изменения проводятся через пересоздание
        # таблицы. На PostgreSQL флаг ни на что не влияет.
        "render_as_batch": True,
    }


def run_migrations_offline() -> None:
    """Сгенерировать SQL, не подключаясь к базе: alembic upgrade head --sql."""
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        **_common_options(),
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(connection=connection, **_common_options())
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
