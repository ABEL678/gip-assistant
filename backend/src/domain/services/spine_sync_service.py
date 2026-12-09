"""SpineSyncService — контракты К1/К2 вниз и К1 вверх (шаг 5.2).

К1 «Состав работ этапа» — двунаправленный:
- вниз: `push_backlog_items` (режимы `all` — утверждение состава ГИПом,
  `trace` — только элементы активного плана решения);
- вверх: `pull_k1_base_structures` + `ingest_k1_base_structures`
  (идемпотентная регистрация `ExternalIdLink`).

К2 «Рамка этапа»: `push_release_stage_calendar` — вехи-приёмки и календарная
рамка; кандидат цели цикла — только утверждённое ГИПом предложение.

PROVISIONAL: пути и payload К1/К2 вниз в действующем SPINE_CONTRACTS не
зафиксированы (планируемое Ф3.1). До прод-интеграции СОД значения временные —
блокер-долг `TASKS.md` §4; контракт в коде не меняется.
"""

from __future__ import annotations

import secrets
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal

from backend.src.domain.entities.backlog_item import BacklogItem
from backend.src.domain.entities.external_id_link import (
    ExternalIdLink,
    ExternalIdLinkConflictError,
)
from backend.src.domain.entities.implementation_plan import (
    ImplementationPlan,
    ImplementationPlanItem,
)
from backend.src.domain.entities.management_decision import ManagementDecision
from backend.src.domain.entities.release_stage import ReleaseStage
from backend.src.domain.entities.release_stage_milestone import (
    ReleaseStageMilestone,
)
from backend.src.domain.entities.spine_outbox import SpineOutboxEntry
from backend.src.domain.ports.external_structure_resolver import (
    ExternalStructureResolverPort,
)
from backend.src.domain.ports.repositories import (
    BacklogItemRepository,
    ExternalIdLinkRepository,
    ProjectRepository,
    ReleaseStageMilestoneRepository,
    ReleaseStageRepository,
    SpineCallLogRepository,
    UserRepository,
)
from backend.src.domain.ports.spine_port import (
    SpineRequest,
    SpineUnavailableError,
)
from backend.src.domain.services.spine_call_service import SpineCallService
from backend.src.domain.services.spine_outbox_service import SpineOutboxService
from backend.src.domain.value_objects.enums import (
    ExternalIdObjectType,
    ExternalIdSource,
    SpineCallStatus,
    SpineContract,
    UserRole,
)
from backend.src.domain.value_objects.spine import (
    ExternalStructure,
    ExternalStructureMapping,
    GoalCandidate,
    K1IngestResult,
    K1PullResult,
    K1PushResult,
    K2PushResult,
    call_key_for,
    canonical_json,
    link_idempotency_key,
    message_payload_version,
    payload_digest,
)

# PROVISIONAL: пути К1/К2 вниз (Ф3.1 СОД ещё не зафиксировал).
K1_SCHEMA = "k1-backlog-v1"
K2_SCHEMA = "k2-frame-v1"
K1_PATH_TEMPLATE = "/projects/{project_code}/backlog/sync/"
K2_PATH_TEMPLATE = "/projects/{project_code}/release-stage/sync/"


class SpineSyncService:
    """Синхронизация К1/К2 (вниз) и приём базовых структур (вверх)."""

    def __init__(
        self,
        *,
        stage_repo: ReleaseStageRepository,
        milestone_repo: ReleaseStageMilestoneRepository,
        project_repo: ProjectRepository,
        backlog_repo: BacklogItemRepository,
        link_repo: ExternalIdLinkRepository,
        log_repo: SpineCallLogRepository,
        user_repo: UserRepository,
        call_service: SpineCallService,
        outbox_service: SpineOutboxService,
        resolver: ExternalStructureResolverPort,
        project_structures_path: str = "",
    ) -> None:
        self._stage_repo = stage_repo
        self._milestone_repo = milestone_repo
        self._project_repo = project_repo
        self._backlog_repo = backlog_repo
        self._link_repo = link_repo
        self._log_repo = log_repo
        self._user_repo = user_repo
        self._call_service = call_service
        self._outbox_service = outbox_service
        self._resolver = resolver
        self._project_structures_path = project_structures_path

    # ------------------------------------------------------------------
    # Общие шаги
    # ------------------------------------------------------------------

    async def _ensure_stage_external_id(self, stage: ReleaseStage) -> str:
        """Стабильный идентификатор этапа: генерируется один раз до HTTP."""
        if stage.spine_external_id:
            return stage.spine_external_id
        stage.spine_external_id = f"gip-stage-{secrets.token_hex(8)}"
        await self._stage_repo.save(stage)
        if stage.spine_external_id is None:  # pragma: no cover - защита типов
            raise ValueError("не удалось сохранить spine_external_id этапа")
        return stage.spine_external_id

    async def _ensure_milestone_external_id(
        self, milestone: ReleaseStageMilestone
    ) -> str:
        if milestone.spine_external_id:
            return milestone.spine_external_id
        milestone.spine_external_id = f"gip-ms-{secrets.token_hex(8)}"
        await self._milestone_repo.save(milestone)
        if milestone.spine_external_id is None:  # pragma: no cover
            raise ValueError("не удалось сохранить spine_external_id вехи")
        return milestone.spine_external_id

    async def _active_link(
        self, object_type: ExternalIdObjectType, object_id: uuid.UUID
    ) -> ExternalIdLink | None:
        links = await self._link_repo.list_by_object(object_type, object_id)
        for link in links:
            if link.is_active:
                return link
        return None

    async def _external_id_for_item(self, item: BacklogItem) -> tuple[str, ExternalIdSource]:
        """Идентификатор обмена: приоритет СОД, иначе собственный (assistant)."""
        link = await self._active_link(ExternalIdObjectType.BACKLOG_ITEM, item.id)
        if link is not None:
            return link.external_id, link.source
        external_id = f"gip-backlog-{secrets.token_hex(8)}"
        if len(external_id) > 200:  # pragma: no cover - защита
            raise ValueError("external_id длиннее 200 символов")
        await self._link_repo.save(
            ExternalIdLink(
                object_type=ExternalIdObjectType.BACKLOG_ITEM,
                object_id=item.id,
                source=ExternalIdSource.ASSISTANT,
                external_id=external_id,
                payload_version=K1_SCHEMA,
                idempotency_key=link_idempotency_key(
                    ExternalIdSource.ASSISTANT, external_id, K1_SCHEMA
                ),
                payload_hash=None,
            )
        )
        return external_id, ExternalIdSource.ASSISTANT

    # ------------------------------------------------------------------
    # К1 вниз
    # ------------------------------------------------------------------

    async def push_backlog_items(
        self,
        release_stage_id: uuid.UUID,
        *,
        mode: Literal["all", "trace"] = "all",
        decision: ManagementDecision | None = None,
        plan: ImplementationPlan | None = None,
        force: bool = False,
    ) -> K1PushResult:
        stage = await self._stage_repo.get(release_stage_id)
        if stage is None:
            raise ValueError(f"релиз-этап не найден: {release_stage_id}")
        project = await self._project_repo.get_by_id(stage.project_id)
        if project is None:
            raise ValueError(f"проект не найден: {stage.project_id}")
        stage_external_id = await self._ensure_stage_external_id(stage)

        items = await self._backlog_repo.list_by_stage(release_stage_id)
        plan_items: dict[uuid.UUID, ImplementationPlanItem] = {
            pi.backlog_item_id: pi for pi in (plan.items if plan else [])
        }
        if mode == "trace":
            if plan is None:
                raise ValueError("режим trace требует активный план решения")
            items = [i for i in items if i.id in plan_items]
            if not items:
                raise ValueError("в плане нет элементов состава работ")

        external_ids: list[str] = []
        changed_payload: list[dict[str, Any]] = []
        registry_updates: list[dict[str, Any]] = []

        for item in items:
            external_id, source = await self._external_id_for_item(item)
            if len(external_id) > 200:
                raise ValueError(
                    f"external_id длиннее 200 символов: {external_id[:40]}…"
                )
            element = self._element_payload(
                item, external_id, plan_items.get(item.id)
            )
            version = message_payload_version(K1_SCHEMA, element)
            digest = payload_digest(element)
            link = await self._active_link(
                ExternalIdObjectType.BACKLOG_ITEM, item.id
            )
            external_ids.append(external_id)
            registry_updates.append(
                {
                    "external_id": external_id,
                    "object_type": ExternalIdObjectType.BACKLOG_ITEM.value,
                    "object_id": str(item.id),
                    "payload_version": version,
                    "payload_hash": digest,
                    "_source": source.value,
                }
            )
            if link is not None and link.payload_hash == digest:
                continue
            changed_payload.append(element)

        if not changed_payload:
            await self._call_service.record_skipped(
                contract=SpineContract.K1,
                external_ids=external_ids,
                payload_version=K1_SCHEMA,
                reason="all items unchanged",
            )
            return K1PushResult(
                status=SpineCallStatus.SKIPPED,
                external_ids=external_ids,
                skipped=True,
                diagnostics=["все элементы не изменены"],
            )

        body = {
            "payload_version": K1_SCHEMA,
            "project_code": project.code,
            "release_stage_external_id": stage_external_id,
            "items": changed_payload,
        }
        version = message_payload_version(K1_SCHEMA, body)
        call_key = call_key_for(
            project.code, stage_external_id, K1_SCHEMA, body
        )
        request = SpineRequest(
            contract=SpineContract.K1,
            path=K1_PATH_TEMPLATE.format(project_code=project.code),
            payload=body,
            payload_version=version,
            call_key=call_key,
            external_ids=external_ids,
            request_id=uuid.uuid4().hex,
        )
        try:
            response = await self._call_service.execute(request)
        except SpineUnavailableError as err:
            entry = await self._enqueue(
                contract=SpineContract.K1,
                path=request.path,
                body=body,
                version=version,
                call_key=call_key,
                external_ids=external_ids,
                mode=mode,
                registry_updates=registry_updates,
                decision=decision,
                plan=plan,
                error=str(err),
                force=force,
            )
            return K1PushResult(
                status=SpineCallStatus.FAILED,
                external_ids=external_ids,
                call_key=call_key,
                outbox_id=entry.id,
                items_sent=len(changed_payload),
                diagnostics=[f"очередь: {err}"],
            )

        if response.final_status == SpineCallStatus.SKIPPED:
            return K1PushResult(
                status=SpineCallStatus.SKIPPED,
                external_ids=external_ids,
                call_key=call_key,
                skipped=True,
                diagnostics=["спайн отключён"],
            )

        await self._commit_links(items, registry_updates)
        await self._outbox_service.supersede_pending(
            SpineContract.K1,
            external_ids,
            call_key,
            mode=mode,
            decision_id=decision.id if decision else None,
        )
        return K1PushResult(
            status=SpineCallStatus.OK,
            external_ids=external_ids,
            call_key=call_key,
            items_sent=len(changed_payload),
        )

    def _element_payload(
        self,
        item: BacklogItem,
        external_id: str,
        plan_item: ImplementationPlanItem | None,
    ) -> dict[str, Any]:
        element: dict[str, Any] = {
            "external_id": external_id,
            "formulation": item.formulation,
            "estimate_norm_hours": str(Decimal(str(item.estimate_norm_hours))),
            "priority": plan_item.priority
            if plan_item and plan_item.priority is not None
            else item.priority,
            "order_index": item.order_index,
            "section_code": item.section_code,
            "state": item.state.value,
        }
        if plan_item is not None:
            element["implementation_plan"] = {
                "plan_start_date": plan_item.plan_start_date.isoformat(),
                "plan_end_date": plan_item.plan_end_date.isoformat(),
                "man_hours": str(Decimal(str(plan_item.man_hours))),
                "dod_criteria": list(plan_item.dod_criteria),
            }
        return element

    async def _commit_links(
        self,
        items: list[BacklogItem],
        registry_updates: list[dict[str, Any]],
    ) -> None:
        by_object = {str(item.id): item for item in items}
        for update in registry_updates:
            item = by_object.get(update["object_id"])
            if item is None:
                continue
            source = ExternalIdSource(update.get("_source", "assistant"))
            await self._link_repo.supersede(
                ExternalIdLink(
                    object_type=ExternalIdObjectType.BACKLOG_ITEM,
                    object_id=item.id,
                    source=source,
                    external_id=update["external_id"],
                    payload_version=update["payload_version"],
                    idempotency_key=link_idempotency_key(
                        source,
                        update["external_id"],
                        update["payload_version"],
                    ),
                    payload_hash=update["payload_hash"],
                )
            )

    async def _enqueue(
        self,
        *,
        contract: SpineContract,
        path: str,
        body: dict[str, Any],
        version: str,
        call_key: str,
        external_ids: list[str],
        mode: str,
        registry_updates: list[dict[str, Any]] | None,
        decision: ManagementDecision | None,
        plan: ImplementationPlan | None,
        error: str,
        force: bool,
    ) -> SpineOutboxEntry:
        clean_updates: list[dict[str, Any]] = []
        for update in registry_updates or []:
            clean = {k: v for k, v in update.items() if not k.startswith("_")}
            # Источник ссылки сохраняется для доставки из очереди (иначе
            # SOD-ссылка превратится в assistant — §2 п.2 плана).
            if "_source" in update:
                clean["source"] = update["_source"]
            clean_updates.append(clean)
        entry = SpineOutboxEntry(
            contract=contract,
            method="POST",
            path=path,
            payload=body,
            payload_version=version,
            call_key=call_key,
            mode=mode,
            external_ids=external_ids,
            management_decision_id=decision.id if decision else None,
            implementation_plan_id=plan.id if plan else None,
            registry_updates=clean_updates,
            last_error=error[:500],
        )
        return await self._outbox_service.enqueue(entry, force=force)

    # ------------------------------------------------------------------
    # К2
    # ------------------------------------------------------------------

    async def push_release_stage_calendar(
        self,
        release_stage_id: uuid.UUID,
        *,
        goal_candidate: GoalCandidate | None = None,
        decision: ManagementDecision | None = None,
        plan: ImplementationPlan | None = None,
        force: bool = False,
    ) -> K2PushResult:
        stage = await self._stage_repo.get(release_stage_id)
        if stage is None:
            raise ValueError(f"релиз-этап не найден: {release_stage_id}")
        project = await self._project_repo.get_by_id(stage.project_id)
        if project is None:
            raise ValueError(f"проект не найден: {stage.project_id}")
        stage_external_id = await self._ensure_stage_external_id(stage)

        candidate_payload = await self._goal_candidate_payload(goal_candidate)
        milestones = await self._milestone_repo.list_by_stage(release_stage_id)
        milestone_payload: list[dict[str, Any]] = []
        milestone_ids: list[str] = []
        for milestone in milestones:
            external_id = await self._ensure_milestone_external_id(milestone)
            milestone_ids.append(external_id)
            milestone_payload.append(
                {
                    "external_id": external_id,
                    "formulation": milestone.formulation,
                    "milestone_type": milestone.milestone_type.value,
                    "planned_date": milestone.planned_date.isoformat()
                    if milestone.planned_date
                    else None,
                }
            )

        body = {
            "payload_version": K2_SCHEMA,
            "project_code": project.code,
            "external_id": stage_external_id,
            "stage": stage.stage.value,
            "name": stage.name,
            "planned_start_date": stage.planned_start_date.isoformat()
            if stage.planned_start_date
            else None,
            "planned_end_date": stage.planned_end_date.isoformat()
            if stage.planned_end_date
            else None,
            "milestones": milestone_payload,
            "goal_candidate": candidate_payload,
            "notified_by_owner": False,
        }
        version = message_payload_version(K2_SCHEMA, body)
        external_ids = [stage_external_id, *milestone_ids]

        last_ok = await self._log_repo.last_ok(
            SpineContract.K2, stage_external_id
        )
        if last_ok is not None and last_ok.payload_version == version:
            await self._call_service.record_skipped(
                contract=SpineContract.K2,
                external_ids=external_ids,
                payload_version=version,
                reason="frame unchanged",
            )
            return K2PushResult(
                status=SpineCallStatus.SKIPPED,
                external_ids=external_ids,
                skipped=True,
                diagnostics=["рамка не изменена"],
            )

        call_key = call_key_for(
            project.code, stage_external_id, K2_SCHEMA, body
        )
        request = SpineRequest(
            contract=SpineContract.K2,
            path=K2_PATH_TEMPLATE.format(project_code=project.code),
            payload=body,
            payload_version=version,
            call_key=call_key,
            external_ids=external_ids,
            request_id=uuid.uuid4().hex,
        )
        try:
            response = await self._call_service.execute(request)
        except SpineUnavailableError as err:
            entry = await self._enqueue(
                contract=SpineContract.K2,
                path=request.path,
                body=body,
                version=version,
                call_key=call_key,
                external_ids=external_ids,
                mode="trace" if decision else "all",
                registry_updates=None,
                decision=decision,
                plan=plan,
                error=str(err),
                force=force,
            )
            return K2PushResult(
                status=SpineCallStatus.FAILED,
                external_ids=external_ids,
                call_key=call_key,
                outbox_id=entry.id,
                diagnostics=[f"очередь: {err}"],
            )

        if response.final_status == SpineCallStatus.SKIPPED:
            return K2PushResult(
                status=SpineCallStatus.SKIPPED,
                external_ids=external_ids,
                call_key=call_key,
                skipped=True,
                diagnostics=["спайн отключён"],
            )
        # Успешная новая рамка гасит прежние pending-строки K2 того же
        # режима/решения: старая версия не должна перезаписать новую.
        await self._outbox_service.supersede_pending(
            SpineContract.K2,
            external_ids,
            call_key,
            mode="trace" if decision else "all",
            decision_id=decision.id if decision else None,
        )
        return K2PushResult(
            status=SpineCallStatus.OK,
            external_ids=external_ids,
            call_key=call_key,
        )

    async def _goal_candidate_payload(
        self, candidate: GoalCandidate | None
    ) -> dict[str, Any] | None:
        if candidate is None:
            return None
        if candidate.approved_by is None or candidate.approved_at is None:
            raise ValueError("кандидат цели не утверждён ГИПом")
        approved_at = candidate.approved_at
        if approved_at.tzinfo is None:
            approved_at = approved_at.replace(tzinfo=UTC)
        if approved_at > datetime.now(UTC):
            raise ValueError("approved_at кандидата цели в будущем")
        user = await self._user_repo.get_by_id(candidate.approved_by)
        if user is None or user.role != UserRole.GIP:
            raise ValueError("кандидат цели утверждён не ГИПом")
        if not 10 <= len(candidate.formulation.strip()) <= 500:
            raise ValueError("формулировка кандидата цели: 10–500 символов")
        # UUID `approved_by` в payload НЕ уходит (§0.3 п. 2).
        return {
            "formulation": candidate.formulation,
            "approved_at": approved_at.isoformat(),
            "approved_by_gip": True,
        }

    # ------------------------------------------------------------------
    # К1 вверх
    # ------------------------------------------------------------------

    async def pull_k1_base_structures(self, project_code: str) -> K1PullResult:
        if not self._project_structures_path:
            await self._call_service.record_skipped(
                contract=SpineContract.K1,
                external_ids=[project_code],
                payload_version=None,
                reason="pull disabled",
            )
            return K1PullResult(
                skipped=True, diagnostics=["pull отключён (нет пути)"]
            )
        request = SpineRequest(
            contract=SpineContract.K1,
            method="GET",
            path=self._project_structures_path.format(
                project_code=project_code
            ),
            payload={},
            payload_version="k1-base-v1",
            call_key=f"call:get-k1-base-{project_code}",
            external_ids=[project_code],
            request_id=uuid.uuid4().hex,
        )
        response = await self._call_service.execute(request)
        body = response.body or {}
        raw_items: list[dict[str, Any]] = []
        for key in ("structures", "specifications", "tasks", "items"):
            value = body.get(key)
            if isinstance(value, list):
                raw_items.extend(v for v in value if isinstance(v, dict))
        structures: list[ExternalStructure] = []
        unmatched: list[ExternalStructure] = []
        for raw in raw_items:
            external_id = str(raw.get("external_id") or "").strip()
            if not external_id:
                continue
            structure = ExternalStructure(
                external_id=external_id,
                object_type=None,
                payload_version=str(raw.get("payload_version") or "k1-base-v1"),
                payload_hash=raw.get("payload_hash"),
                formulation=raw.get("formulation") or raw.get("name"),
                raw=raw,
            )
            structures.append(structure)
            unmatched.append(structure)
        return K1PullResult(structures=structures, unmatched=unmatched)

    async def ingest_k1_base_structures(
        self,
        project_code: str,
        structures: list[ExternalStructure],
        mappings: list[ExternalStructureMapping],
    ) -> K1IngestResult:
        by_external = {s.external_id: s for s in structures}
        result = K1IngestResult()
        for mapping in mappings:
            structure = by_external.get(mapping.external_id)
            if structure is None:
                result.unmatched.append(mapping.external_id)
                continue
            if not await self._resolver.exists(
                mapping.object_type, mapping.object_id
            ):
                result.unsupported.append(mapping.external_id)
                continue
            payload_version = structure.payload_version
            link = ExternalIdLink(
                object_type=mapping.object_type,
                object_id=mapping.object_id,
                source=ExternalIdSource.SOD,
                external_id=mapping.external_id,
                payload_version=payload_version,
                idempotency_key=link_idempotency_key(
                    ExternalIdSource.SOD, mapping.external_id, payload_version
                ),
                payload_hash=structure.payload_hash,
            )
            try:
                await self._link_repo.supersede(link)
            except ExternalIdLinkConflictError as err:
                result.diagnostics.append(
                    f"{mapping.external_id}: {type(err).__name__}: {err}"
                )
                continue
            result.registered.append(mapping.external_id)
        for structure in structures:
            if not any(
                m.external_id == structure.external_id for m in mappings
            ):
                result.diagnostics.append(
                    f"{structure.external_id}: нет маппинга ({project_code})"
                )
                result.unmatched.append(structure.external_id)
        result.registered = list(dict.fromkeys(result.registered))
        return result


# ---------- Канонизация (для тестов и повторного использования) ----------


def canonical_body(body: dict[str, Any]) -> str:
    """Каноническая форма тела (sort_keys, без пробелов)."""
    return canonical_json(body)


def body_digest(body: dict[str, Any]) -> str:
    """sha256 канонического тела."""
    return payload_digest(body)
