"""StreamCadAdapter — целевой источник данных СОД «Стрим-кад» (Q1).

REST-критерий по аналогии с Витрокадом (docs/specs/CDE_TRACKER_SOURCE_CONTRACT.md):
те же пять ресурсов (статусы документов, статусы замечаний, авторы, документы,
замечания, комплекты), те же поля и внешние идентификаторы. Токен и адрес —
общие с К7-клиентом (`SOD_BASE_URL`, `SOD_AGENT_BUILDER_TOKEN`), только backend.
Инкрементальная выборка — query-параметр `updated_since`.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import httpx

from backend.src.adapters.cde.vitrocad_adapter import SourceFetchError
from backend.src.domain.cde.source_port import SourceAdapter, SourceSnapshot
from backend.src.domain.cde.vitro_core.sheets import normalize_kit_code

_SHEET_FIELDS = (
    "id",
    "leaf",
    "discipline",
    "section",
    "complex",
    "status",
    "revision",
    "dir_ref",
    "name",
    "status_date",
    "sheet_number",
    "vitro_guid",
    "vitro_version",
    "send_date",
    "workflow_id",
)

_COMMENT_FIELDS = (
    "id",
    "doc_id",
    "comment",
    "status",
    "author",
    "created",
    "fix_date",
    "category",
    "category_date",
    "category_user",
    "category_version",
    "category_updated_at",
    "vitro_group_num",
    "vitro_group_id",
)


class StreamCadAdapter(SourceAdapter):
    """Данные CDE-tracker из СОД «Стрим-кад» по REST (аналог Витрокада)."""

    source = "streamcad"

    def __init__(
        self,
        *,
        base_url: str,
        token: str,
        timeout: float = 30.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = (base_url or "").rstrip("/")
        self._token = (token or "").strip()
        self._timeout = timeout
        self._transport = transport

    def ensure_configured(self) -> None:
        if not self._base_url or not self._token:
            raise SourceFetchError(
                "Источник СОД не настроен: задайте SOD_BASE_URL и токен СОД"
            )

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/json",
        }

    async def _get(self, client: httpx.AsyncClient, path: str, **params: Any) -> Any:
        url = f"{self._base_url}/{path.lstrip('/')}"
        try:
            resp = await client.get(url, headers=self._headers(), params=params or None)
        except httpx.HTTPError as exc:
            raise SourceFetchError(f"СОД недоступен: {exc}") from exc
        if resp.status_code in (401, 403):
            raise SourceFetchError(
                "Проблема доступа к СОД: проверьте токен и scope (CDE-данные)"
            )
        if resp.status_code >= 400:
            raise SourceFetchError(
                f"СОД вернул ошибку {resp.status_code} на {path}"
            )
        try:
            return resp.json()
        except ValueError as exc:
            raise SourceFetchError(f"СОД вернул не JSON на {path}") from exc

    @staticmethod
    def _items(payload: Any) -> list[dict[str, Any]]:
        if isinstance(payload, list):
            return [x for x in payload if isinstance(x, dict)]
        if isinstance(payload, dict):
            for key in ("results", "items", "data"):
                val = payload.get(key)
                if isinstance(val, list):
                    return [x for x in val if isinstance(x, dict)]
        return []

    def _normalize_sheet(self, row: dict[str, Any]) -> dict[str, Any]:
        out = {k: row.get(k) for k in _SHEET_FIELDS}
        if out.get("complex"):
            out["complex"] = normalize_kit_code(out["complex"])
        return out

    def _normalize_comment(self, row: dict[str, Any]) -> dict[str, Any]:
        out = {k: row.get(k) for k in _COMMENT_FIELDS}
        # совместимость с полями vitro-tracker (group_num / group_id)
        out["group_num"] = row.get("vitro_group_num")
        out["group_id"] = row.get("vitro_group_id")
        return out

    async def fetch_snapshot(
        self, *, updated_since: str | None = None
    ) -> SourceSnapshot:
        self.ensure_configured()
        params = {"updated_since": updated_since} if updated_since else {}
        async with httpx.AsyncClient(
            timeout=self._timeout, transport=self._transport
        ) as client:
            docs_payload = await self._get(client, "cde/documents/", **params)
            comments_payload = await self._get(client, "cde/comments/", **params)
            kits_payload = await self._get(client, "cde/complexes/", **params)

        sheets = [self._normalize_sheet(r) for r in self._items(docs_payload)]
        comments = [self._normalize_comment(r) for r in self._items(comments_payload)]
        kits = [
            {
                "code": normalize_kit_code(r.get("code") or ""),
                "name": r.get("name"),
                "discipline": r.get("discipline"),
            }
            for r in self._items(kits_payload)
        ]
        return SourceSnapshot(
            sheets=sheets,
            comments=comments,
            kits=kits,
            insecure_tls=False,
            source=self.source,
        )

    @staticmethod
    def now_iso() -> str:
        return datetime.now(UTC).isoformat()
