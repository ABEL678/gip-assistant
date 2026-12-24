"""Гонки G-B08: переходы решения и правка черновика (реальные две сессии).

Продолжение test_management_decision_concurrency.py: параллельные approve,
mark_implemented, mark_verified, update_decision_draft. Каждый тест коммитит
данные и убирает за собой в finally.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from uuid import UUID

import pytest
from sqlalchemy import func, select

from backend.src.adapters.db.models.decision_journal import DecisionJournalModel
from backend.src.adapters.db.repositories.management_decision_repo import (
    SqlAlchemyManagementDecisionRepository,
)
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.domain.entities.decision_journal import (
    ACTION_UPDATE_DECISION_DRAFT,
    ENTITY_MANAGEMENT_DECISION,
)
from backend.src.domain.services.management_decision_plan import (
    DecisionConflictError,
)
from backend.src.domain.value_objects.enums import (
    ManagementDecisionBasis,
    ManagementDecisionStatus,
    UserRole,
)
from backend.tests.decision_concurrency_utils import (
    StartGate,
    decision_transitions,
)
from backend.tests.spine_test_utils import (
    FakeSpinePort,
    seed_project,
    seed_stage,
    seed_user,
)
from backend.tests.test_management_decision_concurrency import _cleanup
from backend.tests.test_management_decision_service import (
    _DecisionBundle,
    _seed_trace,
)


@pytest.mark.asyncio(loop_scope="function")
async def test_concurrent_approve_writes_single_transition_and_journal():
    """Два параллельных approve: один проходит, второй видит approved и отказ."""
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
            await setup.commit()
            project_id, decision_id, gip_id = project.id, decision.id, gip.id

        gate = StartGate(2)

        async def do_approve():
            async with AsyncSessionLocal() as session:
                bundle = _DecisionBundle(session)
                user = await bundle.user_repo.get_by_id(gip_id)
                assert user is not None
                # Как роут: решение уже загружено в identity map (proposed).
                assert await bundle.service.get(decision_id) is not None
                await gate.arrive_and_wait()
                try:
                    approved = await bundle.service.approve(decision_id, user)
                    await session.commit()
                    return ("ok", approved.status)
                except ValueError as err:
                    await session.rollback()
                    return ("conflict", str(err))

        results = await asyncio.gather(
            asyncio.create_task(do_approve()),
            asyncio.create_task(do_approve()),
        )
        ok = [r for r in results if r[0] == "ok"]
        conflicts = [r for r in results if r[0] == "conflict"]
        assert len(ok) == 1, results
        assert len(conflicts) == 1, results
        assert "утверждать можно только предложенное" in conflicts[0][1]
        assert ok[0][1] is ManagementDecisionStatus.APPROVED

        async with AsyncSessionLocal() as check:
            stored = await SqlAlchemyManagementDecisionRepository(check).get(
                decision_id
            )
            assert stored is not None
            assert stored.status is ManagementDecisionStatus.APPROVED
            assert stored.approved_by == gip_id
            assert stored.approved_at is not None
        assert await decision_transitions(decision_id) == [
            "proposed",
            "approved",
        ]
    finally:
        await _cleanup(
            project_id=project_id,
            decision_id=decision_id,
            user_ids=[gip_id] if gip_id else [],
            started=started,
        )


@pytest.mark.asyncio(loop_scope="function")
async def test_concurrent_mark_implemented_writes_single_transition():
    """Два параллельных mark_implemented: один переход, второй — отказ."""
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
            await bundle.service.send(decision.id, gip)
            await setup.commit()
            project_id, decision_id, gip_id = project.id, decision.id, gip.id
            item_ids = [item.id, extra.id]

        gate = StartGate(2)

        async def do_implemented():
            async with AsyncSessionLocal() as session:
                bundle = _DecisionBundle(session, port=port)
                user = await bundle.user_repo.get_by_id(gip_id)
                assert user is not None
                assert await bundle.service.get(decision_id) is not None
                await gate.arrive_and_wait()
                try:
                    result = await bundle.service.mark_implemented(
                        decision_id, user
                    )
                    await session.commit()
                    return ("ok", result.status)
                except ValueError as err:
                    await session.rollback()
                    return ("conflict", str(err))

        results = await asyncio.gather(
            asyncio.create_task(do_implemented()),
            asyncio.create_task(do_implemented()),
        )
        ok = [r for r in results if r[0] == "ok"]
        conflicts = [r for r in results if r[0] == "conflict"]
        assert len(ok) == 1, results
        assert len(conflicts) == 1, results
        assert "только переданное" in conflicts[0][1]
        assert ok[0][1] is ManagementDecisionStatus.IMPLEMENTED

        async with AsyncSessionLocal() as check:
            stored = await SqlAlchemyManagementDecisionRepository(check).get(
                decision_id
            )
            assert stored is not None
            assert stored.status is ManagementDecisionStatus.IMPLEMENTED
            assert stored.implemented_at is not None
        assert await decision_transitions(decision_id) == [
            "proposed",
            "approved",
            "sent",
            "implemented",
        ]
    finally:
        await _cleanup(
            project_id=project_id,
            decision_id=decision_id,
            item_ids=item_ids,
            user_ids=[gip_id] if gip_id else [],
            started=started,
        )


@pytest.mark.asyncio(loop_scope="function")
async def test_concurrent_mark_verified_writes_single_transition():
    """Два параллельных mark_verified: один переход, второй — отказ."""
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
            await bundle.service.send(decision.id, gip)
            await bundle.service.mark_implemented(decision.id, gip)
            await setup.commit()
            project_id, decision_id, gip_id = project.id, decision.id, gip.id
            item_ids = [item.id, extra.id]

        gate = StartGate(2)

        async def do_verified():
            async with AsyncSessionLocal() as session:
                bundle = _DecisionBundle(session, port=port)
                user = await bundle.user_repo.get_by_id(gip_id)
                assert user is not None
                assert await bundle.service.get(decision_id) is not None
                await gate.arrive_and_wait()
                try:
                    result = await bundle.service.mark_verified(
                        decision_id, user
                    )
                    await session.commit()
                    return ("ok", result.status)
                except ValueError as err:
                    await session.rollback()
                    return ("conflict", str(err))

        results = await asyncio.gather(
            asyncio.create_task(do_verified()),
            asyncio.create_task(do_verified()),
        )
        ok = [r for r in results if r[0] == "ok"]
        conflicts = [r for r in results if r[0] == "conflict"]
        assert len(ok) == 1, results
        assert len(conflicts) == 1, results
        assert "только реализованное" in conflicts[0][1]
        assert ok[0][1] is ManagementDecisionStatus.VERIFIED

        async with AsyncSessionLocal() as check:
            stored = await SqlAlchemyManagementDecisionRepository(check).get(
                decision_id
            )
            assert stored is not None
            assert stored.status is ManagementDecisionStatus.VERIFIED
            assert stored.verified_at is not None
        assert await decision_transitions(decision_id) == [
            "proposed",
            "approved",
            "sent",
            "implemented",
            "verified",
        ]
    finally:
        await _cleanup(
            project_id=project_id,
            decision_id=decision_id,
            item_ids=item_ids,
            user_ids=[gip_id] if gip_id else [],
            started=started,
        )


@pytest.mark.asyncio(loop_scope="function")
async def test_concurrent_draft_updates_do_not_overwrite_each_other():
    """Две параллельные правки черновика (разные поля) — оба изменения целы.

    Без блокировки решения второй save() записал бы всю устаревшую копию
    домена и затёр formulation первого запроса.
    """
    started = datetime.now(UTC)
    project_id = decision_id = lead_id = None
    try:
        async with AsyncSessionLocal() as setup:
            bundle = _DecisionBundle(setup)
            project = await seed_project(setup)
            stage = await seed_stage(setup, project.id)
            lead = await seed_user(setup, UserRole.GROUP_LEAD)
            decision = await bundle.service.create_decision(
                project_id=project.id,
                release_stage_id=stage.id,
                formulation="Исходная формулировка черновика решения",
                basis=ManagementDecisionBasis.RULE,
            )
            await setup.commit()
            project_id, decision_id, lead_id = project.id, decision.id, lead.id

        gate = StartGate(2)

        async def do_update(changes):
            async with AsyncSessionLocal() as session:
                bundle = _DecisionBundle(session)
                actor = await bundle.user_repo.get_by_id(lead_id)
                assert actor is not None
                # Как роут перед вызовом: черновик уже в identity map.
                assert await bundle.service.get(decision_id) is not None
                await gate.arrive_and_wait()
                updated = await bundle.service.update_decision_draft(
                    decision_id,
                    actor=actor,
                    changes=changes,
                    reason="параллельная правка",
                )
                await session.commit()
                return updated

        first, second = await asyncio.gather(
            asyncio.create_task(
                do_update(
                    {
                        "formulation": (
                            "Новая формулировка после параллельной правки"
                        )
                    }
                )
            ),
            asyncio.create_task(
                do_update(
                    {"rationale": "Обоснование из второй параллельной правки"}
                )
            ),
        )
        assert first is not None and second is not None

        async with AsyncSessionLocal() as check:
            stored = await SqlAlchemyManagementDecisionRepository(check).get(
                decision_id
            )
            assert stored is not None
            assert stored.status is ManagementDecisionStatus.PROPOSED
            # Оба изменения на месте: ни одно не затёрто устаревшей копией.
            assert (
                stored.formulation
                == "Новая формулировка после параллельной правки"
            )
            assert (
                stored.rationale
                == "Обоснование из второй параллельной правки"
            )
            events = (
                await check.execute(
                    select(DecisionJournalModel).where(
                        DecisionJournalModel.entity_type
                        == ENTITY_MANAGEMENT_DECISION,
                        DecisionJournalModel.entity_id == decision_id,
                        DecisionJournalModel.action
                        == ACTION_UPDATE_DECISION_DRAFT,
                    )
                )
            ).scalars().all()
            assert len(events) == 2
            changed = sorted(
                field for event in events for field in event.details["changed"]
            )
            assert changed == ["formulation", "rationale"]
    finally:
        await _cleanup(
            project_id=project_id,
            decision_id=decision_id,
            user_ids=[lead_id] if lead_id else [],
            started=started,
        )


@pytest.mark.asyncio(loop_scope="function")
async def test_draft_update_waits_for_approve_and_conflicts_without_overwrite():
    """Правка черновика, начатая до approve, ждёт блокировку и получает отказ.

    Без FOR UPDATE она бы прочитала `proposed`, затем перезаписала бы
    решение целиком (включая статус `approved` из параллельной транзакции).
    """
    started = datetime.now(UTC)
    project_id = decision_id = gip_id = lead_id = None
    try:
        async with AsyncSessionLocal() as setup:
            bundle = _DecisionBundle(setup)
            project = await seed_project(setup)
            stage = await seed_stage(setup, project.id)
            gip = await seed_user(setup, UserRole.GIP)
            lead = await seed_user(setup, UserRole.GROUP_LEAD)
            decision = await bundle.service.create_decision(
                project_id=project.id,
                release_stage_id=stage.id,
                formulation="Исходная формулировка черновика решения",
                basis=ManagementDecisionBasis.RULE,
            )
            await setup.commit()
            project_id, decision_id = project.id, decision.id
            gip_id, lead_id = gip.id, lead.id

        async def do_update():
            async with AsyncSessionLocal() as session:
                bundle = _DecisionBundle(session)
                actor = await bundle.user_repo.get_by_id(lead_id)
                assert actor is not None
                # Как роут: чтение до блокировки — видит proposed.
                preloaded = await bundle.service.get(decision_id)
                assert preloaded is not None
                assert preloaded.status is ManagementDecisionStatus.PROPOSED
                try:
                    await bundle.service.update_decision_draft(
                        decision_id,
                        actor=actor,
                        changes={
                            "formulation": "Правка, которая не должна пройти"
                        },
                        reason="гонка с approve",
                    )
                    await session.commit()
                    return "ok"
                except DecisionConflictError as err:
                    await session.rollback()
                    return f"conflict:{err}"

        async with AsyncSessionLocal() as holder:
            bundle = _DecisionBundle(holder)
            gip = await bundle.user_repo.get_by_id(gip_id)
            assert gip is not None
            # Строка решения заблокирована (эквивалент «approve уже в работе»).
            locked = await bundle.decision_repo.get_for_update(decision_id)
            assert locked is not None
            task = asyncio.create_task(do_update())
            await asyncio.sleep(0.4)
            assert not task.done(), "правка не ждёт блокировку решения"
            approved = await bundle.service.approve(decision_id, gip)
            assert approved.status is ManagementDecisionStatus.APPROVED
            await holder.commit()
            outcome = await task

        assert outcome.startswith("conflict:"), outcome
        assert "изменять черновик можно только в статусе proposed" in outcome
        async with AsyncSessionLocal() as check:
            stored = await SqlAlchemyManagementDecisionRepository(check).get(
                decision_id
            )
            assert stored is not None
            assert stored.status is ManagementDecisionStatus.APPROVED
            assert (
                stored.formulation
                == "Исходная формулировка черновика решения"
            )
            draft_events = await check.scalar(
                select(func.count())
                .select_from(DecisionJournalModel)
                .where(
                    DecisionJournalModel.entity_type
                    == ENTITY_MANAGEMENT_DECISION,
                    DecisionJournalModel.entity_id == decision_id,
                    DecisionJournalModel.action
                    == ACTION_UPDATE_DECISION_DRAFT,
                )
            )
            assert draft_events == 0
        assert await decision_transitions(decision_id) == [
            "proposed",
            "approved",
        ]
    finally:
        await _cleanup(
            project_id=project_id,
            decision_id=decision_id,
            user_ids=[u for u in (gip_id, lead_id) if u],
            started=started,
        )


@pytest.mark.asyncio(loop_scope="function")
async def test_draft_update_holding_lock_blocks_approve_and_is_not_lost():
    """Правка черновика держит блокировку, approve ждёт и видит новый текст.

    Без FOR UPDATE правка сохранила бы устаревший статус `proposed` после
    коммита approve и откатила бы решение назад.
    """
    started = datetime.now(UTC)
    project_id = decision_id = gip_id = lead_id = None
    try:
        async with AsyncSessionLocal() as setup:
            bundle = _DecisionBundle(setup)
            project = await seed_project(setup)
            stage = await seed_stage(setup, project.id)
            gip = await seed_user(setup, UserRole.GIP)
            lead = await seed_user(setup, UserRole.GROUP_LEAD)
            decision = await bundle.service.create_decision(
                project_id=project.id,
                release_stage_id=stage.id,
                formulation="Исходная формулировка черновика решения",
                basis=ManagementDecisionBasis.RULE,
            )
            await setup.commit()
            project_id, decision_id = project.id, decision.id
            gip_id, lead_id = gip.id, lead.id

        locked = asyncio.Event()
        release = asyncio.Event()
        new_formulation = "Формулировка, изменённая под блокировкой до approve"

        async def do_update():
            async with AsyncSessionLocal() as session:
                bundle = _DecisionBundle(session)
                actor = await bundle.user_repo.get_by_id(lead_id)
                assert actor is not None
                preloaded = await bundle.service.get(decision_id)
                assert preloaded is not None
                assert preloaded.status is ManagementDecisionStatus.PROPOSED
                row = await bundle.decision_repo.get_for_update(decision_id)
                assert row is not None
                locked.set()
                await release.wait()
                updated = await bundle.service.update_decision_draft(
                    decision_id,
                    actor=actor,
                    changes={"formulation": new_formulation},
                    reason="правка под блокировкой",
                )
                await session.commit()
                return updated

        async def do_approve():
            async with AsyncSessionLocal() as session:
                bundle = _DecisionBundle(session)
                gip_user = await bundle.user_repo.get_by_id(gip_id)
                assert gip_user is not None
                # Как роут: чтение до блокировки видит proposed.
                preloaded = await bundle.service.get(decision_id)
                assert preloaded is not None
                assert preloaded.status is ManagementDecisionStatus.PROPOSED
                await locked.wait()
                approved = await bundle.service.approve(decision_id, gip_user)
                await session.commit()
                return approved

        update_task = asyncio.create_task(do_update())
        await locked.wait()
        approve_task = asyncio.create_task(do_approve())
        # Даём approve дойти до get_for_update и встать в ожидание блокировки.
        await asyncio.sleep(0.4)
        assert not approve_task.done(), "approve не ждёт блокировку правки"
        release.set()
        updated, approved = await asyncio.gather(update_task, approve_task)

        assert updated.formulation == new_formulation
        assert approved.status is ManagementDecisionStatus.APPROVED
        assert approved.formulation == new_formulation
        async with AsyncSessionLocal() as check:
            stored = await SqlAlchemyManagementDecisionRepository(check).get(
                decision_id
            )
            assert stored is not None
            assert stored.status is ManagementDecisionStatus.APPROVED
            assert stored.formulation == new_formulation
            draft_events = await check.scalar(
                select(func.count())
                .select_from(DecisionJournalModel)
                .where(
                    DecisionJournalModel.entity_type
                    == ENTITY_MANAGEMENT_DECISION,
                    DecisionJournalModel.entity_id == decision_id,
                    DecisionJournalModel.action
                    == ACTION_UPDATE_DECISION_DRAFT,
                )
            )
            assert draft_events == 1
        assert await decision_transitions(decision_id) == [
            "proposed",
            "approved",
        ]
    finally:
        await _cleanup(
            project_id=project_id,
            decision_id=decision_id,
            user_ids=[u for u in (gip_id, lead_id) if u],
            started=started,
        )
