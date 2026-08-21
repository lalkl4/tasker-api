"""Настройки сервера. Всё читается из переменных окружения с префиксом TASKER_."""

import os
import secrets
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# Версию проставляет сборка из git-тега (Dockerfile: ARG VERSION), поэтому
# в исходниках её нет и правится она ровно в одном месте — теге. Вне сборки
# работает запасное значение, по которому сразу видно, что это не релиз.
SERVER_VERSION = os.environ.get("TASKER_BUILD_VERSION") or "0.0.0+dev"

# Версия API живёт своей жизнью и меняется куда реже версии продукта:
# v1 переживёт много выпусков. Новые умения клиент узнаёт из capabilities,
# а не из номера.
API_VERSIONS = ["v1"]
MIN_CLIENT_VERSION = "1.0.0"

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

# Ниже этой длины ключ для HMAC-SHA256 считается слабым (RFC 7518, раздел 3.2)
MIN_SECRET_BYTES = 32


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="TASKER_", extra="ignore")

    # sqlite:///... для запуска в один контейнер, postgresql+psycopg://... для полноценного
    database_url: str = f"sqlite:///{DATA_DIR / 'app.db'}"

    # Пустой секрет означает «сгенерируй и запомни» — иначе при каждом рестарте
    # у всех разлогинивало бы сессии.
    jwt_secret: str = ""
    jwt_ttl_hours: int = 24 * 14

    # Мобильный клиент и сторонний фронт ходят с другого источника
    cors_origins: str = "*"

    # Публичный инстанс можно закрыть от новых регистраций
    allow_registration: bool = True

    # Отдавать ли /metrics. Наружу этот путь не проксируется: по нему видно,
    # какие эндпоинты существуют и насколько нагружен сервер.
    metrics_enabled: bool = True

    @property
    def origins(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    def resolved_jwt_secret(self) -> str:
        """Секрет из окружения, иначе — сохранённый на диске, иначе новый."""
        if self.jwt_secret:
            # Короткий секрет ослабляет HMAC-SHA256 молча, поэтому падаем на старте,
            # а не выясняем это по предупреждению в логах боевого сервера
            if len(self.jwt_secret.encode()) < MIN_SECRET_BYTES:
                raise ValueError(
                    f"TASKER_JWT_SECRET короче {MIN_SECRET_BYTES} байт. "
                    "Сгенерируйте нормальный: python -c "
                    '"import secrets; print(secrets.token_urlsafe(48))"'
                )
            return self.jwt_secret
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        keyfile = DATA_DIR / ".jwt_secret"
        if not keyfile.exists():
            keyfile.write_text(secrets.token_urlsafe(48), encoding="utf-8")
        return keyfile.read_text(encoding="utf-8").strip()


@lru_cache
def get_settings() -> Settings:
    return Settings()
