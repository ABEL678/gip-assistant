"""Страж: сервисный токен и URL СОД не попадают в браузер (волна 2.6, задача 7.3).

Проверяет собранный фронтенд-бандл GIP (`frontend/dist/assets/*.js|css` после
`npm run build`) и ответы BFF `/api/agent-builder/*`:
- нет имён серверных переменных ``SOD_AGENT_BUILDER_TOKEN`` / ``SOD_BASE_URL`` /
  ``SOD_AGENT_BUILDER_PROJECT_MAP`` и прямых путей СОД ``/api/v1/agent-builder``;
- нет значения токена и URL СОД из окружения (или синтетической канарейки,
  если окружение не настроено — тогда проверка значений из env пропускается
  явным skip, структурный страж выполняется всегда).

Порядок: `cd frontend; npm run build` → `pytest ...`. Нет `dist` — явный fail
с сообщением, не тихий pass. Реальный токен в тестах не используется и не
печатается; негативная самопроверка — на синтетических канарейках.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.src.adapters.agent_builder.client import AgentBuilderClient
from backend.src.adapters.api.dependencies import (
    get_agent_builder_service,
    get_current_user,
    get_db_session,
    get_project_member_repo,
    get_project_repo,
)
from backend.src.adapters.api.errors import register_agent_builder_exception_handlers
from backend.src.adapters.api.routes.agent_builder import router
from backend.src.application.use_cases.agent_builder_service import (
    AgentBuilderService,
)
from backend.src.domain.ports.agent_builder_port import (
    SCOPE_READ,
    SCOPE_RESUME,
    SCOPE_RUN,
    SCOPE_WRITE,
)
from backend.src.domain.value_objects.enums import UserRole
from backend.tests.auth_test_utils import (
    empty_session,
    make_actor,
    member_repo_stub,
    project_repo_stub,
)

REPO = Path(__file__).resolve().parents[2]
DIST_ASSETS = REPO / "frontend" / "dist" / "assets"
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "k7"
FORBIDDEN_NAMES = (
    "SOD_AGENT_BUILDER_TOKEN",
    "SOD_BASE_URL",
    "SOD_AGENT_BUILDER_PROJECT_MAP",
)
SOD_PATH = re.compile(r"/api/v1/agent-builder")
SOD_URL = re.compile(r"https?://[A-Za-z0-9_.:-]+/api/v1/agent-builder")
CANARY_TOKEN = "sod-GUARD-selfcheck-canary-token-7f3a"
CANARY_URL = "https://sod.internal.example/api/v1"
ENV_KEYS = ("SOD_AGENT_BUILDER_TOKEN", "SOD_BASE_URL")


def _load_fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def find_secret_leaks(text: str, secrets: list[str]) -> list[str]:
    """Найденные утечки (значения не печатаются — только номер и длина)."""
    return [
        f"значение #{index} (длина {len(secret)})"
        for index, secret in enumerate(secrets)
        if secret and secret in text
    ]


def find_structural_leaks(text: str) -> list[str]:
    """Имена серверных переменных, прямые пути и URL СОД в тексте."""
    found = [name for name in FORBIDDEN_NAMES if name in text]
    if SOD_PATH.search(text):
        found.append("путь /api/v1/agent-builder")
    if SOD_URL.search(text):
        found.append("абсолютный URL СОД")
    return found


def assert_no_sod_leaks(text: str, *, secrets: list[str], label: str) -> None:
    """Падение при любой утечке: секрет из env/канарейка либо структурный признак."""
    leaks = find_secret_leaks(text, secrets) + find_structural_leaks(text)
    assert not leaks, f"{label}: найдены признаки СОД в браузерном контуре: {leaks}"


def _dist_files() -> list[Path]:
    if not DIST_ASSETS.is_dir():
        pytest.fail(
            "frontend/dist/assets отсутствует: страж требует собранный бандл — "
            "выполните `cd frontend; npm run build` перед pytest (порядок build→test)"
        )
    files = [
        path
        for path in sorted(DIST_ASSETS.iterdir())
        if path.is_file() and path.suffix in (".js", ".css")
    ]
    if not files:
        pytest.fail(
            "frontend/dist/assets не содержит *.js/*.css: пересоберите фронтенд "
            "(`cd frontend; npm run build`)"
        )
    return files


def _env_secret_values() -> list[str]:
    return [os.environ[key].strip() for key in ENV_KEYS if os.environ.get(key, "").strip()]


# ── бандл ────────────────────────────────────────────────────────────────────
def test_bundle_has_no_sod_identifiers_or_direct_paths():
    files = _dist_files()
    total = sum(path.stat().st_size for path in files)
    assert total > 0
    for path in files:
        text = path.read_text(encoding="utf-8", errors="replace")
        leaks = find_structural_leaks(text)
        assert not leaks, f"{path.name}: {leaks}"


def test_bundle_has_no_sod_token_or_base_url_values_from_env():
    values = _env_secret_values()
    if not values:
        pytest.skip(
            "SOD_AGENT_BUILDER_TOKEN/SOD_BASE_URL не заданы в окружении: проверка "
            "значений из env пропущена (структурный страж бандла выполнен; "
            "негативная самопроверка — test_guard_self_check_catches_injected_* )"
        )
    files = _dist_files()
    for path in files:
        text = path.read_text(encoding="utf-8", errors="replace")
        leaks = find_secret_leaks(text, values)
        assert not leaks, f"{path.name}: значения из env найдены в бандле: {leaks}"


def test_guard_self_check_catches_injected_token_and_url():
    clean = 'const url = "/api/agent-builder/meta"; export default url;'
    assert find_secret_leaks(clean, [CANARY_TOKEN, CANARY_URL]) == []
    assert find_structural_leaks(clean) == []
    assert_no_sod_leaks(clean, secrets=[CANARY_TOKEN, CANARY_URL], label="clean")

    injected_token = f'const auth = "Bearer {CANARY_TOKEN}";'
    assert find_secret_leaks(injected_token, [CANARY_TOKEN, CANARY_URL])
    with pytest.raises(AssertionError):
        assert_no_sod_leaks(injected_token, secrets=[CANARY_TOKEN, CANARY_URL], label="token")

    injected_url = f'fetch("{CANARY_URL}/agent-builder/graphs/");'
    with pytest.raises(AssertionError):
        assert_no_sod_leaks(injected_url, secrets=[CANARY_TOKEN, CANARY_URL], label="url")

    injected_name = "const token = import.meta.env.SOD_AGENT_BUILDER_TOKEN;"
    with pytest.raises(AssertionError):
        assert_no_sod_leaks(injected_name, secrets=[CANARY_TOKEN, CANARY_URL], label="name")

    injected_fixture = {"schema_version": "agent-builder-v1", "echo": CANARY_TOKEN}
    with pytest.raises(AssertionError):
        assert_no_sod_leaks(
            json.dumps(injected_fixture, ensure_ascii=False),
            secrets=[CANARY_TOKEN, CANARY_URL],
            label="fixture",
        )


# ── ответы BFF ───────────────────────────────────────────────────────────────
async def _noop(_: float) -> None:
    return None


@pytest.mark.asyncio
@pytest.mark.parametrize("use_env", [False, True])
async def test_bff_responses_have_no_sod_token_or_base_url(use_env):
    env_values = _env_secret_values()
    if use_env and not env_values:
        pytest.skip("env SOD_AGENT_BUILDER_TOKEN/SOD_BASE_URL не заданы — кейс с env пропущен")
    token = os.environ.get("SOD_AGENT_BUILDER_TOKEN", "").strip() if use_env else CANARY_TOKEN
    base_url = os.environ.get("SOD_BASE_URL", "").strip() if use_env else CANARY_URL
    token = token or CANARY_TOKEN
    base_url = base_url or CANARY_URL
    secrets = [token, base_url.rstrip("/"), base_url.rstrip("/").split("/api/")[0]]

    project_id = uuid4()
    external_id = "gip-project-a"
    actor = make_actor(role=UserRole.GIP)
    actor.email = "ivan@example.com"
    fixtures = {
        "graph_list": _load_fixture("graph_list.response.json"),
        "run_create": _load_fixture("run_create.response.json"),
        "error_404": _load_fixture("error_404_graph_not_found.response.json"),
    }
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        path = request.url.path
        if request.method == "GET" and path.endswith("/graphs/"):
            return httpx.Response(200, json=fixtures["graph_list"])
        if request.method == "POST" and path.endswith("/runs/"):
            body = json.loads(request.content)
            run = dict(fixtures["run_create"]["run"])
            run["context"] = body["context"]
            return httpx.Response(
                201,
                json={"schema_version": "agent-builder-v1", "run": run},
            )
        if path.endswith("/runs/999999/"):
            return httpx.Response(404, json=fixtures["error_404"])
        raise AssertionError(f"неожиданный запрос к моку СОД: {request.method} {path}")

    client = AgentBuilderClient(
        base_url=base_url,
        api_token=token,
        scopes={SCOPE_READ, SCOPE_WRITE, SCOPE_RUN, SCOPE_RESUME},
        max_attempts=1,
        backoff_base_seconds=0.0,
        transport=httpx.MockTransport(handler),
        sleep=_noop,
    )
    app = FastAPI()
    app.include_router(router)
    register_agent_builder_exception_handlers(app)
    service = AgentBuilderService(port=client, project_map={str(project_id): external_id})
    app.dependency_overrides[get_current_user] = lambda: actor
    app.dependency_overrides[get_db_session] = empty_session
    app.dependency_overrides[get_project_repo] = project_repo_stub
    app.dependency_overrides[get_project_member_repo] = lambda: member_repo_stub(project_id)
    app.dependency_overrides[get_agent_builder_service] = lambda: service

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as http:
        base = f"/api/agent-builder/projects/{project_id}"
        responses = [
            await http.get("/api/agent-builder/meta"),
            await http.get(f"{base}/graphs"),
            await http.post(
                f"{base}/runs",
                json={"graph_version": 5, "input": {"query": "проверь проект"}},
                headers={"Idempotency-Key": "guard-1"},
            ),
            await http.get(f"{base}/runs/999999"),
        ]
    assert [r.status_code for r in responses] == [200, 200, 201, 404]
    assert len(seen) == 3
    for response in responses:
        assert_no_sod_leaks(response.text, secrets=secrets, label=str(response.request.url))
        # канарейка/значение из env реально использовались клиентом → ушли в СОД
    assert all(request.headers.get("authorization") == f"Bearer {token}" for request in seen)
