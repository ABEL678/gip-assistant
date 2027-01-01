"""Тесты CDE-tracker: адаптеры источников (Витрокад/СОД) и сервис синхронизации."""

from __future__ import annotations

import uuid
from typing import Any

import httpx
import pytest

from backend.src.adapters.cde.streamcad_adapter import StreamCadAdapter
from backend.src.adapters.cde.vitrocad_adapter import (
    ATP_WORK,
    GIS_WORK,
    LIST_AUTHORS,
    LIST_COMMENT_STATUSES,
    LIST_COMMENTS,
    LIST_DOC_STATUSES,
    LIST_DOCS,
    SourceFetchError,
    SourceNotConfiguredError,
    VitroSharePointAdapter,
    _collect_single_registry_pdfs,
    is_single_registry_pdf,
    normalize_complex,
    parse_path,
)
from backend.src.domain.cde.entities import CdeCommentRow, CdeKitRow, CdeSheetRow
from backend.src.domain.cde.ports import CdeRepository
from backend.src.domain.cde.source_port import SourceAdapter, SourceSnapshot
from backend.src.domain.services.cde_sync_service import CdeSyncService


class InMemoryCdeRepository(CdeRepository):
    """In-memory реализация CdeRepository для тестов синхронизации."""

    def __init__(self, project_id: uuid.UUID) -> None:
        self.project_id = project_id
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
        existing = {r.id for r in self.sheets}
        created = sum(1 for r in rows if r.id not in existing)
        self.sheets = rows
        return created, len(rows) - created

    async def save_comments(self, rows: list[CdeCommentRow]) -> tuple[int, int]:
        existing = {r.id for r in self.comments}
        created = sum(1 for r in rows if r.id not in existing)
        self.comments = rows
        return created, len(rows) - created

    async def save_kits(self, rows: list[CdeKitRow]) -> tuple[int, int]:
        existing = {r.code for r in self.kits}
        created = sum(1 for r in rows if r.code not in existing)
        self.kits = rows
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
        return self.sync_log[-limit:]

    # План выдачи (этап 7): для тестов синхронизации достаточно пустых списков
    async def load_plan_kits(self) -> list[dict[str, Any]]:
        return []

    async def load_plan_drawings(self) -> list[dict[str, Any]]:
        return []

    async def upsert_plan_kits(self, rows, user: str) -> int:
        return 0

    async def delete_plan_kits(self, codes: list[str]) -> int:
        return 0

    async def replace_plan_drawings_for_kits(self, rows, user: str) -> int:
        return 0

    async def update_plan_due_dates(
        self, changes: dict[str, str | None], user: str
    ) -> int:
        return 0

    async def clear_plan(self) -> None:
        return None

    async def log_plan_upload(self, entry: dict[str, Any]) -> None:
        return None

    async def list_plan_upload_log(
        self, limit: int = 30
    ) -> list[dict[str, Any]]:
        return []


class TestParsePath:
    def test_atp_path(self) -> None:
        path = ATP_WORK + "/02_КР/АТ-РД-КЖ1-С-00"
        disc, sec, comp = parse_path(path)
        assert disc == "02_КР"
        assert sec == ""
        assert comp == "АТ-РД-КЖ1-С-00"

    def test_atp_path_with_section(self) -> None:
        path = ATP_WORK + "/02_КР/Раздел1/АТ-РД-КЖ1-С-00"
        disc, sec, comp = parse_path(path)
        assert disc == "02_КР"
        assert sec == "Раздел1"
        assert comp == "АТ-РД-КЖ1-С-00"

    def test_gis_path(self) -> None:
        path = GIS_WORK + "/ГИС-РД-СБ-ООС-С-00"
        disc, _sec, comp = parse_path(path)
        assert disc == "ГИС"
        assert comp == "ГИС-РД-СБ-ООС-С-00"

    def test_outside_work_returns_empty(self) -> None:
        assert parse_path("/other/path") == ("", "", "")


class TestNormalizeAndRegistryPdf:
    def test_normalize_complex(self) -> None:
        assert normalize_complex(" ат-рд-ов2-c-00 ") == "АТ-РД-ОВ2-С-00"

    def test_single_registry_pdf(self) -> None:
        assert is_single_registry_pdf("Р-381.pdf")
        assert not is_single_registry_pdf("Р-3.5.pdf")
        assert not is_single_registry_pdf("р-381.pdf")

    def test_collect_registry_pdfs(self) -> None:
        folder = ATP_WORK + "/02_КР/АТ-РД-КЖ1-С-00"
        raw = [
            {
                "FileLeafRef": "Р-381.pdf",
                "FileDirRef": folder,
                "Id": 1,
                "UniqueId": "g1",
            }
        ]
        found = _collect_single_registry_pdfs(raw)
        assert len(found) == 1
        # если в папке есть обычный РД-файл — одиночный реестровый не берётся
        raw.append(
            {
                "FileLeafRef": "АТ-РД-КЖ1-С-00-1.1.pdf",
                "FileDirRef": folder,
                "Id": 2,
                "UniqueId": "g2",
            }
        )
        assert _collect_single_registry_pdfs(raw) == []


class _FakeVitro(VitroSharePointAdapter):
    """Стаб SharePoint-выдачи без сети: те же вызовы, данные из словаря."""

    def __init__(self, data: dict[tuple[str, str | None], list[dict]]) -> None:
        super().__init__(base_url="https://vitro.example", user="u", password="p")
        self._data = data

    def _fetch_all(
        self, base, guid, select, flt=None, page_size=5000, max_items=0
    ) -> list[dict]:
        return list(self._data.get((guid, flt), []))


class TestVitroAdapter:
    def test_not_configured(self) -> None:
        adapter = VitroSharePointAdapter(base_url="", user="", password="")
        with pytest.raises(SourceNotConfiguredError):
            adapter.ensure_configured()

    @pytest.mark.asyncio
    async def test_fetch_snapshot_maps_rows(self) -> None:
        work_flt = (
            f"startswith(FileDirRef, '{ATP_WORK}/') and substringof('.pdf', FileLeafRef)"
        )
        work_flt_gis = (
            f"startswith(FileDirRef, '{GIS_WORK}/') and substringof('.pdf', FileLeafRef)"
        )
        complexes_flt = f"startswith(FileDirRef, '{ATP_WORK}/')"
        data: dict[tuple[str, str | None], list[dict]] = {
            (LIST_DOC_STATUSES, None): [{"Id": 1, "Title": "B"}],
            (LIST_COMMENT_STATUSES, None): [{"Id": 1, "Title": "Новое"}],
            (LIST_AUTHORS, None): [{"Id": 1, "Title": "Иванов"}],
            (LIST_DOCS, complexes_flt): [],
            (LIST_DOCS, work_flt): [
                {
                    "Id": 5,
                    "UniqueId": "guid-5",
                    "OData__UIVersionString": "2.0",
                    "FileLeafRef": "АТ-РД-КЖ1-С-00-1.1.pdf",
                    "FileDirRef": ATP_WORK + "/02_КР/АТ-РД-КЖ1-С-00",
                    "VitroBaseStatus": 1,
                    "VitroBaseDocumentRevision": "1.0",
                    "VitroBaseFullName": "Лист 1",
                    "VitroBaseStatusDate": "2026-01-01T00:00:00Z",
                    "VitroBaseDocSheetNumber": "1.1",
                    "VitroBaseSendDate": None,
                    "VitroBaseWorkflowId": 7,
                }
            ],
            (LIST_DOCS, work_flt_gis): [],
            (LIST_COMMENTS, None): [
                {
                    "Id": 10,
                    "VitroBaseLibraryItemId": 5,
                    "VitroBaseCommentNote": "Замечание",
                    "VitroBaseCommentStatus": 1,
                    "VitroBaseCommentAuthor": 1,
                    "Created": "2026-01-02T00:00:00Z",
                    "VitroBaseCommentFixDate": None,
                    "VitroBaseLibraryItemGroupNum": 1.0,
                    "VitroBaseLibraryItemGroupId": "grp-1",
                }
            ],
        }
        adapter = _FakeVitro(data)
        snap = await adapter.fetch_snapshot()
        assert snap.source == "vitrocad"
        assert snap.insecure_tls is False
        assert len(snap.sheets) == 1
        sheet = snap.sheets[0]
        assert sheet["complex"] == "АТ-РД-КЖ1-С-00"
        assert sheet["status"] == "B"
        assert sheet["vitro_guid"] == "guid-5"
        assert len(snap.comments) == 1
        assert snap.comments[0]["status"] == "Новое"
        assert snap.comments[0]["author"] == "Иванов"
        assert snap.comments[0]["group_id"] == "grp-1"

    def test_insecure_tls_flag(self) -> None:
        adapter = VitroSharePointAdapter(
            base_url="https://x", user="u", password="p", verify_ssl=False
        )
        assert adapter.insecure_tls is True


class TestStreamCadAdapter:
    @pytest.mark.asyncio
    async def test_contract_with_mock_transport(self) -> None:
        seen_urls: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen_urls.append(str(request.url))
            assert request.headers["Authorization"] == "Bearer tok"
            if request.url.path.endswith("/cde/documents/"):
                return httpx.Response(
                    200,
                    json=[
                        {
                            "id": 5,
                            "leaf": "АТ-РД-КЖ1-С-00-1.1.pdf",
                            "complex": "ат-рд-кж1-с-00",
                            "discipline": "02_КР",
                            "status": "B",
                            "sheet_number": "1.1",
                            "status_date": "2026-01-01",
                            "revision": "1.0",
                            "vitro_guid": "guid-5",
                        }
                    ],
                )
            if request.url.path.endswith("/cde/comments/"):
                return httpx.Response(
                    200,
                    json={
                        "results": [
                            {
                                "id": 10,
                                "doc_id": 5,
                                "comment": "Замечание",
                                "status": "Новое",
                                "author": "Иванов",
                                "created": "2026-01-02",
                            }
                        ]
                    },
                )
            if request.url.path.endswith("/cde/complexes/"):
                return httpx.Response(
                    200,
                    json=[{"code": "ат-рд-кж1-с-00", "name": "КЖ", "discipline": "02_КР"}],
                )
            return httpx.Response(404, json={"detail": "not found"})

        adapter = StreamCadAdapter(
            base_url="https://sod.example/api/v1",
            token="tok",
            transport=httpx.MockTransport(handler),
        )
        snap = await adapter.fetch_snapshot()
        assert snap.source == "streamcad"
        assert snap.sheets[0]["complex"] == "АТ-РД-КЖ1-С-00"
        assert snap.comments[0]["status"] == "Новое"
        assert snap.kits[0]["code"] == "АТ-РД-КЖ1-С-00"
        assert all("/cde/" in u for u in seen_urls)

    @pytest.mark.asyncio
    async def test_401_raises_source_error(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(401, json={"detail": "unauthorized"})

        adapter = StreamCadAdapter(
            base_url="https://sod.example/api/v1",
            token="bad",
            transport=httpx.MockTransport(handler),
        )
        with pytest.raises(SourceFetchError):
            await adapter.fetch_snapshot()

    @pytest.mark.asyncio
    async def test_not_configured(self) -> None:
        adapter = StreamCadAdapter(base_url="", token="")
        with pytest.raises(SourceFetchError):
            await adapter.fetch_snapshot()


class _FakeAdapter(SourceAdapter):
    source = "vitrocad"

    def __init__(self, snapshot: SourceSnapshot | None = None, error: Exception | None = None):
        self._snapshot = snapshot
        self._error = error

    async def fetch_snapshot(self) -> SourceSnapshot:
        if self._error:
            raise self._error
        assert self._snapshot is not None
        return self._snapshot


class TestSyncService:
    @pytest.mark.asyncio
    async def test_successful_sync_writes_log(self) -> None:
        repo = InMemoryCdeRepository(uuid.uuid4())
        snapshot = SourceSnapshot(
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
        svc = CdeSyncService(repo, _FakeAdapter(snapshot))
        entry = await svc.run()
        assert entry["status"] == "OK"
        assert entry["created"] == 3
        assert entry["changed"] is True
        assert len(repo.sync_log) == 1
        assert repo.sync_log[0]["status"] == "OK"
        assert len(repo.sheets) == 1
        assert len(repo.comments) == 1
        assert len(repo.kits) == 1

    @pytest.mark.asyncio
    async def test_source_error_keeps_data_and_logs(self) -> None:
        repo = InMemoryCdeRepository(uuid.uuid4())
        svc = CdeSyncService(repo, _FakeAdapter(error=SourceFetchError("сеть")))
        entry = await svc.run()
        assert entry["status"] == "ERROR"
        assert entry["errors"] == 1
        assert "сеть" in entry["message"]
        assert len(repo.sync_log) == 1
        assert repo.sheets == []
        assert repo.comments == []

    @pytest.mark.asyncio
    async def test_insecure_tls_warning_in_log(self) -> None:
        repo = InMemoryCdeRepository(uuid.uuid4())
        snapshot = SourceSnapshot(insecure_tls=True, source="vitrocad")
        svc = CdeSyncService(repo, _FakeAdapter(snapshot))
        entry = await svc.run()
        assert entry["insecure_tls"] is True
        assert repo.sync_log[0]["insecure_tls"] is True
