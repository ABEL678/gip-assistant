"""Гонки G-B08 на реальной БД: параллельные `send` и `create_plan`.

Две независимые сессии должны видеть закоммиченные строки друг друга после
снятия блокировки `SELECT ... FOR UPDATE`, поэтому тесты коммитят данные и
убирают за собой в `finally` (в отличие от savepoint-тестов сервиса).
Мок СОД — общий `FakeSpinePort`: считаем реальные вызовы K1.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterable
from datetime import UTC, datetime
from uuid import UUID

import pytest
from sqlalchemy import delete, func, select

from backend.src.adapters.db.models.decision_journal import (
    DecisionJournalModel,
)
from backend.src.adapters.db.models.external_id_link import ExternalIdLinkModel
from backend.src.adapters.db.models.project import Project as ProjectModel
from backend.src.adapters.db.models.spine_call_log import SpineCallLogModel
from backend.src.adapters.db.models.spine_outbox import SpineOutboxModel
from backend.src.adapters.db.models.user import User as UserModel
from backend.src.adapters.db.repositories.implementation_plan_repo import (
    SqlAlchemyImplementationPlanRepository,
)
from backend.src.adapters.db.repositories.management_decision_repo import (
    SqlAlchemyManagementDecisionRepository,
)
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.domain.entities.decision_journal import (
    ACTION_CREATE_PLAN,
    ACTION_STATUS_TRANSITION,
    ENTITY_IMPLEMENTATION_PLAN,
    ENTITY_MANAGEMENT_DECISION,
)
from backend.src.domain.value_objects.enums import (
    ImplementationPlanStatus,
    ManagementDecisionBasis,
    ManagementDecisionStatus,
    SpineCallStatus,
    SpineContract,
    UserRole,
)
from backend.tests.decision_concurrency_utils import StartGate
from backend.tests.spine_test_utils import (
    FakeSpinePort,
    seed_project,
    seed_stage,
    seed_user,
)
from backend.tests.test_management_decision_service import (
    _DecisionBundle,
    _seed_trace,
)


async def _cleanup(
    *,
    project_id: UUID | None = None,
    decision_id: UUID | None = None,
    item_ids: Iterable[UUID] = (),
    user_ids: Iterable[UUID] = (),
    started: datetime | None = None,
) -> None:
    """Уборка за коммитящим тестом: строки принадлежат только этому тесту."""
    async with AsyncSessionLocal() as session:
        if decision_id is not None:
            await session.execute(
                delete(SpineOutboxModel).where(
                    SpineOutboxModel.management_decision_id == decision_id
                )
            )
        object_ids = [*item_ids, *([decision_id] if decision_id else [])]
        if object_ids:
            await session.execute(
                delete(ExternalIdLinkModel).where(
                    ExternalIdLinkModel.object_id.in_(object_ids)
                )
            )
        if started is not None:
            await session.execute(
                delete(SpineCallLogModel).where(
                    SpineCallLogModel.created_at >= started
                )
            )
        if project_id is not None:
            await session.execute(
                delete(ProjectModel).where(ProjectModel.id == project_id)
            )
        user_list = list(user_ids)
        if user_list:
            await session.execute(
                delete(UserModel).where(UserModel.id.in_(user_list))
            )
        await session.commit()


@pytest.mark.asyncio(loop_scope="function")
async def test_concurrent_send_calls_k1_once_and_writes_one_transition():
    """Два параллельных send: один K1, один переход/журнал, второй — skipped."""
    port = FakeSpinePort()
    started = datetime.now(UTC)
    project_id = decision_id = gip_id = None
    item_ids: list[UUID] = []
    try:
        async with AsyncSessionLocal() as setup:
            bundle = _DecisionBundle(setup, port=port)
            (
                project,
                _stage,
                item,
                extra,
                gip,
                decision,
                _plan,
            ) = await _seed_trace(bundle)
            await setup.commit()
            project_id, decision_id, gip_id = project.id, decision.id, gip.id
            item_ids = [item.id, extra.id]

        async def do_send():
            async with AsyncSessionLocal() as session:
                bundle = _DecisionBundle(session, port=port)
                user = await bundle.user_repo.get_by_id(gip_id)
                assert user is not None
                # Как роут перед вызовом: проверка существования уже
                # загрузила решение в identity map (статус approved).
                # get_for_update обязан перечитать строку после ожидания.
                assert await bundle.service.get(decision_id) is not None
                result = await bundle.service.send(decision_id, user)
                await session.commit()
                return result

        results = await asyncio.gather(do_send(), do_send())

        # K1 (trace) вызван реально ровно один раз: второй после ожидания
        # блокировки увидел sent и ушёл в _already_sent без вызова СОД.
        k1_calls = [
            call for call in port.calls if call.contract is SpineContract.K1
        ]
        assert len(k1_calls) == 1

        real = [r for r in results if not r[0].skipped]
        skipped = [r for r in results if r[0].skipped]
        assert len(real) == 1, [r[0].status for r in results]
        assert len(skipped) == 1, [r[0].status for r in results]
        assert real[0][0].status is SpineCallStatus.OK
        assert real[0][2].status is ManagementDecisionStatus.SENT
        assert skipped[0][0].status is SpineCallStatus.SKIPPED
        assert skipped[0][1].status is SpineCallStatus.SKIPPED
        assert skipped[0][2].status is ManagementDecisionStatus.SENT

        async with AsyncSessionLocal() as check:
            stored = await SqlAlchemyManagementDecisionRepository(check).get(
                decision_id
            )
            assert stored is not None
            assert stored.status is ManagementDecisionStatus.SENT

            transitions = (
                await check.execute(
                    select(DecisionJournalModel).where(
                        DecisionJournalModel.entity_type
                        == ENTITY_MANAGEMENT_DECISION,
                        DecisionJournalModel.entity_id == decision_id,
                        DecisionJournalModel.action == ACTION_STATUS_TRANSITION,
                    )
                )
            ).scalars().all()
            assert [t.to_status for t in transitions] == [
                "proposed",
                "approved",
                "sent",
            ]
            assert sum(1 for t in transitions if t.to_status == "sent") == 1

            plans = await SqlAlchemyImplementationPlanRepository(
                check
            ).list_by_decision(decision_id)
            assert len(plans) == 1
            assert plans[0].status is ImplementationPlanStatus.SENT
    finally:
        await _cleanup(
            project_id=project_id,
            decision_id=decision_id,
            item_ids=item_ids,
            user_ids=[gip_id] if gip_id else [],
            started=started,
        )


@pytest.mark.asyncio(loop_scope="function")
async def test_concurrent_create_plan_gets_distinct_versions():
    """Два параллельных create_plan: версии 1 и 2, без UNIQUE-конфликта."""
    started = datetime.now(UTC)
    project_id = decision_id = gip_id = None
    try:
        async with AsyncSessionLocal() as setup:
            bundle = _DecisionBundle(setup)
            project = await seed_project(setup)
            stage = await seed_stage(setup, project.id)
            gip = await seed_user(setup, UserRole.GIP)
            decision = await bundle.service.create_decision(
                project_id=project.id,
                release_stage_id=stage.id,
                formulation="Решение по составу работ этапа ПД",
                basis=ManagementDecisionBasis.RULE,
            )
            decision = await bundle.service.approve(decision.id, gip)
            await setup.commit()
            project_id, decision_id, gip_id = project.id, decision.id, gip.id

        gate = StartGate(2)

        async def do_create():
            async with AsyncSessionLocal() as session:
                bundle = _DecisionBundle(session)
                user = await bundle.user_repo.get_by_id(gip_id)
                assert user is not None
                # Как роут: решение уже в identity map, оба запроса пришли
                # одновременно и стартуют создание версии вместе.
                assert await bundle.service.get(decision_id) is not None
                await gate.arrive_and_wait()
                plan = await bundle.service.create_plan(
                    decision_id, actor=user, reason="параллельная версия"
                )
                await session.commit()
                return plan

        first, second = await asyncio.gather(
            asyncio.create_task(do_create()),
            asyncio.create_task(do_create()),
        )
        assert sorted([first.version, second.version]) == [1, 2]

        async with AsyncSessionLocal() as check:
            plans = await SqlAlchemyImplementationPlanRepository(
                check
            ).list_by_decision(decision_id)
            assert sorted(p.version for p in plans) == [1, 2]
            created = await check.scalar(
                select(func.count())
                .select_from(DecisionJournalModel)
                .where(
                    DecisionJournalModel.entity_type
                    == ENTITY_IMPLEMENTATION_PLAN,
                    DecisionJournalModel.project_id == project_id,
                    DecisionJournalModel.action == ACTION_CREATE_PLAN,
                )
            )
            assert created == 2
    finally:
        await _cleanup(
            project_id=project_id,
            decision_id=decision_id,
            user_ids=[gip_id] if gip_id else [],
            started=started,
        )
