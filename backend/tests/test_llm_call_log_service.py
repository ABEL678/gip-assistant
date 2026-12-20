"""Тесты LLMCallLogService (T16, R1, E1): проброс фильтров и сборка страницы."""

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from backend.src.domain.entities.llm_call_log import LLMCallLog, LLMCallLogPage
from backend.src.domain.ports.llm_call_log import LLMCallLogRepository
from backend.src.domain.services.llm_call_log_service import LLMCallLogService
from backend.src.domain.value_objects.enums import (
    DataSecurityLevel,
    LLMCallOutcome,
    LLMProvider,
)


@pytest.mark.asyncio
async def test_list_calls_passes_filters_and_builds_page():
    """E1: фильтры и limit/offset уходят в репозиторий; total — из count."""
    repo = AsyncMock(spec=LLMCallLogRepository)
    entries = [
        LLMCallLog(
            project_id=uuid4(),
            outcome=LLMCallOutcome.REFUSED,
            provider=LLMProvider.OPENAI_COMPATIBLE,
            model_name="cloud-model",
            sensitivity=DataSecurityLevel.YELLOW,
            reason="yellow_external_forbidden",
        )
    ]
    repo.list_page.return_value = entries
    repo.count.return_value = 42
    service = LLMCallLogService(repo=repo)
    project_id = uuid4()

    page = await service.list_calls(
        project_id=project_id,
        outcome=LLMCallOutcome.REFUSED,
        limit=10,
        offset=5,
    )

    assert page == LLMCallLogPage(items=entries, total=42, limit=10, offset=5)
    repo.list_page.assert_awaited_once_with(
        project_id=project_id,
        outcome=LLMCallOutcome.REFUSED,
        limit=10,
        offset=5,
    )
    repo.count.assert_awaited_once_with(
        project_id=project_id,
        outcome=LLMCallOutcome.REFUSED,
    )


@pytest.mark.asyncio
async def test_list_calls_empty_journal_defaults():
    """E1: пустой журнал → items=[], total=0, дефолты limit=50/offset=0."""
    repo = AsyncMock(spec=LLMCallLogRepository)
    repo.list_page.return_value = []
    repo.count.return_value = 0
    service = LLMCallLogService(repo=repo)

    page = await service.list_calls()

    assert page == LLMCallLogPage(items=[], total=0, limit=50, offset=0)
    repo.list_page.assert_awaited_once_with(
        project_id=None,
        outcome=None,
        limit=50,
        offset=0,
    )
    repo.count.assert_awaited_once_with(project_id=None, outcome=None)
