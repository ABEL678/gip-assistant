"""SpineArtifactService — артефакты в payload без байтов (шаг 5.2).

Правило §0.3 п. 8–9: контракт передаёт метаданные + `s3_key` + checksum +
версию; файл забирается по presigned GET (TTL ≤ 15 минут), выдача
журналируется в `spine_call_log`.
"""

from __future__ import annotations

import time

from backend.src.domain.entities.spine_call_log import SpineCallLog
from backend.src.domain.ports.repositories import SpineCallLogRepository
from backend.src.domain.ports.storage_port import StoragePort
from backend.src.domain.value_objects.enums import (
    SpineCallStatus,
    SpineContract,
    SpineDirection,
)
from backend.src.domain.value_objects.spine import SpineArtifactRef

MAX_PRESIGNED_TTL_SECONDS = 900
EXCHANGE_ZONE_PREFIX = "exchange/"


class SpineArtifactService:
    """Выдача presigned-ссылок на артефакты зоны `exchange`."""

    def __init__(
        self,
        *,
        storage_port: StoragePort,
        log_repo: SpineCallLogRepository,
    ) -> None:
        self._storage = storage_port
        self._log_repo = log_repo

    def build_ref(
        self,
        *,
        s3_key: str,
        checksum: str,
        size: int,
        content_type: str,
        payload_version: str,
    ) -> SpineArtifactRef:
        """Собрать ссылку артефакта: только метаданные, без байтов."""
        self._require_exchange_zone(s3_key)
        return SpineArtifactRef(
            s3_key=s3_key,
            checksum=checksum,
            size=size,
            content_type=content_type,
            payload_version=payload_version,
        )

    async def issue_presigned(
        self,
        *,
        contract: SpineContract,
        external_ids: list[str],
        s3_key: str,
        ttl_seconds: int = MAX_PRESIGNED_TTL_SECONDS,
        payload_version: str | None = None,
    ) -> str:
        """Выдать presigned GET; TTL принудительно ≤ 900 с; запись в журнал."""
        self._require_exchange_zone(s3_key)
        ttl = max(1, min(int(ttl_seconds), MAX_PRESIGNED_TTL_SECONDS))
        started = time.monotonic()
        url = self._storage.get_presigned_url(s3_key, ttl)
        duration_ms = int((time.monotonic() - started) * 1000)
        await self._log_repo.save(
            SpineCallLog(
                contract=contract,
                direction=SpineDirection.TO_SOD,
                status=SpineCallStatus.OK,
                external_ids=list(external_ids),
                duration_ms=duration_ms,
                error=None,
                payload_version=payload_version,
            )
        )
        return url

    @staticmethod
    def _require_exchange_zone(s3_key: str) -> None:
        if not s3_key.startswith(EXCHANGE_ZONE_PREFIX):
            raise ValueError(
                "артефакт спайна должен лежать в зоне exchange/"
            )
