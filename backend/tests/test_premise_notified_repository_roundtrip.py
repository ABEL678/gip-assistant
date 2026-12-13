"""Интеграционный тест признака `Premise.notified` на реальном маппинге и БД.

Зачем отдельный файл: сквозной тест `test_premise_notified_flow.py` идёт по
in-memory репозиториям с `get_db_session = AsyncMock()`, поэтому ошибка в
маппинге `notified` (`premise_repository.py`, `_to_domain`/`_to_model`) прошла
бы мимо зелёного прогона (аудит `docs/audit/2026-12-15-gip-premise-notified.md`,
п. 5.3). Здесь всё наоборот: живая сессия `AsyncSessionLocal`, реальные
`SqlAlchemy*Repository`, значение колонки читается ещё и прямым SQL.

Проверяется:
1. `notified` доезжает в БД и обратно: save → колонка → get_by_id, для обоих
   значений; умолчание модели (`notified=True`) тоже проверяется по колонке.
2. Исторический сигнал закрывается ознакомлением **через БД**: флаг уже
   `true`, цель в `changed_silently` ⇒ `requires_check` в самой таблице
   `goals`, и в `agent_logs` остаётся след с актором.

Требует запущенного PostgreSQL (прецедент 6.8a); данные откатываются
SAVEPOINT'ом, dev-база не наполняется. Миграция `b8d2f0a1c3e7` должна быть
накатана (аддитивная колонка `premises.notified`), новых миграций шаг не несёт.
"""

from uuid import uuid4

import pytest
from sqlalchemy import select

from backend.src.adapters.db.models.agent_log import AgentLogModel
from backend.src.adapters.db.models.goal import GoalModel
from backend.src.adapters.db.models.premise import PremiseModel
from backend.src.adapters.db.models.project import Project
from backend.src.adapters.db.models.user import User as UserModel
from backend.src.adapters.db.repositories.agent_log_repository import (
    SqlAlchemyAgentLogRepository,
)
from backend.src.adapters.db.repositories.goal_repository import (
    SqlAlchemyGoalRepository,
)
from backend.src.adapters.db.repositories.premise_repository import (
    SqlAlchemyPremiseRepository,
)
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.domain.entities.goal import Goal
from backend.src.domain.entities.premise import Premise
from backend.src.domain.services.premise_service import PremiseService
from backend.src.domain.value_objects.enums import (
    PremiseCategory,
    VerificationStatus,
)

_EVIDENCE = {"deadline": {"value": "2026-10-20", "owner": "ГИП"}}


@pytest.fixture
async def session():
    """Сессия с nested-транзакцией: BEGIN → SAVEPOINT → ROLLBACK SAVEPOINT.

    Данные теста в dev-базе не остаются (тот же приём, что в
    `test_rfi_premise_ids_persist_end_to_end.py`).
    """
    async with AsyncSessionLocal() as s:
        async with s.begin():
            savepoint = await s.begin_nested()
            yield s
            await savepoint.rollback()


async def _column_value(session, model, column_name, row_id):
    """Прочитать одно значение колонки прямым SELECT (мимо ORM-маппинга)."""
    result = await session.execute(
        select(getattr(model, column_name)).where(model.id == row_id)
    )
    return result.scalar_one()


@pytest.mark.asyncio(loop_scope="function")
async def test_notified_roundtrips_through_repository(session):
    """`notified` доезжает в колонку и обратно; умолчание модели тоже в БД."""
    project_id = uuid4()
    session.add(
        Project(id=project_id, name="Проект НТ", code="NT-001", stage="PD")
    )
    await session.flush()

    repo = SqlAlchemyPremiseRepository(session)

    saved = await repo.save(
        Premise(
            project_id=project_id,
            category=PremiseCategory.CONTRACT,
            name="Договор на разработку",
            data=_EVIDENCE,
            notified=False,
        )
    )
    assert saved.notified is False
    assert await _column_value(session, PremiseModel, "notified", saved.id) is False

    loaded = await repo.get_by_id(saved.id)
    assert loaded is not None
    assert loaded.notified is False

    loaded.notified = True
    await repo.save(loaded)
    assert await _column_value(session, PremiseModel, "notified", saved.id) is True
    assert (await repo.get_by_id(saved.id)).notified is True

    # Умолчание доменной сущности (notified=True) обязано совпасть с колонкой:
    # иначе fail-open умолчание в домене и `DEFAULT true` в БД разъедутся.
    default_row = await repo.save(
        Premise(
            project_id=project_id,
            category=PremiseCategory.NORM,
            name="Норматив",
        )
    )
    assert await _column_value(
        session, PremiseModel, "notified", default_row.id
    ) is True


@pytest.mark.asyncio(loop_scope="function")
async def test_historical_signal_is_lifted_and_traced_in_db(session):
    """Флаг уже `true`, цель `changed_silently` ⇒ ознакомление снимает сигнал в БД.

    Это исторический случай (строки после миграции с `DEFAULT true`, цели,
    созданные сразу в `changed_silently`): ранний выход по флагу оставлял бы
    такую цель в `changed_silently` навсегда.
    """
    project_id = uuid4()
    actor_id = uuid4()
    session.add(
        Project(id=project_id, name="Проект ИС", code="IS-001", stage="PD")
    )
    session.add(UserModel(id=actor_id, name="ГИП", role="GIP"))
    await session.flush()

    premise_repo = SqlAlchemyPremiseRepository(session)
    goal_repo = SqlAlchemyGoalRepository(session)
    log_repo = SqlAlchemyAgentLogRepository(session)

    premise = await premise_repo.save(
        Premise(
            project_id=project_id,
            category=PremiseCategory.CONTRACT,
            name="Договор на разработку",
            data=_EVIDENCE,
            notified=True,
        )
    )
    goal = await goal_repo.save(
        Goal(
            project_id=project_id,
            formulation="Разработать РД",
            verification_status=VerificationStatus.CHANGED_SILENTLY,
            premise_ids=[premise.id],
        )
    )

    service = PremiseService(premise_repo, goal_repo, log_repo)
    returned = await service.acknowledge_change(
        premise.id, actor_user_id=actor_id
    )

    assert returned.notified is True
    assert (
        await _column_value(
            session, GoalModel, "verification_status", goal.id
        )
        == VerificationStatus.REQUIRES_CHECK.value
    )
    assert (await goal_repo.get_by_id(goal.id)).verification_status is (
        VerificationStatus.REQUIRES_CHECK
    )

    # След действия в журнале: кто, что и какие цели затронуты.
    entries = await log_repo.list_recent(project_id=project_id)
    assert len(entries) == 1
    assert entries[0].action == PremiseService.ACTION_ACKNOWLEDGE
    assert entries[0].actor_user_id == actor_id
    assert entries[0].entity_id == premise.id
    assert entries[0].evidence["lifted_goal_ids"] == [str(goal.id)]

    # Актор сохранён колонкой (FK на users), а не только в домене.
    assert (
        await _column_value(
            session, AgentLogModel, "actor_user_id", entries[0].id
        )
        == actor_id
    )


@pytest.mark.asyncio(loop_scope="function")
async def test_partial_acknowledgement_keeps_signal_in_db(session):
    """Частичное ознакомление не гасит сигнал и в БД (многосвязная цель)."""
    project_id = uuid4()
    session.add(
        Project(id=project_id, name="Проект ЧО", code="CH-001", stage="PD")
    )
    await session.flush()

    premise_repo = SqlAlchemyPremiseRepository(session)
    goal_repo = SqlAlchemyGoalRepository(session)

    premise_a = await premise_repo.save(
        Premise(
            project_id=project_id,
            category=PremiseCategory.CONTRACT,
            name="Договор",
            data=_EVIDENCE,
            notified=False,
        )
    )
    premise_b = await premise_repo.save(
        Premise(
            project_id=project_id,
            category=PremiseCategory.TZ,
            name="ТЗ",
            data=_EVIDENCE,
            notified=False,
        )
    )
    goal = await goal_repo.save(
        Goal(
            project_id=project_id,
            formulation="Разработать РД",
            verification_status=VerificationStatus.CHANGED_SILENTLY,
            premise_ids=[premise_a.id, premise_b.id],
        )
    )

    service = PremiseService(premise_repo, goal_repo)
    await service.acknowledge_change(premise_a.id)

    assert (
        await _column_value(session, GoalModel, "verification_status", goal.id)
        == VerificationStatus.CHANGED_SILENTLY.value
    )
    # Вторая вводная осталась неознакомленной — сигнал снимать нечем.
    assert (
        await _column_value(
            session, PremiseModel, "notified", premise_b.id
        )
        is False
    )
