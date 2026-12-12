"""Тесты артефактов спайна (5.2, тесты 28–29)."""

from __future__ import annotations

from uuid import uuid4

import pytest

from backend.src.adapters.db.repositories.spine_call_log_repo import (
    SqlAlchemySpineCallLogRepository,
)
from backend.src.domain.services.spine_artifact_service import (
    SpineArtifactService,
)
from backend.src.domain.value_objects.enums import SpineContract


@pytest.mark.asyncio(loop_scope="function")
async def test_artifact_ttl_capped_and_logged(spine_session, fake_storage):
    log_repo = SqlAlchemySpineCallLogRepository(spine_session)
    service = SpineArtifactService(
        storage_port=fake_storage, log_repo=log_repo
    )
    # Свой уникальный ключ: в dev-базе могут лежать чужие строки журнала.
    stage_ext_id = f"gip-stage-{uuid4().hex[:8]}"
    url = await service.issue_presigned(
        contract=SpineContract.K2,
        external_ids=[stage_ext_id],
        s3_key="exchange/project/kn2/frame.pdf",
        ttl_seconds=9999,
        payload_version="k2-frame-v1",
    )
    assert "exchange/project/kn2/frame.pdf" in url
    assert fake_storage.presigned == [
        ("exchange/project/kn2/frame.pdf", 900)
    ]
    entries = await log_repo.list_recent(10, external_id=stage_ext_id)
    assert len(entries) == 1
    assert entries[0].external_ids == [stage_ext_id]
    assert entries[0].status.value == "ok"


@pytest.mark.asyncio(loop_scope="function")
async def test_artifact_non_exchange_key_rejected(spine_session, fake_storage):
    log_repo = SqlAlchemySpineCallLogRepository(spine_session)
    service = SpineArtifactService(
        storage_port=fake_storage, log_repo=log_repo
    )
    stage_ext_id = f"gip-stage-{uuid4().hex[:8]}"
    with pytest.raises(ValueError):
        await service.issue_presigned(
            contract=SpineContract.K2,
            external_ids=[stage_ext_id],
            s3_key="raw/project/secret.pdf",
        )
    assert fake_storage.presigned == []
    # Отказ не пишет строку журнала для этого ключа.
    assert await log_repo.list_recent(10, external_id=stage_ext_id) == []
