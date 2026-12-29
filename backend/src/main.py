"""FastAPI-приложение ГИП-Ассистента."""

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Response
from fastapi_offline import FastAPIOffline
from sqlalchemy import text

from backend.src.adapters.api.cors import configure_cors
from backend.src.adapters.api.dependencies import CurrentUserDep
from backend.src.adapters.api.errors import (
    register_agent_builder_exception_handlers,
    register_domain_exception_handlers,
    register_spine_exception_handlers,
)
from backend.src.adapters.api.routes import (
    actions_router,
    admin_llm_router,
    agent_builder_router,
    agent_gateway_router,
    agent_gateway_tools_router,
    agent_proposals_router,
    agents_router,
    auth_router,
    cde_router,
    decision_journal_router,
    decision_links_router,
    decision_norms_router,
    decisions_router,
    document_links_router,
    document_types_router,
    document_versions_router,
    documents_router,
    entity_types_router,
    executor_plans_router,
    goals_router,
    import_excel_router,
    matrix_router,
    norms_router,
    premises_router,
    project_members_router,
    project_standards_router,
    projects_router,
    release_stages_router,
    results_router,
    revisions_router,
    rfis_router,
    spine_router,
    tasks_router,
    timeline_router,
)
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.application.cde_scheduler import create_cde_scheduler
from backend.src.bootstrap import get_container
from backend.src.config import (
    validate_auth_cookie_config,
    validate_email_config,
    validate_jwt_secret,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

container = get_container()
settings = container.settings
_IS_PROD = settings.APP_ENV == "prod"

# CDE-tracker: планировщик синхронизации (APScheduler) — включается
# только при CDE_ENABLED + CDE_SYNC_ENABLED (fail-closed, по умолчанию no-op).
_cde_scheduler = create_cde_scheduler(settings)


@asynccontextmanager
async def _lifespan(_app):
    _cde_scheduler.start()
    try:
        yield
    finally:
        _cde_scheduler.shutdown()

# Fail-fast: в prod нельзя стартовать с плейсхолдером/коротким секретом JWT.
# В dev (APP_ENV != "prod") старт не блокируется.
validate_jwt_secret(settings.APP_ENV, settings.JWT_SECRET)
# Ссылка подтверждения email не должна молча вести на localhost (аудит M4).
validate_email_config(
    settings.APP_ENV, settings.APP_PUBLIC_BASE_URL, settings.SMTP_HOST
)
# Refresh-cookie (httpOnly) должна доехать до браузера: SameSite/Secure/CORS
# и согласованность топологии «фронт ↔ API» (иначе refresh молча не работает).
validate_auth_cookie_config(
    settings.AUTH_REFRESH_COOKIE_NAME,
    settings.refresh_cookie_samesite,
    settings.refresh_cookie_secure,
    settings.cors_origins_list,
    settings.AUTH_API_PUBLIC_BASE_URL,
)

app = FastAPIOffline(
    title=settings.APP_NAME,
    version="0.1.0",
    description="GIP Assistant — backend (MVP)",
    debug=settings.APP_DEBUG,
    docs_url=None if _IS_PROD else "/api/docs",
    redoc_url=None if _IS_PROD else "/api/redoc",
    # FastAPIOffline требует openapi_url строкой даже в prod; сам маршрут
    # схемы закрываем ниже после сборки приложения.
    openapi_url="/api/openapi.json",
    lifespan=_lifespan,
)
if _IS_PROD:
    app.router.routes = [
        route
        for route in app.router.routes
        if getattr(route, "path", None) != "/api/openapi.json"
    ]

# CORS: явный белый список origin'ов фронта + credentials (refresh-cookie).
# Проводка — в `adapters/api/cors.py`, чтобы тесты cross-origin поднимали ту же
# политику, а не её копию; запрет "*" проверен выше, в validate_auth_cookie_config.
configure_cors(app, settings)


# ---------- API routers ----------

app.include_router(projects_router)
app.include_router(project_members_router)
app.include_router(auth_router)
app.include_router(admin_llm_router)
app.include_router(agents_router)
app.include_router(agent_proposals_router)
app.include_router(agent_gateway_router)
app.include_router(agent_gateway_tools_router)
app.include_router(agent_builder_router)
app.include_router(actions_router)
app.include_router(import_excel_router)
app.include_router(tasks_router)
app.include_router(timeline_router)
app.include_router(matrix_router)
app.include_router(entity_types_router)
app.include_router(executor_plans_router)
app.include_router(document_types_router)
app.include_router(documents_router)
app.include_router(document_versions_router)
app.include_router(document_links_router)
app.include_router(premises_router)
app.include_router(goals_router)
app.include_router(decisions_router)
app.include_router(decision_journal_router)
app.include_router(norms_router)
app.include_router(decision_links_router)
app.include_router(decision_norms_router)
app.include_router(results_router)
app.include_router(project_standards_router)
app.include_router(revisions_router)
app.include_router(rfis_router)
app.include_router(release_stages_router)
app.include_router(spine_router)
app.include_router(cde_router)


# Единый маппинг доменных ошибок спайна (409/400/403/502/202).
register_spine_exception_handlers(app)
# Дефект данных домена (неизвестная стадия в БД) — 409, не 500 (Д2).
register_domain_exception_handlers(app)
# Ошибки конструктора агентов СОД (К7) — коды GIP без секретов (3.6).
register_agent_builder_exception_handlers(app)




# ---------- System routes ----------


@app.get("/api/health", tags=["system"])
async def health() -> dict:
    """Health-check."""
    return {
        "status": "ok",
        "app": settings.APP_NAME,
        "env": settings.APP_ENV,
    }


@app.get("/api/ready", tags=["system"])
async def ready(response: Response) -> dict:
    """Readiness-check: БД и хранилище обязательны, LLM — справочно.

    Внутренний контур может работать без настроенного LLM (например, на
    старте пилота), поэтому деградация LLM не переводит весь сервис в 503.
    """
    checks: dict[str, str] = {}
    core_ok = True
    try:
        async with AsyncSessionLocal() as session:
            await session.execute(text("SELECT 1"))
        checks["db"] = "ok"
    except Exception:
        checks["db"] = "error"
        core_ok = False
        logger.exception("readiness: database check failed")

    try:
        if settings.STORAGE_BACKEND == "local":
            probe = Path(settings.STORAGE_LOCAL_DIR) / ".ready_probe"
            probe.parent.mkdir(parents=True, exist_ok=True)
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
        else:
            await container.storage_port.exists("__ready_probe__")
        checks["storage"] = "ok"
    except Exception:
        checks["storage"] = "error"
        core_ok = False
        logger.exception("readiness: storage check failed")

    try:
        checks["llm"] = "ok" if await container.llm_provider.health_check() else "down"
    except Exception:
        checks["llm"] = "down"

    if not core_ok:
        response.status_code = 503
    return {"status": "ok" if core_ok else "unavailable", "checks": checks}


@app.get("/api/version", tags=["system"])
async def version() -> dict:
    """Версия API."""
    return {"version": "0.1.0", "stage": "skeleton"}


@app.get("/api/ai/ping", tags=["system"])
async def ai_ping(_current_user: CurrentUserDep) -> dict:
    """Проверка AI-порта (в MVP — заглушка). Требует JWT."""
    draft = await container.ai_port.generate_tz_draft(
        wishes=["тест"],
        project_context="test",
    )
    return {"ai_stub_response": draft}

