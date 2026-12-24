"""Гонки G-B08: план реализации и его строки (реальные две сессии).

Продолжение test_management_decision_concurrency.py: create_plan и send
проверяются там, здесь — add_plan_item, update_plan_item, update_plan.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID

import pytest
from sqlalchemy import func, select

from backend.src.adapters.db.models.decision_journal import DecisionJournalModel
from backend.src.adapters.db.repositories.implementation_plan_repo import (
    SqlAlchemyImplementationPlanRepository,
)
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.domain.entities.decision_journal import (
    ACTION_ADD_PLAN_ITEM,
    ACTION_UPDATE_PLAN_ITEM,
    ENTITY_IMPLEMENTATION_PLAN,
)
from backend.src.domain.services.management_decision_plan import (
    DecisionConflictError,
)
from backend.src.domain.value_objects.enums import (
    ImplementationPlanStatus,
    ManagementDecisionStatus,
    SpineCallStatus,
)
from backend.tests.decision_concurrency_utils import (
    StartGate,
    decision_transitions,
)
from backend.tests.spine_test_utils import (
    FakeSpinePort,
)
from backend.tests.test_management_decision_concurrency import _cleanup
from backend.tests.test_management_decision_service import (
    _DecisionBundle,
    _seed_trace,
)


@pytest.mark.asyncio(loop_scope="function")
async def test_concurrent_add_plan_item_duplicate_creates_one_row():
    """Два параллельных add_plan_item одного элемента: одна строка, один 409."""
    started = datetime.now(UTC)
    project_id = decision_id = gip_id = None
    item_ids: list[UUID] = []
    try:
        async with AsyncSessionLocal() as setup:
            bundle = _DecisionBundle(setup)
            (
                project,
                _stage,
                item,
                extra,
                gip,
                decision,
                plan,
            ) = await _seed_trace(bundle, with_item=False)
            await setup.commit()
            project_id, decision_id, gip_id = project.id, decision.id, gip.id
            plan_id, backlog_id = plan.id, item.id
            item_ids = [item.id, extra.id]

        gate = StartGate(2)

        async def do_add():
            async with AsyncSessionLocal() as session:
                bundle = _DecisionBundle(session)
                actor = await bundle.user_repo.get_by_id(gip_id)
                assert actor is not None
                # Как роут: план со строками уже загружен до блокировки.
                assert await bundle.service.get_plan(plan_id) is not None
                await gate.arrive_and_wait()
                try:
                    await bundle.service.add_plan_item(
                        plan_id,
                        backlog_item_id=backlog_id,
                        plan_start_date=date(2026, 2, 1),
                        plan_end_date=date(2026, 3, 1),
                        man_hours=Decimal("40.00"),
                        dod_criteria=["Документация передана в СОД"],
                        actor=actor,
                        reason="параллельное добавление",
                    )
                    await session.commit()
                    return "ok"
                except DecisionConflictError as err:
                    await session.rollback()
                    return f"conflict:{err}"

        results = await asyncio.gather(
            asyncio.create_task(do_add()),
            asyncio.create_task(do_add()),
        )
        ok = [r for r in results if r == "ok"]
        conflicts = [r for r in results if r.startswith("conflict:")]
        assert len(ok) == 1, results
        assert len(conflicts) == 1, results
        assert "уже включён в этот план" in conflicts[0]

        async with AsyncSessionLocal() as check:
            stored_plan = await SqlAlchemyImplementationPlanRepository(
                check
            ).get(plan_id)
            assert stored_plan is not None
            assert [i.backlog_item_id for i in stored_plan.items] == [backlog_id]
            added = await check.scalar(
                select(func.count())
                .select_from(DecisionJournalModel)
                .where(
                    DecisionJournalModel.entity_type
                    == ENTITY_IMPLEMENTATION_PLAN,
                    DecisionJournalModel.entity_id == plan_id,
                    DecisionJournalModel.action == ACTION_ADD_PLAN_ITEM,
                )
            )
            assert added == 1
    finally:
        await _cleanup(
            project_id=project_id,
            decision_id=decision_id,
            item_ids=item_ids,
            user_ids=[gip_id] if gip_id else [],
            started=started,
        )


@pytest.mark.asyncio(loop_scope="function")
async def test_concurrent_plan_item_updates_do_not_overwrite_each_other():
    """Две параллельные правки одной строки плана (разные поля) — целы обе."""
    started = datetime.now(UTC)
    project_id = decision_id = gip_id = None
    item_ids: list[UUID] = []
    try:
        async with AsyncSessionLocal() as setup:
            bundle = _DecisionBundle(setup)
            (
                project,
                _stage,
                item,
                extra,
                gip,
                decision,
                plan,
            ) = await _seed_trace(bundle)
            await setup.commit()
            project_id, decision_id, gip_id = project.id, decision.id, gip.id
            plan_id = plan.id
            plan_item_id = plan.items[0].id
            item_ids = [item.id, extra.id]

        gate = StartGate(2)

        async def do_update(changes):
            async with AsyncSessionLocal() as session:
                bundle = _DecisionBundle(session)
                actor = await bundle.user_repo.get_by_id(gip_id)
                assert actor is not None
                # Как роут: план со строками уже загружен до блокировки.
                assert await bundle.service.get_plan(plan_id) is not None
                await gate.arrive_and_wait()
                updated = await bundle.service.update_plan_item(
                    plan_id,
                    plan_item_id,
                    changes=changes,
                    actor=actor,
                    reason="параллельная правка строки",
                )
                await session.commit()
                return updated

        await asyncio.gather(
            asyncio.create_task(do_update({"plan_start_date": date(2026, 1, 25)})),
            asyncio.create_task(do_update({"man_hours": Decimal("55.00")})),
        )

        async with AsyncSessionLocal() as check:
            stored_plan = await SqlAlchemyImplementationPlanRepository(
                check
            ).get(plan_id)
            assert stored_plan is not None
            stored_item = stored_plan.items[0]
            assert stored_item.plan_start_date == date(2026, 1, 25)
            assert stored_item.man_hours == Decimal("55.00")
            events = await check.scalar(
                select(func.count())
                .select_from(DecisionJournalModel)
                .where(
                    DecisionJournalModel.entity_type
                    == ENTITY_IMPLEMENTATION_PLAN,
                    DecisionJournalModel.entity_id == plan_id,
                    DecisionJournalModel.action == ACTION_UPDATE_PLAN_ITEM,
                )
            )
            assert events == 2
    finally:
        await _cleanup(
            project_id=project_id,
            decision_id=decision_id,
            item_ids=item_ids,
            user_ids=[gip_id] if gip_id else [],
            started=started,
        )


@pytest.mark.asyncio(loop_scope="function")
async def test_plan_update_waits_for_send_and_conflicts_after_sent():
    """Правка плана, начатая до send, ждёт блокировку и получает 409-конфликт."""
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
                plan,
            ) = await _seed_trace(bundle)
            await setup.commit()
            project_id, decision_id, gip_id = project.id, decision.id, gip.id
            plan_id = plan.id
            item_ids = [item.id, extra.id]

        async def do_update():
            async with AsyncSessionLocal() as session:
                bundle = _DecisionBundle(session, port=port)
                actor = await bundle.user_repo.get_by_id(gip_id)
                assert actor is not None
                # Как роут: план уже загружен до блокировки (status=ready).
                preloaded = await bundle.service.get_plan(plan_id)
                assert preloaded is not None
                assert preloaded.status is ImplementationPlanStatus.READY
                try:
                    await bundle.service.update_plan(
                        plan_id,
                        changes={"payload_version": "K1-other"},
                        actor=actor,
                        reason="гонка с send",
                    )
                    await session.commit()
                    return "ok"
                except DecisionConflictError as err:
                    await session.rollback()
                    return f"conflict:{err}"

        async with AsyncSessionLocal() as holder:
            bundle = _DecisionBundle(holder, port=port)
            gip = await bundle.user_repo.get_by_id(gip_id)
            assert gip is not None
            locked = await bundle.decision_repo.get_for_update(decision_id)
            assert locked is not None
            task = asyncio.create_task(do_update())
            await asyncio.sleep(0.4)
            assert not task.done(), "правка плана не ждёт блокировку решения"
            k1, _k2, sent = await bundle.service.send(decision_id, gip)
            assert k1.status is SpineCallStatus.OK
            assert sent.status is ManagementDecisionStatus.SENT
            await holder.commit()
            outcome = await task

        assert outcome.startswith("conflict:"), outcome
        # После ожидания правка видит новый статус решения (sent) и получает
        # 409-конфликт состояния (проверка статуса решения идёт первой).
        assert "план реализации можно менять только у утверждённого" in outcome
        async with AsyncSessionLocal() as check:
            stored_plan = await SqlAlchemyImplementationPlanRepository(
                check
            ).get(plan_id)
            assert stored_plan is not None
            assert stored_plan.status is ImplementationPlanStatus.SENT
            assert stored_plan.payload_version == "k1-backlog-v1"
        assert (await decision_transitions(decision_id))[-1] == "sent"
    finally:
        await _cleanup(
            project_id=project_id,
            decision_id=decision_id,
            item_ids=item_ids,
            user_ids=[gip_id] if gip_id else [],
            started=started,
        )


@pytest.mark.asyncio(loop_scope="function")
async def test_plan_item_updates_serialize_validation_against_new_state():
    """Две правки строки по отдельности валидны, вместе — нет: проходит одна.

    Без блокировки обе прочитали бы исходный период, обе прошли бы проверку
    start <= end и записали бы невалидную строку (start > end).
    """
    started = datetime.now(UTC)
    project_id = decision_id = gip_id = None
    item_ids: list[UUID] = []
    try:
        async with AsyncSessionLocal() as setup:
            bundle = _DecisionBundle(setup)
            (
                project,
                _stage,
                item,
                extra,
                gip,
                decision,
                plan,
            ) = await _seed_trace(bundle)
            await setup.commit()
            project_id, decision_id, gip_id = project.id, decision.id, gip.id
            plan_id = plan.id
            plan_item_id = plan.items[0].id
            item_ids = [item.id, extra.id]

        gate = StartGate(2)

        async def do_update(changes):
            async with AsyncSessionLocal() as session:
                bundle = _DecisionBundle(session)
                actor = await bundle.user_repo.get_by_id(gip_id)
                assert actor is not None
                # Как роут: план со строками уже загружен до блокировки.
                assert await bundle.service.get_plan(plan_id) is not None
                await gate.arrive_and_wait()
                try:
                    await bundle.service.update_plan_item(
                        plan_id,
                        plan_item_id,
                        changes=changes,
                        actor=actor,
                        reason="параллельная правка периода",
                    )
                    await session.commit()
                    return "ok"
                except ValueError as err:
                    await session.rollback()
                    return f"conflict:{err}"

        results = await asyncio.gather(
            asyncio.create_task(
                do_update({"plan_start_date": date(2026, 2, 20)})
            ),
            asyncio.create_task(
                do_update({"plan_end_date": date(2026, 2, 10)})
            ),
        )
        ok = [r for r in results if r == "ok"]
        conflicts = [r for r in results if r.startswith("conflict:")]
        assert len(ok) == 1, results
        assert len(conflicts) == 1, results
        assert "план-период: начало позже окончания" in conflicts[0]

        async with AsyncSessionLocal() as check:
            stored_plan = await SqlAlchemyImplementationPlanRepository(
                check
            ).get(plan_id)
            assert stored_plan is not None
            stored_item = stored_plan.items[0]
            assert stored_item.plan_start_date <= stored_item.plan_end_date
            # Применена ровно одна из двух правок, вторая отвергнута по
            # новому состоянию строки (иначе получилось бы начало > окончания).
            assert stored_item.plan_start_date == date(2026, 2, 20) or (
                stored_item.plan_end_date == date(2026, 2, 10)
            )
            events = await check.scalar(
                select(func.count())
                .select_from(DecisionJournalModel)
                .where(
                    DecisionJournalModel.entity_type
                    == ENTITY_IMPLEMENTATION_PLAN,
                    DecisionJournalModel.entity_id == plan_id,
                    DecisionJournalModel.action == ACTION_UPDATE_PLAN_ITEM,
                )
            )
            assert events == 1
    finally:
        await _cleanup(
            project_id=project_id,
            decision_id=decision_id,
            item_ids=item_ids,
            user_ids=[gip_id] if gip_id else [],
            started=started,
        )
