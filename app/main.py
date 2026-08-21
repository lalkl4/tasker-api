"""Tasker — сервер трекера задач. FastAPI + SQLAlchemy, SQLite или PostgreSQL."""

from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from prometheus_fastapi_instrumentator import Instrumentator
from sqlalchemy import text

from app.config import API_VERSIONS, MIN_CLIENT_VERSION, SERVER_VERSION, get_settings
from app.database import engine
from app.routers import auth, projects, stats, tasks
from app.schemas import Discovery

settings = get_settings()

# Что этот сервер умеет. Клиент включает функции по этому списку, а не по номеру
# версии: при открытых исходниках форк может отличаться от любого известного номера.
CAPABILITIES = [
    "auth.password",
    "projects",
    "tasks",
    "tasks.search",
    "stats",
    "sync.updated_at",
]


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Схему создаёт и меняет только Alembic. Держать здесь create_all нельзя:
    # тогда на новых стендах схема появлялась бы из моделей, а на старых из
    # миграций, и однажды они разошлись бы незаметно.
    yield


app = FastAPI(
    title="Tasker API",
    description="Самохостимый трекер задач. Клиенты подключаются по URL инстанса.",
    version=SERVER_VERSION,
    lifespan=lifespan,
)

# Мобильный клиент и сторонние фронты ходят с другого источника
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Метрики в формате Prometheus. Отдаются на /metrics и снимаются изнутри
# сети docker: наружу этот путь не проксируется — по нему видно, какие
# эндпоинты существуют и насколько нагружен сервер.
if settings.metrics_enabled:
    Instrumentator(
        # Пути, которые сами по себе шум: их вызывает инфраструктура, а не люди
        excluded_handlers=["/metrics", "/healthz", "/readyz"],
        # Длительность в квантилях считает Prometheus по гистограмме,
        # а не приложение — так их можно складывать по нескольким репликам
        should_group_status_codes=False,
    ).instrument(app).expose(app, include_in_schema=False, tags=["ops"])


@app.get("/.well-known/tasker", response_model=Discovery, tags=["discovery"])
def discovery():
    """Точка входа для клиента: с чем он имеет дело и что здесь поддерживается."""
    return Discovery(
        product="tasker",
        server_version=SERVER_VERSION,
        api_versions=API_VERSIONS,
        capabilities=CAPABILITIES,
        min_client=MIN_CLIENT_VERSION,
        registration_open=settings.allow_registration,
    )


v1 = APIRouter(prefix="/api/v1")
for module in (auth, projects, tasks, stats):
    v1.include_router(module.router)
app.include_router(v1)


@app.api_route(
    "/api/{path:path}",
    methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
    include_in_schema=False,
)
def legacy_api(path: str):
    """Понятный ответ клиентам версии 1.x вместо голого 404."""
    return JSONResponse(
        status_code=410,
        content={
            "detail": (
                "API без версии убран в 2.0.0. Используйте /api/v1/ — теперь "
                "требуется авторизация. Список возможностей: /.well-known/tasker"
            ),
            "moved_to": f"/api/v1/{path}",
        },
    )


@app.get("/healthz", tags=["ops"])
def healthz():
    """Живость: процесс отвечает. Зависимости не проверяются намеренно —
    иначе моргнувшая база вызовет перезапуск здорового контейнера."""
    return {"status": "ok", "version": SERVER_VERSION}


@app.get("/readyz", tags=["ops"])
def readyz():
    """Готовность принимать трафик: проверяем, что база отвечает."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:
        return JSONResponse(status_code=503, content={"status": "degraded", "database": str(exc)})
    return {"status": "ready"}
