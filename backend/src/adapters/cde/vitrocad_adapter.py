"""VitroSharePointAdapter — legacy-источник Витрокад (SharePoint/VitroCAD).

Порт `vitro/sharepoint.py` + `vitro/sync.py` из vitro-tracker 1:1:
ТЕ ЖЕ подключения (NTLM `VITRO_USER`/`VITRO_PASSWORD` к `VITRO_BASE_URL/okhta`,
проверка TLS по `VITRO_VERIFY_SSL`, заголовок `Accept: application/json;odata=verbose`),
те же списки, поля, фильтры и дедупликация. Только чтение.

Если подключение не задано (нет адреса/учётных данных) — адаптер
поднимает `SourceNotConfiguredError` (синхронизация завершится ошибкой
в `sync_log`, данные в БД не меняются).
"""

from __future__ import annotations

import re
from typing import Any

from backend.src.domain.cde.source_port import SourceAdapter, SourceSnapshot
from backend.src.domain.cde.vitro_core.sheets import looks_like_rd_code
from backend.src.domain.cde.vitro_core.text_utils import clean_leaf_key

# ---------------------------------------------------------------------------
#  Списки SharePoint (те же GUID, что в vitro-tracker)
# ---------------------------------------------------------------------------
LIST_DOCS = "0ef108b5-50ea-4dfe-a70f-f7714e4c47b0"
LIST_COMMENTS = "1cbbafc5-1d8d-423a-a417-eec9a41859de"
LIST_COMMENT_STATUSES = "4eb52759-616f-4541-b41e-602a03079247"
LIST_AUTHORS = "28e41ba2-1a23-4b2d-aa05-55a203388a61"
LIST_DOC_STATUSES = "a00854d8-6130-4f26-89ea-6f4f940350e3"

# Корневые пути (как в vitro-tracker)
ATP_ROOT = "/okhta/DocProjectLib/01_РД/02_АТП"
ATP_WORK = ATP_ROOT + "/01_В процессе"
GIS_ROOT = "/okhta/DocProjectLib/01_РД/02_ГИС"
GIS_WORK = GIS_ROOT + "/01_В процессе"

_EXCLUDED_MARKERS = (
    "TECT",
    "ТЕСТ",
    "TEST",
    "_PRPDF_",
    "_EXPPDF_",
    "_PRPDF.",
    "_EXPPDF.",
    "_BACKUP",
    "_OLD",
    "_TRASH",
    "~$",
    "АННУЛИРОВАН",
    "АРХИВ",
    "ARCHIVE",
)

_EXCLUDED_LEAFS: set[str] = set()

_HEADERS = {"Accept": "application/json;odata=verbose"}

# Нормализация комплекта (та же таблица, что в vitro/sharepoint.py)
_LAT2CYR_PARTIAL = {
    "A": "А",
    "B": "В",
    "C": "С",
    "E": "Е",
    "H": "Н",
    "K": "К",
    "M": "М",
    "O": "О",
    "P": "Р",
    "T": "Т",
    "X": "Х",
    "Y": "У",
}


class SourceNotConfiguredError(RuntimeError):
    """Источник не настроен (нет адреса или учётных данных)."""


class SourceFetchError(RuntimeError):
    """Ошибка получения данных источника (сеть/HTTP)."""


def normalize_complex(code: str) -> str:
    """Нормализация шифра комплекта как в vitro/sharepoint.py."""
    if not code:
        return ""
    s = code.replace("\u00a0", " ").strip()
    chars = []
    for ch in s:
        up = ch.upper()
        if up in _LAT2CYR_PARTIAL:
            cyr = _LAT2CYR_PARTIAL[up]
            chars.append(cyr if ch.isupper() else cyr.lower())
        else:
            chars.append(ch)
    return "".join(chars).upper().strip()


def parse_path(file_dir_ref: str) -> tuple[str, str, str]:
    """Определить (дисциплина, раздел, комплект) по пути папки — порт vitro."""
    work_prefixes = (ATP_WORK + "/", GIS_WORK + "/")
    if not file_dir_ref or not any(file_dir_ref.startswith(p) for p in work_prefixes):
        return ("", "", "")
    is_gis = file_dir_ref.startswith(GIS_WORK + "/")
    rel = file_dir_ref
    for prefix in work_prefixes:
        if file_dir_ref.startswith(prefix):
            rel = file_dir_ref[len(prefix):].strip("/")
            break
    parts = [p for p in rel.split("/") if p]
    if not parts:
        return ("", "", "")
    complex_idx = next(
        (i for i in range(len(parts)) if looks_like_rd_code(parts[i])),
        None,
    )
    if complex_idx is None:
        discipline = "ГИС" if is_gis else parts[0]
        return (discipline, "/".join(parts[1:]), "")
    discipline = "ГИС" if is_gis else parts[0]
    section = "/".join(parts[1:complex_idx]) if complex_idx > 1 else ""
    return (discipline, section, parts[complex_idx])


def _is_excluded(file_dir_ref: str, file_leaf_ref: str) -> bool:
    combined = (file_dir_ref or "") + "/" + (file_leaf_ref or "")
    upper = combined.upper()
    if any(m in upper for m in _EXCLUDED_MARKERS):
        return True
    return (file_leaf_ref or "").upper() in _EXCLUDED_LEAFS


# Патч 22.16: одиночный реестровый PDF «Р-NNN.pdf»
_SINGLE_REGISTRY_PDF_STEM_PATTERN = re.compile(r"^Р-\d+$")
_REGISTRY_SERVICE_DIR_MARKERS = ("НА УДАЛЕНИЕ",)


def is_single_registry_pdf(leaf: str) -> bool:
    s = (leaf or "").strip()
    stem, dot, ext = s.rpartition(".")
    if not dot or ext.lower() != "pdf":
        return False
    return bool(_SINGLE_REGISTRY_PDF_STEM_PATTERN.match(stem))


def _registry_dir_is_service(dir_ref: str) -> bool:
    upper = (dir_ref or "").upper()
    return any(m in upper for m in _REGISTRY_SERVICE_DIR_MARKERS)


def _collect_single_registry_pdfs(raw: list[dict]) -> list[dict]:
    by_dir: dict[str, list[dict]] = {}
    for it in raw:
        leaf = (it.get("FileLeafRef") or "").strip()
        dir_ref = (it.get("FileDirRef") or "").strip()
        if not leaf.lower().endswith(".pdf"):
            continue
        if _is_excluded(dir_ref, leaf):
            continue
        by_dir.setdefault(dir_ref, []).append(it)
    result: list[dict] = []
    for dir_ref, items in by_dir.items():
        folder_name = dir_ref.rstrip("/").rsplit("/", 1)[-1]
        if not looks_like_rd_code(folder_name):
            continue
        if _registry_dir_is_service(dir_ref):
            continue
        has_rd_sibling = any(
            looks_like_rd_code((x.get("FileLeafRef") or "").strip())
            for x in items
        )
        if has_rd_sibling:
            continue
        for x in items:
            if is_single_registry_pdf((x.get("FileLeafRef") or "").strip()):
                result.append(x)
    return result


class VitroSharePointAdapter(SourceAdapter):
    """Витрокад/SharePoint: read-only, те же подключения, что в vitro-tracker."""

    source = "vitrocad"

    def __init__(
        self,
        *,
        base_url: str,
        user: str,
        password: str,
        verify_ssl: bool = True,
        timeout: float = 180.0,
    ) -> None:
        self._base_url = (base_url or "").rstrip("/")
        self._user = user or ""
        self._password = password or ""
        self._verify_ssl = bool(verify_ssl)
        self._timeout = timeout
        self._okhta_url = self._base_url + "/okhta" if self._base_url else ""

    @property
    def insecure_tls(self) -> bool:
        return not self._verify_ssl

    @property
    def okhta_url(self) -> str:
        return self._okhta_url

    def ensure_configured(self) -> None:
        if not self._base_url or not self._user:
            raise SourceNotConfiguredError(
                "Витрокад-источник не настроен: задайте VITRO_BASE_URL и VITRO_USER"
            )

    # ---------- HTTP ----------

    def _auth(self):
        from requests_ntlm import HttpNtlmAuth

        return HttpNtlmAuth(self._user, self._password)

    def _get(self, url: str, params: dict | None = None) -> dict:
        import requests

        try:
            r = requests.get(
                url,
                auth=self._auth(),
                headers=_HEADERS,
                params=params,
                verify=self._verify_ssl,
                timeout=self._timeout,
            )
            r.raise_for_status()
            return r.json()
        except Exception as exc:  # noqa: BLE001
            raise SourceFetchError(f"Ошибка Витрокад-источника: {exc}") from exc

    def _items_url(self, base: str, guid: str) -> str:
        return f"{base}/_api/web/lists(guid'{guid}')/items"

    def _fetch_all(
        self,
        base: str,
        guid: str,
        select: list[str],
        flt: str | None = None,
        page_size: int = 5000,
        max_items: int = 0,
    ) -> list[dict[str, Any]]:
        url = self._items_url(base, guid)
        params: dict[str, str] = {"$select": ",".join(select), "$top": str(page_size)}
        if flt:
            params["$filter"] = flt
        out: list[dict] = []
        next_url: str | None = url
        next_params: dict | None = params
        while next_url:
            data = self._get(next_url, next_params)
            d = data.get("d", {})
            out.extend(d.get("results", []))
            if max_items and len(out) >= max_items:
                return out[:max_items]
            next_url = d.get("__next")
            next_params = None
        return out

    # ---------- Справочники ----------

    def fetch_doc_statuses(self) -> dict[int, str]:
        raw = self._fetch_all(self._base_url, LIST_DOC_STATUSES, ["Id", "Title"])
        return {r["Id"]: r["Title"] for r in raw}

    def fetch_comment_statuses(self) -> dict[int, str]:
        raw = self._fetch_all(self._base_url, LIST_COMMENT_STATUSES, ["Id", "Title"])
        return {r["Id"]: r["Title"] for r in raw}

    def fetch_authors(self) -> dict[int, str]:
        raw = self._fetch_all(self._base_url, LIST_AUTHORS, ["Id", "Title"])
        return {r["Id"]: r["Title"] for r in raw}

    # ---------- Документы ----------

    def fetch_atp_documents(self, max_items: int = 0) -> list[dict]:
        work_paths = (ATP_WORK, GIS_WORK)
        raw: list[dict] = []
        for wp in work_paths:
            flt = (
                f"startswith(FileDirRef, '{wp}/') "
                f"and substringof('.pdf', FileLeafRef)"
            )
            raw.extend(
                self._fetch_all(
                    self._okhta_url,
                    LIST_DOCS,
                    [
                        "Id",
                        "UniqueId",
                        "OData__UIVersionString",
                        "FileLeafRef",
                        "FileDirRef",
                        "VitroBaseStatus",
                        "VitroBaseDocumentRevision",
                        "VitroBaseFullName",
                        "VitroBaseStatusDate",
                        "VitroBaseDocSheetNumber",
                        "VitroBaseSendDate",
                        "VitroBaseWorkflowId",
                    ],
                    flt=flt,
                    max_items=max_items,
                )
            )
        registry_pdfs = _collect_single_registry_pdfs(raw)
        registry_ids = {id(it) for it in registry_pdfs}
        doc_statuses = self.fetch_doc_statuses()
        seen: dict[str, dict] = {}

        def _version(it: dict) -> int:
            raw_v = it.get("OData__UIVersionString") or ""
            try:
                return int(float(str(raw_v)))
            except (ValueError, TypeError):
                return 1

        for it in raw:
            leaf = (it.get("FileLeafRef") or "").strip()
            dir_ref = it.get("FileDirRef") or ""
            if id(it) in registry_ids:
                continue
            if not looks_like_rd_code(leaf):
                continue
            if _is_excluded(dir_ref, leaf):
                continue
            disc, sec, comp = parse_path(dir_ref)
            if not comp:
                continue
            vitro_version = _version(it)
            record = {
                "id": it.get("Id"),
                "leaf": leaf,
                "discipline": disc,
                "section": sec,
                "complex": normalize_complex(comp),
                "dir_ref": dir_ref,
                "status": doc_statuses.get(it.get("VitroBaseStatus"), ""),
                "revision": it.get("VitroBaseDocumentRevision"),
                "name": it.get("VitroBaseFullName"),
                "status_date": it.get("VitroBaseStatusDate"),
                "sheet_number": it.get("VitroBaseDocSheetNumber"),
                "vitro_guid": it.get("UniqueId"),
                "vitro_version": vitro_version,
                "send_date": it.get("VitroBaseSendDate"),
                "workflow_id": it.get("VitroBaseWorkflowId"),
            }
            if record["complex"] == "АТ-РД-СП-0-00":
                record["discipline"] = "АТ-РД-СП-0-00"
                record["section"] = ""
            guid = record["vitro_guid"]
            if guid:
                existing = seen.get(guid)
                if existing is None or vitro_version >= existing.get("vitro_version", 0):
                    seen[guid] = record

        for it in registry_pdfs:
            leaf = (it.get("FileLeafRef") or "").strip()
            dir_ref = (it.get("FileDirRef") or "").strip()
            folder_name = dir_ref.rstrip("/").rsplit("/", 1)[-1]
            disc, sec, _comp = parse_path(dir_ref)
            vitro_version = _version(it)
            record = {
                "id": it.get("Id"),
                "leaf": leaf[: -len(".pdf")],
                "discipline": disc,
                "section": sec,
                "complex": normalize_complex(folder_name),
                "dir_ref": dir_ref,
                "status": doc_statuses.get(it.get("VitroBaseStatus"), ""),
                "revision": it.get("VitroBaseDocumentRevision"),
                "name": it.get("VitroBaseFullName"),
                "status_date": it.get("VitroBaseStatusDate"),
                "sheet_number": it.get("VitroBaseDocSheetNumber"),
                "vitro_guid": it.get("UniqueId"),
                "vitro_version": vitro_version,
                "send_date": it.get("VitroBaseSendDate"),
                "workflow_id": it.get("VitroBaseWorkflowId"),
            }
            guid = record["vitro_guid"]
            if guid:
                existing = seen.get(guid)
                if existing is None or vitro_version >= existing.get("vitro_version", 0):
                    seen[guid] = record
        return list(seen.values())

    # ---------- Замечания ----------

    def fetch_atp_comments(
        self, doc_ids: set[int] | None = None, max_items: int = 0
    ) -> list[dict]:
        raw = self._fetch_all(
            self._okhta_url,
            LIST_COMMENTS,
            [
                "Id",
                "VitroBaseLibraryItemId",
                "VitroBaseCommentNote",
                "VitroBaseCommentStatus",
                "VitroBaseCommentAuthor",
                "Created",
                "VitroBaseCommentFixDate",
                "VitroBaseLibraryItemGroupNum",
                "VitroBaseLibraryItemGroupId",
            ],
            max_items=max_items,
        )
        if doc_ids is not None:
            raw = [c for c in raw if c.get("VitroBaseLibraryItemId") in doc_ids]
        return raw

    def fetch_comments_enriched(self, doc_ids: set[int]) -> list[dict]:
        statuses = self.fetch_comment_statuses()
        authors = self.fetch_authors()
        comments = self.fetch_atp_comments(doc_ids=doc_ids)
        out = []
        for c in comments:
            out.append(
                {
                    "id": c.get("Id"),
                    "doc_id": c.get("VitroBaseLibraryItemId"),
                    "comment": c.get("VitroBaseCommentNote"),
                    "status": statuses.get(c.get("VitroBaseCommentStatus"), ""),
                    "author": authors.get(c.get("VitroBaseCommentAuthor"), ""),
                    "created": c.get("Created"),
                    "fix_date": c.get("VitroBaseCommentFixDate"),
                    "group_num": c.get("VitroBaseLibraryItemGroupNum"),
                    "group_id": c.get("VitroBaseLibraryItemGroupId"),
                }
            )
        return out

    # ---------- Комплекты ----------

    def fetch_complex_names(self) -> list[dict]:
        raw: list[dict] = []
        for wp in (ATP_WORK, GIS_WORK):
            flt = f"startswith(FileDirRef, '{wp}/')"
            raw.extend(
                self._fetch_all(
                    self._okhta_url,
                    LIST_DOCS,
                    ["Id", "FileLeafRef", "FileDirRef", "VitroBaseFullName"],
                    flt=flt,
                    max_items=0,
                )
            )
        pdf_files = []
        folders = []
        for it in raw:
            leaf = (it.get("FileLeafRef") or "").strip()
            if _is_excluded(it.get("FileDirRef") or "", leaf):
                continue
            if leaf.lower().endswith(".pdf"):
                pdf_files.append(it)
            else:
                folders.append(it)

        complex_codes: dict[str, str] = {}
        for f in pdf_files:
            leaf = f.get("FileLeafRef") or ""
            if not looks_like_rd_code(leaf):
                continue
            disc, _sec, comp = parse_path(f.get("FileDirRef") or "")
            if not comp:
                continue
            code = normalize_complex(comp)
            if code == "АТ-РД-СП-0-00":
                disc = "АТ-РД-СП-0-00"
            complex_codes.setdefault(code, disc)

        folder_names: dict[str, str] = {}
        for fol in folders:
            leaf = (fol.get("FileLeafRef") or "").strip()
            if not looks_like_rd_code(leaf):
                continue
            code = normalize_complex(leaf)
            if code not in folder_names:
                name = (fol.get("VitroBaseFullName") or "").strip()
                if name:
                    folder_names[code] = name

        result = [
            {
                "code": code,
                "name": folder_names.get(code, ""),
                "discipline": disc,
            }
            for code, disc in complex_codes.items()
        ]
        excluded_markers = ("АННУЛИРОВАН", "АРХИВ", "ARCHIVE", "УДАЛЕН")
        filtered = [
            item
            for item in result
            if not any(m in item["code"].upper() for m in excluded_markers)
        ]
        filtered.sort(key=lambda r: (r["discipline"], r["code"]))
        return filtered

    # ---------- SourceAdapter ----------

    async def fetch_snapshot(self) -> SourceSnapshot:
        """Полный срез Витрокада (те же выборки, что в vitro-tracker)."""
        import asyncio

        def _work() -> SourceSnapshot:
            self.ensure_configured()
            docs = self.fetch_atp_documents(max_items=0)
            doc_ids = {d["id"] for d in docs if d.get("id") is not None}
            comments = self.fetch_comments_enriched(doc_ids)
            kits = self.fetch_complex_names()
            return SourceSnapshot(
                sheets=docs,
                comments=comments,
                kits=kits,
                insecure_tls=not self._verify_ssl,
                source=self.source,
            )

        return await asyncio.to_thread(_work)

    @staticmethod
    def clean_leaf_name(leaf: Any) -> str:
        return clean_leaf_key(leaf)
