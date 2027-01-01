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
        self.plan_kits: list[dict[str, Any]] = []
        self.plan_drawings: list[dict[str, Any]] = []
        self.plan_upload_log: list[dict[str, Any]] = []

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
        for i, row in enumerate(self.comments):
            if row.id != comment_id:
                continue
            if row.category_version != expected_version:
                return False
            self.comments[i] = CdeCommentRow(
                **{
                    **row.as_dict(),
                    "category": category,
                    "category_user": user,
                    "category_version": expected_version + 1,
                }
            )
            return True
        return False

    async def log_sync(self, entry: dict[str, Any]) -> None:
        self.sync_log.append(entry)

    async def list_sync_log(self, limit: int = 50) -> list[dict[str, Any]]:
        return list(reversed(self.sync_log))[:limit]

    async def load_plan_kits(self) -> list[dict[str, Any]]:
        return list(self.plan_kits)

    async def load_plan_drawings(self) -> list[dict[str, Any]]:
        return list(self.plan_drawings)

    async def upsert_plan_kits(
        self, rows: list[dict[str, Any]], user: str
    ) -> int:
        by_code = {k["code"]: k for k in self.plan_kits}
        for r in rows:
            code = str(r.get("code") or "").strip()
            if not code:
                continue
            prev = by_code.get(code, {})
            merged = {
                "code": code,
                "name": r.get("name") or prev.get("name") or "",
                "discipline": r.get("discipline") or prev.get("discipline") or "",
                "section": r.get("section") or prev.get("section") or "",
                "plan_status": r.get("plan_status") or prev.get("plan_status") or "",
                "due_date": r.get("due_date") or prev.get("due_date"),
                "due_comment": r.get("due_comment") or prev.get("due_comment") or "",
                "updated_at": "now",
                "updated_by": user,
            }
            by_code[code] = merged
        self.plan_kits = sorted(by_code.values(), key=lambda k: k["code"])
        return len(rows)

    async def delete_plan_kits(self, codes: list[str]) -> int:
        drop = set(codes)
        before = len(self.plan_kits)
        self.plan_kits = [k for k in self.plan_kits if k["code"] not in drop]
        self.plan_drawings = [
            d for d in self.plan_drawings if d.get("kit_code") not in drop
        ]
        return before - len(self.plan_kits)

    async def replace_plan_drawings_for_kits(
        self, rows: list[dict[str, Any]], user: str
    ) -> int:
        codes = {str(r["kit_code"]).strip() for r in rows if r.get("kit_code")}
        self.plan_drawings = [
            d for d in self.plan_drawings if d.get("kit_code") not in codes
        ]
        for r in rows:
            self.plan_drawings.append(
                {
                    "id": len(self.plan_drawings) + 1,
                    "kit_code": r["kit_code"],
                    "sheet_no": r.get("sheet_no") or "",
                    "title": r.get("title") or "",
                    "discipline": r.get("discipline") or "",
                    "section": r.get("section") or "",
                    "qty": int(r.get("qty") or 1),
                    "planned_date": r.get("planned_date"),
                    "source": "excel",
                    "source_file": r.get("source_file") or "",
                    "uploaded_by": user,
                }
            )
        return len(rows)

    async def update_plan_due_dates(
        self, changes: dict[str, str | None], user: str
    ) -> int:
        n = 0
        for k in self.plan_kits:
            if k["code"] in changes:
                k["due_date"] = changes[k["code"]]
                k["updated_by"] = user
                n += 1
        return n

    async def clear_plan(self) -> None:
        self.plan_kits = []
        self.plan_drawings = []

    async def log_plan_upload(self, entry: dict[str, Any]) -> None:
        self.plan_upload_log.append(entry)

    async def list_plan_upload_log(
        self, limit: int = 30
    ) -> list[dict[str, Any]]:
        return list(reversed(self.plan_upload_log))[:limit]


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


def _seeded_repo() -> _FakeRepo:
    repo = _FakeRepo()
    repo.sheets = [
        CdeSheetRow.from_mapping(
            {
                "id": 5,
                "leaf": "АТ-РД-КЖ1-С-00-1.1.pdf",
                "discipline": "02_КР",
                "section": "КР",
                "complex": "АТ-РД-КЖ1-С-00",
                "status": "B",
                "status_date": "2026-01-01",
                "sheet_number": "1.1",
                "name": "Лист 1",
                "revision": "1.0",
            }
        ),
        CdeSheetRow.from_mapping(
            {
                "id": 6,
                "leaf": "АТ-РД-ОВ1-С-00-1.1.pdf",
                "discipline": "03_ЭС",
                "section": "ЭС",
                "complex": "АТ-РД-ОВ1-С-00",
                "status": "B",
                "status_date": "2026-01-02",
                "sheet_number": "1.1",
                "name": "Лист 2",
                "revision": "1.0",
            }
        ),
    ]
    repo.comments = [
        CdeCommentRow.from_mapping(
            {
                "id": 10,
                "doc_id": 5,
                "comment": "Замечание по кабелю",
                "status": "Новое",
                "author": "Иванов",
                "created": "2026-01-10",
                "category_version": 0,
            }
        ),
        CdeCommentRow.from_mapping(
            {
                "id": 11,
                "doc_id": 6,
                "comment": "Замечание по освещению",
                "status": "Выполнено",
                "author": "Петров",
                "created": "2026-01-05",
                "fix_date": "2026-01-20",
                "category_version": 0,
            }
        ),
    ]
    return repo


@pytest.mark.asyncio
async def test_comments_registry_filters_search_and_pagination() -> None:
    repo = _seeded_repo()
    app = _build_app(repo=repo)
    async with await _client(app) as client:
        all_resp = await client.get(f"/api/cde/projects/{PROJECT_ID}/comments")
        cplx = await client.get(
            f"/api/cde/projects/{PROJECT_ID}/comments",
            params={"complex": "АТ-РД-КЖ1-С-00"},
        )
        status = await client.get(
            f"/api/cde/projects/{PROJECT_ID}/comments",
            params={"status": "Новое"},
        )
        search = await client.get(
            f"/api/cde/projects/{PROJECT_ID}/comments",
            params={"q": "kж1"},  # латинская k вместо кириллической к
        )
        page1 = await client.get(
            f"/api/cde/projects/{PROJECT_ID}/comments",
            params={"page": 1, "page_size": 1},
        )
        page2 = await client.get(
            f"/api/cde/projects/{PROJECT_ID}/comments",
            params={"page": 2, "page_size": 1},
        )
    assert all_resp.status_code == 200
    assert all_resp.json()["total"] == 2
    assert cplx.json()["total"] == 1
    assert cplx.json()["items"][0]["id"] == 10
    assert status.json()["total"] == 1
    assert status.json()["items"][0]["id"] == 10
    assert search.json()["total"] >= 1
    assert any(i["id"] == 10 for i in search.json()["items"])
    assert page1.json()["total"] == 2 and len(page1.json()["items"]) == 1
    assert page2.json()["total"] == 2 and len(page2.json()["items"]) == 1
    assert page1.json()["items"][0]["id"] != page2.json()["items"][0]["id"]


@pytest.mark.asyncio
async def test_filter_options() -> None:
    repo = _seeded_repo()
    app = _build_app(repo=repo)
    async with await _client(app) as client:
        resp = await client.get(f"/api/cde/projects/{PROJECT_ID}/filters")
    assert resp.status_code == 200
    data = resp.json()
    codes = [d["code"] for d in data["disciplines"]]
    assert "02_КР" in codes and "03_ЭС" in codes
    assert "АТ-РД-КЖ1-С-00" in data["complexes"]
    assert len(data["categories"]) == 4
    assert "marks" in data and "locations" in data


@pytest.mark.asyncio
async def test_category_update_optimistic_lock_and_validation() -> None:
    repo = _seeded_repo()
    app = _build_app(repo=repo)
    url = f"/api/cde/projects/{PROJECT_ID}/comments/10/category"
    async with await _client(app) as client:
        ok = await client.patch(
            url,
            json={"category": "Принято/корректное", "version": 0},
        )
        conflict = await client.patch(
            url,
            json={"category": "Принято/корректное", "version": 0},
        )
        invalid = await client.patch(
            url,
            json={"category": "Нет такой категории", "version": 1},
        )
    assert ok.status_code == 200, ok.text
    assert ok.json()["category_version"] == 1
    assert conflict.status_code == 409
    assert invalid.status_code == 422
    assert repo.comments[0].category == "Принято/корректное"


@pytest.mark.asyncio
async def test_observer_cannot_update_category_but_can_read_registry() -> None:
    repo = _seeded_repo()
    app = _build_app(UserRole.OBSERVER, repo=repo)
    async with await _client(app) as client:
        patch = await client.patch(
            f"/api/cde/projects/{PROJECT_ID}/comments/10/category",
            json={"category": "Принято/корректное", "version": 0},
        )
        lst = await client.get(f"/api/cde/projects/{PROJECT_ID}/comments")
        opts = await client.get(f"/api/cde/projects/{PROJECT_ID}/filters")
    assert patch.status_code == 403
    assert lst.status_code == 200
    assert opts.status_code == 200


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

    @pytest.mark.asyncio
    async def test_no_full_on_start_job_by_default(self) -> None:
        s = CdeSyncScheduler(self._settings())
        s.start()
        try:
            assert s.running is True
            job_ids = {job.id for job in s._scheduler.get_jobs()}
            assert "cde_sync_cron" in job_ids
            assert "cde_sync_start_full" not in job_ids
        finally:
            s.shutdown()

    @pytest.mark.asyncio
    async def test_full_on_start_schedules_full_sync(self) -> None:
        """CDE_SYNC_FULL_ON_START=True → разовая полная догонка сразу при старте."""
        import asyncio

        calls: list[str] = []

        async def spy(mode: str = "incremental") -> None:
            calls.append(mode)

        s = CdeSyncScheduler(
            self._settings(
                CDE_SYNC_FULL_ON_START=True,
                cde_sync_project_ids=("00000000-0000-0000-0000-000000000001",),
            )
        )
        s._run_once = spy  # type: ignore[method-assign]
        s.start()
        try:
            assert s.running is True
            job_ids = {job.id for job in s._scheduler.get_jobs()}
            assert "cde_sync_start_full" in job_ids
            for _ in range(100):
                if calls:
                    break
                await asyncio.sleep(0.02)
            assert "full" in calls
        finally:
            s.shutdown()


@pytest.mark.asyncio
async def test_analytics_summary_has_five_sections() -> None:
    repo = _seeded_repo()
    app = _build_app(repo=repo)
    async with await _client(app) as client:
        resp = await client.get(f"/api/cde/projects/{PROJECT_ID}/analytics/summary")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert set(body) == {"scale", "sheets", "ours", "customer", "categories"}
    assert body["scale"]["total_all"] == 2
    assert body["scale"]["completed"] == 1
    assert body["sheets"]["total"] == 2
    assert body["ours"]["total"] == 1
    assert body["ours"]["new"] == 1
    assert body["customer"]["total"] == 1
    assert body["categories"]["total"] == 1
    assert body["categories"]["none"] == 1


@pytest.mark.asyncio
async def test_analytics_summary_respects_filters() -> None:
    repo = _seeded_repo()
    app = _build_app(repo=repo)
    async with await _client(app) as client:
        resp = await client.get(
            f"/api/cde/projects/{PROJECT_ID}/analytics/summary",
            params={"discipline": "02_КР"},
        )
    body = resp.json()
    assert resp.status_code == 200
    assert body["scale"]["total_all"] == 1
    assert body["sheets"]["total"] == 1
    assert body["ours"]["total"] == 1
    assert body["customer"]["total"] == 0


@pytest.mark.asyncio
async def test_analytics_dynamics_months() -> None:
    repo = _seeded_repo()
    app = _build_app(repo=repo)
    async with await _client(app) as client:
        resp = await client.get(
            f"/api/cde/projects/{PROJECT_ID}/analytics/dynamics"
        )
    assert resp.status_code == 200
    months = {m["month"]: m for m in resp.json()["months"]}
    assert months["2026-01"]["created"] == 2
    assert months["2026-01"]["answers"] == 1
    # «Закрыто» не пришло — замечаний с ним нет
    assert months["2026-01"]["closed"] == 0


@pytest.mark.asyncio
async def test_analytics_authors_and_deadlines() -> None:
    repo = _seeded_repo()
    app = _build_app(repo=repo)
    async with await _client(app) as client:
        authors = await client.get(
            f"/api/cde/projects/{PROJECT_ID}/analytics/authors"
        )
        deadlines = await client.get(
            f"/api/cde/projects/{PROJECT_ID}/analytics/deadlines"
        )
    assert authors.status_code == 200
    items = {i["author"]: i for i in authors.json()["items"]}
    assert items["Иванов"]["total"] == 1
    assert items["Петров"]["total"] == 1
    assert authors.json()["total_authors"] == 2

    assert deadlines.status_code == 200
    data = deadlines.json()
    assert set(data["our_buckets"]) == {"≤10", "10–30", "30–90", ">90"}
    assert set(data["customer_buckets"]) == {"≤10", "10–30", "30–90", ">90"}
    assert sum(data["sheet_groups"].values()) == 2
    assert "our_overdue" in data and "customer_overdue" in data


@pytest.mark.asyncio
async def test_observer_can_read_analytics() -> None:
    repo = _seeded_repo()
    app = _build_app(UserRole.OBSERVER, repo=repo)
    async with await _client(app) as client:
        for suffix in ("summary", "dynamics", "authors", "deadlines"):
            resp = await client.get(
                f"/api/cde/projects/{PROJECT_ID}/analytics/{suffix}"
            )
            assert resp.status_code == 200, suffix
