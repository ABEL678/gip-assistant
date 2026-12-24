"""Общие помощники конкурентных тестов G-B08 (реальные две сессии)."""

from __future__ import annotations

import asyncio
from uuid import UUID

from sqlalchemy import select

from backend.src.adapters.db.models.decision_journal import DecisionJournalModel
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.domain.entities.decision_journal import (
    ACTION_STATUS_TRANSITION,
    ENTITY_MANAGEMENT_DECISION,
)


async def decision_transitions(decision_id: UUID) -> list[str]:
    async with AsyncSessionLocal() as check:
        rows = (
            await check.execute(
                select(DecisionJournalModel)
                .where(
                    DecisionJournalModel.entity_type
                    == ENTITY_MANAGEMENT_DECISION,
                    DecisionJournalModel.entity_id == decision_id,
                    DecisionJournalModel.action == ACTION_STATUS_TRANSITION,
                )
                .order_by(DecisionJournalModel.created_at)
            )
        ).scalars().all()
        return [row.to_status for row in rows]


class StartGate:
    """Барьер: оба параллельных запроса прочитали старое состояние до мутации.

    Без него второй запрос мог стартовать уже после коммита первого и тест
    «проходил» бы даже без блокировки. Барьер гарантирует, что обе сессии
    предзагрузили решение/план в identity map до того, как любая начнёт
    изменяющую операцию (как два запроса, одновременно пришедшие в роут).
    """

    def __init__(self, parties: int) -> None:
        self._parties = parties
        self._arrived = 0
        self._event = asyncio.Event()

    async def arrive_and_wait(self) -> None:
        self._arrived += 1
        if self._arrived >= self._parties:
            self._event.set()
        await self._event.wait()
