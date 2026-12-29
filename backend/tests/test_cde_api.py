"""Тесты API CDE-tracker (ручная синхронизация, журнал) и APScheduler."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from backend.src.adapters.api.routes.cde import (
    get_cde_adapter,
    get_cde_repository,
    router,
)
from backend.src.application.cde_scheduler import (
    CdeSyncScheduler,
    build_cde_adapter,
)
from backend.src.domain.cde.entities import CdeCommentRow, CdeKitRow, CdeSheetRow
from backend.src.domain.cde.ports import CdeRepository
from backend.src.domain.cde.source_port import SourceAdapter, SourceSnapshot
from backend.src.domain.value_objects.enums import UserRole
from backend.tests.auth_test_utils import apply_auth_overrides, make_actor

PROJECT_ID = uuid.uuid4()


class _FakeRepo(CdeRepository):
    def __init__(self) -> None:
        self.sheets: list[CdeSheetRow] = []
        self.comments: list[CdeCommentRow] = []
        self.kits: list[CdeKitRow] = []
        self.sync_log: list[dict[str, Any]] = []

    async def load_sheets(self) -> list[CdeSheetRow]:
        return list(self.sheets)

    async def load_comments(self) -> list[CdeCommentRow]:
        return list(self.comments)

    async def load_kits(self) -> list[CdeKitRow]:
        return list(self.kits)

    async def save_sheets(self, rows: list[CdeSheetRow]) -> tuple[int, int]:
        created = sum(1 for r in rows if r.id not in {x.id for x in self.sheets})
        self.sheets = list(rows)
        return created, len(rows) - created

    async def save_comments(self, rows: list[CdeCommentRow]) -> tuple[int, int]:
        created = sum(1 for r in rows if r.id not in {x.id for x in self.comments})
        self.comments = list(rows)
        return created, len(rows) - created

    async def save_kits(self, rows: list[CdeKitRow]) -> tuple[int, int]:
        created = sum(1 for r in rows if r.code not in {x.code for x in self.kits})
        self.kits = list(rows)
        return created, len(rows) - created

    async def get_counts(self) -> dict[str, int]:
        return {
            "sheets": len(self.sheets),
            "comments": len(self.comments),
            "kits": len(self.kits),
        }

    async def update_category(
        self, comment_id: int, category: str, user: str, expected_version: int
    ) -> bool:
        return True

    async def log_sync(self, entry: dict[str, Any]) -> None:
        self.sync_log.append(entry)

    async def list_sync_log(self, limit: int = 50) -> list[dict[str, Any]]:
        return list(reversed(self.sync_log))[:limit]


class _FakeAdapter(SourceAdapter):
    source = "vitrocad"

    async def fetch_snapshot(self) -> SourceSnapshot:
        return SourceSnapshot(
            sheets=[
                {
                    "id": 5,
                    "leaf": "a.pdf",
                    "complex": "АТ-РД-КЖ1-С-00",
                    "status": "B",
                    "sheet_number": "1.1",
                    "status_date": "2026-01-01",
                    "vitro_guid": "g5",
                }
            ],
            comments=[
                {
                    "id": 10,
                    "doc_id": 5,
                    "comment": "Замечание",
                    "status": "Новое",
                    "created": "2026-01-02",
                }
            ],
            kits=[{"code": "АТ-РД-КЖ1-С-00", "name": "КЖ"}],
            source="vitrocad",
        )


def _build_app(
    user_role: UserRole = UserRole.GIP,
    *,
    adapter: SourceAdapter | None = None,
    repo: _FakeRepo | None = None,
) -> FastAPI:
    app = FastAPI()
    app.include_router(router)
    apply_auth_overrides(app, make_actor(user_role))
    app.dependency_overrides[get_cde_adapter] = lambda: adapter
    app.dependency_overrides[get_cde_repository] = lambda: repo or _FakeRepo()
    return app


async def _client(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    )


@pytest.mark.asyncio
async def test_meta_flags() -> None:
    app = _build_app()
    async with await _client(app) as client:
        resp = await client.get("/api/cde/meta")
    assert resp.status_code == 200
    body = resp.json()
    assert set(body) >= {"enabled", "source", "ready", "sync_enabled"}


@pytest.mark.asyncio
async def test_manual_sync_creates_log_and_data() -> None:
    repo = _FakeRepo()
    app = _build_app(adapter=_FakeAdapter(), repo=repo)
    async with await _client(app) as client:
        resp = await client.post(f"/api/cde/projects/{PROJECT_ID}/sync")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "OK"
    assert body["created"] == 3
    assert body["changed"] is True
    assert len(repo.sync_log) == 1
    assert len(repo.sheets) == 1

    app2 = _build_app(adapter=_FakeAdapter(), repo=repo)
    async with await _client(app2) as client:
        log = await client.get(f"/api/cde/projects/{PROJECT_ID}/sync/log")
    assert log.status_code == 200
    assert len(log.json()["items"]) == 1
    assert log.json()["items"][0]["status"] == "OK"


@pytest.mark.asyncio
async def test_manual_sync_not_configured_503() -> None:
    app = _build_app(adapter=None)
    async with await _client(app) as client:
        resp = await client.post(f"/api/cde/projects/{PROJECT_ID}/sync")
    assert resp.status_code == 503


@pytest.mark.asyncio
async def test_observer_cannot_run_sync_but_can_read_log() -> None:
    repo = _FakeRepo()
    repo.sync_log.append(
        {
            "status": "OK",
            "started_at": datetime.now(UTC),
            "finished_at": None,
            "created": 0,
            "updated": 0,
            "errors": 0,
        }
    )
    app = _build_app(UserRole.OBSERVER, adapter=_FakeAdapter(), repo=repo)
    async with await _client(app) as client:
        post = await client.post(f"/api/cde/projects/{PROJECT_ID}/sync")
        get = await client.get(f"/api/cde/projects/{PROJECT_ID}/sync/log")
        meta = await client.get("/api/cde/meta")
    assert post.status_code == 403
    assert get.status_code == 200
    assert meta.status_code == 200


class TestScheduler:
    def _settings(self, **overrides: Any) -> SimpleNamespace:
        base = dict(
            CDE_ENABLED=True,
            CDE_SOURCE="vitrocad",
            CDE_SYNC_ENABLED=True,
            CDE_SYNC_CRON="0 2 * * *",
            CDE_SYNC_PROJECT_IDS="",
            cde_sync_project_ids=(),
            vitrocad_ready=True,
            VITRO_BASE_URL="https://vitro.example",
            VITRO_USER="u",
            VITRO_PASSWORD="p",
            VITRO_VERIFY_SSL=True,
            cde_streamcad_ready=False,
            SOD_BASE_URL="",
            cde_streamcad_token="",
        )
        base.update(overrides)
        return SimpleNamespace(**base)

    def test_disabled_does_not_start(self) -> None:
        s = CdeSyncScheduler(self._settings(CDE_ENABLED=False))
        s.start()
        assert s.running is False
        s.shutdown()

    def test_not_configured_source_does_not_start(self) -> None:
        s = CdeSyncScheduler(self._settings(vitrocad_ready=False))
        s.start()
        assert s.running is False

    @pytest.mark.asyncio
    async def test_started_and_stopped_with_enabled_settings(self) -> None:
        s = CdeSyncScheduler(self._settings())
        s.start()
        assert s.running is True
        await s._run_once()  # без проектов — просто предупреждение
        s.shutdown()
        assert s.running is False

    def test_build_adapter_fail_closed(self) -> None:
        assert build_cde_adapter(self._settings(CDE_ENABLED=False)) is None
        assert build_cde_adapter(self._settings(CDE_SOURCE="streamcad")) is None
        adapter = build_cde_adapter(self._settings())
        assert adapter is not None and adapter.source == "vitrocad"
