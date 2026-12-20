"""SpineSyncService — контракты К1/К2 вниз, К1 вверх и pull К3/К4/К5.

К1 «Состав работ этапа» — двунаправленный:
- вниз: `push_backlog_items` (режимы `all` — утверждение состава ГИПом,
  `trace` — только элементы активного плана решения);
- вверх: `pull_k1_base_structures` + `ingest_k1_base_structures`
  (идемпотентная регистрация `ExternalIdLink`).

К2 «Рамка этапа»: `push_release_stage_calendar` — вехи-приёмки и календарная
рамка; кандидат цели цикла — только утверждённое ГИПом предложение.

К3/К4/К5 (шаг 5.3, ред. 5 — **pull**): ассистент — клиент СОД, читает факты
через `SpinePort` и применяет их идемпотентно. Двухфазно: ответ → проверки
(схема/версии, этап/проект, валидация фактов, дедупликация) → запись фактов
→ одна строка журнала применения (`from_sod`). Отказ — результат `rejected`
без исключения и без частичной записи.

Пути, схемы и payload К1/К2 вниз и К3/К4/К5 вверх — **финальные** по
SPINE_CONTRACTS_K1_K5 ред. 2.7: сводка путей и схем — §4 (К1 вниз — §5.1,
К2 — §5.2, pull К3–К5 — §5.3/§5.8); `payload_version` — `<schema>.<hash12>`
канонического JSON (для pull-конверта — весь конверт, кроме `generated_at`
и самого `payload_version`, дополнение к ред. 2.7 §4.1/§4.2). Смена пути
или схемы — только через `-v2` (ломающее изменение контракта).
"""

from __future__ import annotations

import logging
import secrets
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal

from backend.src.domain.entities.backlog_item import BacklogItem
from backend.src.domain.entities.decision import Decision
from backend.src.domain.entities.external_id_link import (
    ExternalIdLink,
    ExternalIdLinkConflictError,
)
from backend.src.domain.entities.implementation_plan import (
    ImplementationPlan,
    ImplementationPlanItem,
)
from backend.src.domain.entities.management_decision import ManagementDecision
from backend.src.domain.entities.presentation_outcome import PresentationOutcome
from backend.src.domain.entities.project import Project
from backend.src.domain.entities.project_section import ProjectSection
from backend.src.domain.entities.release_stage import ReleaseStage
from backend.src.domain.entities.release_stage_milestone import (
    ReleaseStageMilestone,
)
from backend.src.domain.entities.spine_outbox import SpineOutboxEntry
from backend.src.domain.entities.stage_progress import StageProgress
from backend.src.domain.entities.task import Task
from backend.src.domain.ports.external_structure_resolver import (
    ExternalStructureResolverPort,
)
from backend.src.domain.ports.repositories import (
    BacklogItemRepository,
    DecisionRepository,
    ExternalIdLinkRepository,
    PresentationOutcomeRepository,
    ProjectRepository,
    ProjectSectionRepository,
    ReleaseStageMilestoneRepository,
    ReleaseStageRepository,
    SpineCallLogRepository,
    StageProgressRepository,
    TaskRepository,
    UserRepository,
)
from backend.src.domain.ports.spine_port import (
    SpineAuthError,
    SpineNotFoundError,
    SpinePayloadConflictError,
    SpinePayloadRejectedError,
    SpineRequest,
    SpineScopeError,
    SpineUnavailableError,
)
from backend.src.domain.services.remark_mapping import map_remarks
from backend.src.domain.services.spine_call_service import SpineCallService
from backend.src.domain.services.spine_outbox_service import SpineOutboxService
from backend.src.domain.services.spine_pull_validation import (
    PullValidationError,
    k4_completeness,
    k5_completeness,
    parse_k0_preset,
    parse_k0_sections,
    parse_k3,
    parse_k3_coverage,
    parse_k4,
    parse_k5_snapshot,
)
from backend.src.domain.value_objects.enums import (
    DecisionState,
    DecisionType,
    ExternalIdObjectType,
    ExternalIdSource,
    ObjectType,
    SectionMirrorState,
    SpineCallStatus,
    SpineContract,
    StageType,
    TaskStatus,
    UserRole,
)
from backend.src.domain.value_objects.release_stage_scope import (
    SectionScopeOutcome,
    classify_section_scope_refusal,
    section_scope_payload,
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
    fact_payload,
    fact_payload_version,
    link_idempotency_key,
    message_payload_version,
    parse_rejected_elements,
    payload_digest,
)
from backend.src.domain.value_objects.spine_mirror import (
    K0_PRESET_PATH,
    K0_PRESET_SCHEMA,
    K0_SECTIONS_PATH,
    K0_SECTIONS_SCHEMA,
    MIRROR_STATUS_SKIPPED,
    K0PresetPullResult,
    K0SectionsPullResult,
)
from backend.src.domain.value_objects.spine_pull import (
    K4_PULL_STATUS_BY_STATE,
    K4_STATE_EMPTY,
    K4_STATE_NOT_IMPLEMENTED,
    K5_PULL_STATUS_BY_STATE,
    K5_STATE_EMPTY,
    K5_STATE_NOT_IMPLEMENTED,
    PULL_STATUS_DUPLICATE,
    PULL_STATUS_NOT_FOUND,
    PULL_STATUS_OK,
    PULL_STATUS_REJECTED,
    PULL_STATUS_UNAVAILABLE,
    K3PullResult,
    K4PullResult,
    K5Presentation,
    K5PullResult,
)

logger = logging.getLogger(__name__)

# К1/К2 вниз: пути и схемы финальные (SPINE_CONTRACTS_K1_K5 ред. 2.7, §4,
# §5.1/§5.2). Схема К2 — `k2-stage-v1`: имя зафиксировано контрактом (В9,
# §5.2) и согласовано с приёмной стороной (пакет С4,
# `POST /api/v1/projects/{code}/release-stage/sync/`). Прежнее `k2-frame-v1`
# было временным обозначением
# рамки до П5; поля груза при смене имени не менялись, добавлено одно
# необязательное (`section_scope`, §5.2 «Дополнение 2.1») — старый потребитель
# без него работает как раньше, по всем разделам.
K1_SCHEMA = "k1-backlog-v1"

# Пределы длины формулировки элемента К1 (аудит К1, B2 — согласование сторон).
# ГИП — источник истины по составу работ (§1.1): собственный предел 1000
# символов (`application/dto/spine.py`, `String(1000)` в модели, уже введённые
# данные им ограничены). Приёмник СОД сейчас принимает 500 и отклоняет более
# длинные элементы проверкой полей; решение аудита — привести приёмник к 1000
# (ревизия 2.7, миграция на стороне СОД, вне этого репозитория).
# Сужать ГИП до 500 нельзя: легальные (по собственному API) данные стали бы
# неотправляемыми без возможности исправить их через API (§7.1, B2 аудита).
GIP_FORMULATION_MAX_LENGTH = 1000
SOD_FORMULATION_MAX_LENGTH = 500
K2_SCHEMA = "k2-stage-v1"
K1_PATH_TEMPLATE = "/projects/{project_code}/backlog/sync/"
K2_PATH_TEMPLATE = "/projects/{project_code}/release-stage/sync/"

# Поддерживаемые схемы pull — финальные по SPINE_CONTRACTS_K1_K5 ред. 2.7,
# §4 (`k3-sets-v1`, `k4-speed-v1`, `k5-presentations-v1`). Список упорядочен
# от старых к новым; исторические схемы не удаляются, иначе валидный апгрейд
# был бы отвергнут как «вне поддерживаемых».
PULL_SCHEMAS: dict[SpineContract, tuple[str, ...]] = {
    SpineContract.K3: ("k3-sets-v1",),
    SpineContract.K4: ("k4-speed-v1",),
    SpineContract.K5: ("k5-presentations-v1",),
}

# Пути GET к СОД — финальные по SPINE_CONTRACTS_K1_K5 ред. 2.7, §4
# (сводка путей и схем).
PULL_PATHS: dict[SpineContract, str] = {
    SpineContract.K3: "/projects/{project_code}/increments/",
    SpineContract.K4: "/projects/{project_code}/speed/",
    SpineContract.K5: "/projects/{project_code}/presentations/",
}

#: Обязательный query-параметр К3/К4/К5 (§4 ред. 2.7). После П2 это фильтр по
#: **группировке циклов** (этапу выпуска), а не по проектной сущности (§5.3):
#: без него СОД не знает, какой этап считать, и отдаёт пустой ответ или `400`.
PULL_QUERY_PARAM = "release_stage_external_id"


def pull_query_params(stage_external_id: str) -> dict[str, str]:
    """Query-параметры pull-контрактов К3/К4/К5 (§4 ред. 2.5).

    Параметр обязателен для всех трёх контрактов (§4.3 ред. 2.7): рабочий
    режим К4/К5 — частичный `200` с `not_implemented[]`, `501` — состояние
    «источника нет»; контракт задаёт форму запроса, а не текущую готовность
    СОД — иначе при включении источника пришлось бы править клиент.
    """
    return {PULL_QUERY_PARAM: stage_external_id}


def schema_number(schema: str | None) -> int | None:
    """Номер версии схемы из `-vN` (`k3-sets-v2` → 2); None — не разбирается."""
    if not schema:
        return None
    head = schema.split(".", 1)[0]
    marker = head.rfind("-v")
    if marker < 0:
        return None
    tail = head[marker + 2 :]
    return int(tail) if tail.isdigit() else None


def payload_schema(payload_version: str | None) -> str | None:
    """Схема из хранимой версии `<schema>.<hash12>`."""
    if not payload_version:
        return None
    return payload_version.split(".", 1)[0]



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
        stage_progress_repo: StageProgressRepository | None = None,
        presentation_outcome_repo: PresentationOutcomeRepository | None = None,
        task_repo: TaskRepository | None = None,
        decision_repo: DecisionRepository | None = None,
        section_repo: ProjectSectionRepository | None = None,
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
        # Шаг 5.3 (pull К3/К4/К5): обязательны только для pull-методов.
        self._progress_repo = stage_progress_repo
        self._outcome_repo = presentation_outcome_repo
        self._task_repo = task_repo
        self._decision_repo = decision_repo
        # Ред. 2.1 (К0-a/К0-b): репозиторий разделов нужен только зеркалу
        # состава; без него pull разделов отвечает `skipped`, не падая.
        self._section_repo = section_repo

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

        # Готовим заранее: у приёмника свой предел формулировки (аудит К1, B2),
        # и человек должен узнать о расхождении в том же ответе, что и об
        # успехе, а не из тихого отказа через сутки.
        too_long = [
            str(element["external_id"])
            for element in changed_payload
            if len(str(element.get("formulation") or ""))
            > SOD_FORMULATION_MAX_LENGTH
        ]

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
        except (SpineUnavailableError, SpineNotFoundError) as err:
            # 404 на push — не «недоступность», но поведение push оставлено
            # прежним: недоставленное уходит в очередь. Отдельная политика для
            # 404 на push — вне этой задачи; здесь важно, что класс стал
            # отдельным (pull различает `not_found`, §2.3) и не потерялся.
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

        # §7.3 ред. 2.7 / аудит К1 (B1): элементы из `rejected[]` НЕ считаются
        # доставленными. Их `payload_hash` не фиксируется, поэтому следующий
        # проход отправит их снова; иначе `2xx` от СОД навсегда прятал бы
        # отклонённый элемент (совпадение хеша → вечный пропуск, :375).
        # Принятые элементы фиксируются как раньше — идемпотентность цела.
        rejected = parse_rejected_elements(response.body)
        rejected_ids = {record.external_id for record in rejected}
        delivered_updates = [
            update
            for update in registry_updates
            if update["external_id"] not in rejected_ids
        ]
        await self._commit_links(items, delivered_updates)

        await self._outbox_service.supersede_pending(
            SpineContract.K1,
            external_ids,
            call_key,
            mode=mode,
            decision_id=decision.id if decision else None,
        )
        rejected_diagnostics = [record.as_diagnostic() for record in rejected]
        if rejected:
            logger.warning(
                "К1: СОД отклонил %d из %d элементов — повтор обязателен: %s",
                len(rejected),
                len(changed_payload),
                "; ".join(rejected_diagnostics)[:800],
            )
        if too_long:
            logger.warning(
                "К1: формулировка длиннее предела приёмника у элементов: %s",
                ", ".join(too_long)[:400],
            )
            rejected_diagnostics.append(
                "формулировка длиннее "
                f"{SOD_FORMULATION_MAX_LENGTH} символов у элементов "
                f"{', '.join(too_long)}: приёмник СОД отклонит их, пока предел "
                f"не приведён к {GIP_FORMULATION_MAX_LENGTH} (ревизия 2.7) — "
                "сократите текст или дождитесь расширения предела в СОД"
            )
        return K1PushResult(
            status=SpineCallStatus.OK,
            external_ids=external_ids,
            call_key=call_key,
            items_sent=len(changed_payload),
            rejected=rejected,
            diagnostics=rejected_diagnostics,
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
            # Состояние этапа — поле §5.2 «обяз. да»: без него приёмная
            # сторона отвечает `422 payload_rejected` на **любой** К2, то есть
            # ни рамка, ни область до записи не доходят (аудит Г9, M3).
            "status": stage.status.value,
            "planned_start_date": stage.planned_start_date.isoformat()
            if stage.planned_start_date
            else None,
            "planned_end_date": stage.planned_end_date.isoformat()
            if stage.planned_end_date
            else None,
            # Фактическая рамка — границы этапа по §5.2 (необязательные поля:
            # `null` значит «факта ещё нет», а не «не передали»).
            "actual_start_date": stage.actual_start_date.isoformat()
            if stage.actual_start_date
            else None,
            "actual_end_date": stage.actual_end_date.isoformat()
            if stage.actual_end_date
            else None,
            "milestones": milestone_payload,
            "goal_candidate": candidate_payload,
            "notified_by_owner": False,
        }
        # Область этапа (П5, §5.2.1): `section_codes` впервые уходит в СОД
        # кодами без наименований. Пустой список даёт **отсутствие** поля —
        # «все разделы» (`.update({})` ничего не добавляет), `[]` в груз не
        # попадает никогда (§8 Г9). Дефектная область (все коды пусты) даёт
        # `ValueError` до сети: молча расширить её до «всех разделов» нельзя.
        body.update(section_scope_payload(stage.section_codes))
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
        except SpinePayloadConflictError as err:
            # 409 от СОД на К2 (пакет Г9, §5.2.1/§7.1/§5.5): один HTTP-код
            # несёт несколько разных смыслов, и человеку их нельзя показывать
            # одинаково.
            #
            # - `state_conflict` + `details.unknown_section_codes` — «кода нет в
            #   актуальном составе К0-a»: запись не создана, лечится
            #   обновлением состава и повтором того же груза (§8 Г9: «обновите
            #   К0-a и повторите», а не сбой сети);
            # - `state_conflict` + `details.reason="external_id_object_mismatch"`
            #   — идентификатор этапа занят другой записью (§7.1): обновление
            #   состава тут не лечит, поэтому и текст другой (аудит Г9, M1);
            # - `state_conflict` без распознанного `reason` — общее честное
            #   «причина не детализирована», а не выдуманный диагноз;
            # - `idempotency_conflict` и 409 без конверта — прежнее поведение:
            #   исключение уходит в общий маппинг ошибок спайна. Подставлять
            #   здесь диагноз про К0-a значило бы врать о причине (§5.5).
            refusal = classify_section_scope_refusal(
                code=err.code, reason=err.reason, details=err.details
            )
            if refusal is None:
                raise
            logger.warning(
                "К2: СОД отклонил этап %s (%s): %s",
                stage_external_id,
                refusal.outcome,
                ", ".join(refusal.unknown_section_codes) or "список не прислан",
            )
            if refusal.outcome == SectionScopeOutcome.UNKNOWN_SECTIONS.value:
                diagnostic = (
                    "СОД не нашёл в составе разделы области этапа: "
                    + (", ".join(refusal.unknown_section_codes) or "список не прислан")
                )
            else:
                diagnostic = f"СОД отклонил запись этапа: {refusal.outcome}"
            return K2PushResult(
                status=SpineCallStatus.FAILED,
                external_ids=external_ids,
                call_key=call_key,
                outcome=refusal.outcome,
                message=refusal.message,
                unknown_section_codes=list(refusal.unknown_section_codes),
                diagnostics=[diagnostic],
            )
        except (SpineUnavailableError, SpineNotFoundError) as err:
            # См. комментарий в push_backlog_items: 404 сохраняет прежний путь
            # «недоставленное → очередь».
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

    # ------------------------------------------------------------------
    # К3/К4/К5 вверх — pull (шаг 5.3)
    # ------------------------------------------------------------------

    async def pull_k3(self, release_stage_id: uuid.UUID) -> K3PullResult:
        """Pull К3: статусы комплектов (append-only снимки + журнал)."""
        contract = SpineContract.K3
        start = await self._start_pull(contract, release_stage_id)
        if start.rejection:
            return K3PullResult(
                status=PULL_STATUS_REJECTED,
                diagnostics=[await self._reject_pull(start, start.rejection)],
                fetched_at=datetime.now(UTC),
            )
        try:
            facts = parse_k3(start.body)
            coverage, coverage_diagnostics = parse_k3_coverage(start.body)
        except PullValidationError as err:
            # Отказ разбора: ответ сохраняется в журнале целиком — расхождение
            # покрытия (§5.8.1 п. 4) разбирает человек, а не глазами в логах
            # СОД. Записи фактов нет: отказ до применения.
            return await self._rejected_k3(
                start, str(err), response_body=start.body
            )

        for fact in facts:
            reason = await self._version_rejection(start, fact.external_id)
            if reason is not None:
                return await self._rejected_k3(start, reason)

        received_at = datetime.now(UTC)
        raw_by_id = {
            str(item.get("external_id")): item
            for item in start.body.get("increments") or []
            if isinstance(item, dict)
        }
        accepted = 0
        duplicates = 0
        for fact in facts:
            # Версия и хеш — на факт: инкрементальный ответ не должен
            # переотправлять неизменные комплекты под новым ключом.
            raw_fact = dict(raw_by_id.get(fact.external_id) or {})
            fact_version = message_payload_version(start.schema, raw_fact)
            fact_hash = payload_digest(raw_fact)
            if await self._progress_repo.exists(
                contract,
                ExternalIdSource.SOD,
                fact.external_id,
                fact_version,
            ):
                duplicates += 1
                continue
            inserted = await self._progress_repo.add_if_absent(
                StageProgress(
                    release_stage_id=release_stage_id,
                    contract=contract,
                    external_id=fact.external_id,
                    increment_status=fact.status,
                    status_changed_at=fact.status_changed_at,
                    backlog_item_external_ids=list(
                        fact.backlog_item_external_ids
                    ),
                    source=ExternalIdSource.SOD,
                    payload_version=fact_version,
                    payload_hash=fact_hash,
                    raw=raw_fact,
                    received_at=received_at,
                )
            )
            if inserted:
                accepted += 1
            else:
                duplicates += 1

        # Отчёт о покрытии (§5.8) — один снимок на **этап**, по образцу К4:
        # `external_id` = id этапа, версия — версия факта (правило 3 §5.8:
        # смена области меняет версию снимка, даже если комплекты не менялись;
        # блок покрытия входит в канонический JSON факта). Версия берётся та
        # же, что у pull'а: `generated_at` в неё не входит (§7.1), иначе
        # холостой повтор создавал бы новый снимок.
        coverage_version: str | None = None
        coverage_stored = False
        if coverage is not None:
            coverage_version = start.payload_version
            coverage_stored = await self._progress_repo.add_if_absent(
                StageProgress(
                    release_stage_id=release_stage_id,
                    contract=contract,
                    external_id=start.stage_external_id,
                    payload_version=coverage_version,
                    coverage_applied=coverage.coverage_applied,
                    section_scope=(
                        None
                        if coverage.section_scope is None
                        else list(coverage.section_scope)
                    ),
                    section_coverage=(
                        None
                        if coverage.section_coverage is None
                        else [row.as_dict() for row in coverage.section_coverage]
                    ),
                    uncovered_sections=list(coverage.uncovered_sections),
                    out_of_scope_waves=coverage.out_of_scope_waves,
                    source=ExternalIdSource.SOD,
                    payload_hash=start.payload_hash,
                    raw=dict(start.body),
                    received_at=received_at,
                )
            )

        await self._call_service.record_inbound(
            contract=contract,
            external_ids=[
                start.stage_external_id,
                *[fact.external_id for fact in facts],
            ],
            payload_version=start.payload_version,
            # `skipped` — «применять было нечего». Снимок покрытия — тоже
            # применённый факт (§5.8), поэтому pull с пустым `increments[]`,
            # но записанным покрытием обязан попадать в журнал как `ok`:
            # иначе `from_sod=skipped` читается как «ничего не применено»,
            # хотя строка `stage_progress` появилась (дефект N1 прогона К3).
            status=SpineCallStatus.SKIPPED
            if not facts and not coverage_stored
            else SpineCallStatus.OK,
            request_id=start.request_id,
        )
        return K3PullResult(
            # Снимок покрытия — тоже новый факт: pull, где комплекты не
            # менялись, а область сменилась, не должен отвечать «duplicate».
            status=self._pull_status(
                accepted + (1 if coverage_stored else 0), duplicates
            ),
            increments=facts,
            accepted=accepted,
            duplicates=duplicates,
            diagnostics=[
                *coverage_diagnostics,
                *(
                    coverage.diagnostics
                    if coverage is not None
                    else []
                ),
            ],
            payload_version=start.payload_version,
            fetched_at=received_at,
            coverage=coverage,
            coverage_version=coverage_version,
            coverage_stored=coverage_stored,
        )

    async def pull_k4(self, release_stage_id: uuid.UUID) -> K4PullResult:
        """Pull К4: скорость, burn-up, прогноз приёмки и отклонение от плана."""
        contract = SpineContract.K4
        start = await self._start_pull(contract, release_stage_id)
        if start.rejection:
            return K4PullResult(
                status=PULL_STATUS_REJECTED,
                diagnostics=[await self._reject_pull(start, start.rejection)],
                fetched_at=datetime.now(UTC),
            )
        try:
            snapshot = parse_k4(start.body)
        except PullValidationError as err:
            return await self._rejected_k4(start, str(err))

        reason = await self._version_rejection(start, start.stage_external_id)
        if reason is not None:
            return await self._rejected_k4(start, reason)

        # Полнота конверта: пустой/частичный ответ не должен выглядеть как
        # полный факт (дефект «молча пустая панель», аудит 2026-12-15).
        completeness = snapshot.completeness or k4_completeness(snapshot)
        data_ready = completeness.state not in (
            K4_STATE_EMPTY,
            K4_STATE_NOT_IMPLEMENTED,
        )
        diagnostics: list[str] = []
        if not completeness.is_complete and completeness.reason:
            diagnostics.append(completeness.reason)

        digest = start.payload_hash or payload_digest(fact_payload(start.body))
        received_at = datetime.now(UTC)
        accepted = 0
        duplicates = 0
        if await self._progress_repo.exists(
            contract,
            ExternalIdSource.SOD,
            start.stage_external_id,
            start.payload_version or "",
        ):
            duplicates = 1
        else:
            inserted = await self._progress_repo.add_if_absent(
                StageProgress(
                    release_stage_id=release_stage_id,
                    contract=contract,
                    external_id=start.stage_external_id,
                    norm_hours_accepted=snapshot.norm_hours_accepted,
                    norm_hours_total=snapshot.norm_hours_total,
                    burnup=[
                        {
                            "section_code": section.section_code,
                            "accepted_norm_hours": str(
                                section.accepted_norm_hours
                            ),
                            "total_norm_hours": str(section.total_norm_hours),
                        }
                        for section in snapshot.burnup
                    ],
                    increments=[
                        {
                            "external_id": norm.external_id,
                            "norm_hours_accepted": str(
                                norm.norm_hours_accepted
                            ),
                        }
                        for norm in snapshot.increments
                    ],
                    forecast_acceptance_date=(
                        snapshot.forecast_acceptance_date
                    ),
                    forecast_generated_at=snapshot.forecast_generated_at,
                    plan_deviation_norm_hours=(
                        snapshot.plan_deviation_norm_hours
                    ),
                    plan_deviation_days=snapshot.plan_deviation_days,
                    # Причина «данных ещё нет» хранится рядом с фактом, чтобы
                    # UI объяснял пустую панель, а не молчал.
                    data_state=completeness.state,
                    completeness=completeness.as_dict(),
                    source=ExternalIdSource.SOD,
                    payload_version=start.payload_version or start.schema,
                    payload_hash=digest,
                    raw=dict(start.body),
                    received_at=received_at,
                )
            )
            accepted = 1 if inserted else 0
            duplicates = 0 if inserted else 1

        await self._call_service.record_inbound(
            contract=contract,
            external_ids=[start.stage_external_id],
            payload_version=start.payload_version,
            # Пустой конверт — состоявшийся вызов без факта: успех не рапортуем.
            status=(
                SpineCallStatus.OK if data_ready else SpineCallStatus.SKIPPED
            ),
            request_id=start.request_id,
        )
        return K4PullResult(
            # `ok` зарезервирован за полным фактом: иначе пустой конверт снова
            # читался бы как «всё хорошо, просто ноль».
            status=(
                self._pull_status(accepted, duplicates)
                if completeness.is_complete
                else K4_PULL_STATUS_BY_STATE.get(
                    completeness.state, PULL_STATUS_OK
                )
            ),
            accepted=accepted,
            duplicates=duplicates,
            diagnostics=diagnostics,
            payload_version=start.payload_version,
            fetched_at=received_at,
            completeness=completeness,
        )

    async def pull_k5(self, release_stage_id: uuid.UUID) -> K5PullResult:
        """Pull К5: исходы предъявлений; замечания → Task/Decision."""
        contract = SpineContract.K5
        start = await self._start_pull(contract, release_stage_id)
        if start.rejection:
            return K5PullResult(
                status=PULL_STATUS_REJECTED,
                diagnostics=[await self._reject_pull(start, start.rejection)],
                fetched_at=datetime.now(UTC),
            )
        try:
            snapshot_k5 = parse_k5_snapshot(start.body)
        except PullValidationError as err:
            return await self._rejected_k5(start, str(err))
        presentations = snapshot_k5.presentations
        diagnostics = snapshot_k5.diagnostics

        # Полнота конверта: пустой/частичный ответ не должен выглядеть как
        # успешный факт (дефект «молча пустая панель», аудит 2026-12-15).
        # Перечень полей К5 контрактом не enumerated, поэтому правило — по
        # наличию предъявлений и маркерам СОД, а не по конкретным ключам.
        completeness = snapshot_k5.completeness or k5_completeness(presentations)
        data_ready = completeness.state not in (
            K5_STATE_EMPTY,
            K5_STATE_NOT_IMPLEMENTED,
        )
        if not completeness.is_complete and completeness.reason:
            diagnostics.append(completeness.reason)

        for presentation in presentations:
            reason = await self._version_rejection(
                start, presentation.external_id
            )
            if reason is not None:
                return await self._rejected_k5(start, reason)

        stage = start.stage
        project = start.project
        assert stage is not None and project is not None  # проверено в _start_pull
        existing_actions: list[dict[str, Any]] = []
        for row in await self._outcome_repo.list_by_stage(release_stage_id):
            existing_actions.extend(
                action
                for action in (row.remark_actions or [])
                if isinstance(action, dict)
            )

        payload_version = start.payload_version or start.schema
        received_at = datetime.now(UTC)
        # Источник сырых строк — снимок разбора, а не повторный поиск контейнера
        # по имени: одна логика на разбор и на запись факта. Иначе перечень под
        # чужим именем (`protocols`) распознаётся парсером, но пишется пустым
        # фактом с неизменным хешем и обновление молча теряется (аудит, B1).
        raw_by_id = {
            str(item.get("external_id")): item for item in snapshot_k5.rows
        }
        accepted = 0
        duplicates = 0
        for presentation in presentations:
            raw_protocol = dict(raw_by_id.get(presentation.external_id) or {})
            # Версия/хеш — на протокол, а не на всё тело ответа.
            protocol_version = message_payload_version(
                start.schema, raw_protocol
            )
            protocol_hash = payload_digest(raw_protocol)
            if await self._outcome_repo.exists(
                ExternalIdSource.SOD,
                presentation.external_id,
                protocol_version,
            ):
                duplicates += 1
                continue
            backlog_refs = list(presentation.backlog_item_external_ids)
            if not backlog_refs:
                backlog_refs = await self._derive_backlog_refs(
                    release_stage_id, presentation, diagnostics
                )
            outcome_id = uuid.uuid4()
            # Сначала факт (append-only), затем материализация и учёт в той же
            # транзакции: при гонке add_if_absent вернёт False и Task/Decision
            # не создаются вовсе (нет частичного применения).
            inserted = await self._outcome_repo.add_if_absent(
                PresentationOutcome(
                    id=outcome_id,
                    release_stage_id=release_stage_id,
                    external_id=presentation.external_id,
                    increment_external_id=presentation.increment_external_id,
                    outcome=presentation.outcome,
                    presented_at=presentation.presented_at,
                    # Факты СОД хранятся как есть, без правки (нормализация
                    # severity влияет только на материализацию).
                    remarks=list(raw_protocol.get("remarks") or []),
                    backlog_item_external_ids=backlog_refs,
                    remark_actions=[],
                    source=ExternalIdSource.SOD,
                    payload_version=protocol_version,
                    payload_hash=protocol_hash,
                    raw=raw_protocol,
                    received_at=received_at,
                )
            )
            if not inserted:
                duplicates += 1
                continue
            mapping = map_remarks(
                presentation.outcome,
                presentation.remarks,
                backlog_refs,
                existing_actions,
                protocol_external_id=presentation.external_id,
                increment_external_id=presentation.increment_external_id,
            )
            diagnostics.extend(mapping.diagnostics)
            actions = await self._materialize_actions(
                project_id=stage.project_id,
                presentation=presentation,
                actions=mapping.actions,
                payload_version=protocol_version,
            )
            await self._outcome_repo.set_remark_actions(outcome_id, actions)
            existing_actions.extend(actions)
            accepted += 1

        # Снимок состояния К5 на **этап** (`external_id` = id этапа, как у К4):
        # причина «предъявлений пока нет» хранится рядом с фактом, иначе панель
        # снова показывала бы молчаливую пустоту. Факты протоколов остаются в
        # `presentation_outcomes` — здесь только полнота конверта.
        await self._progress_repo.add_if_absent(
            StageProgress(
                release_stage_id=release_stage_id,
                contract=contract,
                external_id=start.stage_external_id,
                payload_version=payload_version,
                data_state=completeness.state,
                completeness=completeness.as_dict(),
                source=ExternalIdSource.SOD,
                payload_hash=start.payload_hash,
                raw=dict(start.body),
                received_at=received_at,
            )
        )

        await self._call_service.record_inbound(
            contract=contract,
            external_ids=[
                start.stage_external_id,
                *[item.external_id for item in presentations],
            ],
            payload_version=payload_version,
            # Пустой конверт — состоявшийся вызов без факта: успех не рапортуем.
            status=(
                SpineCallStatus.OK if data_ready else SpineCallStatus.SKIPPED
            ),
            request_id=start.request_id,
        )
        return K5PullResult(
            # `ok` зарезервирован за полным фактом: иначе пустой конверт снова
            # читался бы как «всё хорошо, просто предъявлений нет».
            status=(
                self._pull_status(accepted, duplicates)
                if completeness.is_complete
                else K5_PULL_STATUS_BY_STATE.get(
                    completeness.state, PULL_STATUS_OK
                )
            ),
            presentations=presentations,
            accepted=accepted,
            duplicates=duplicates,
            diagnostics=diagnostics,
            payload_version=payload_version,
            fetched_at=received_at,
            completeness=completeness,
        )

    # ------------------------------------------------------------------
    # К0-a / К0-b — зеркало состава разделов (ред. 2.1, шаги Г4/Г5)
    # ------------------------------------------------------------------

    async def pull_sections(self, project_code: str) -> K0SectionsPullResult:
        """Pull К0-a: привести зеркало `project_sections` к составу СОД.

        По правке П1 источник истины по разделам — СОД, ГИП держит зеркало и
        собственной правды не ведёт. Применение снимка (§3.4):

        - раздел есть в снимке → `name`/`order` перезаписываются, строка
          активна (локальная правка не выживает — СОД побеждает); признаки
          `origin`/`assigned_by_label`/`assigned_at` перезаписываются так же
          (§3.2: `origin="assigned"` — «заведено заданием ГИП», диагностика,
          а не права);
        - кода нет в снимке → строка **не удаляется**, помечается `archived`;
        - кода нет, но факты ГИП на него ссылаются → `orphan_referenced` плюс
          диагностика: молча архивировать используемый код нельзя (§3.4);
        - `project_stage` снимка **применяется** к проекту (`PP`/`PD`/`RD`,
          §3.1, §8 Г4/Г5): стадия приходит из СОД; неизвестная стадия (в т.ч.
          исключённая `ЭП`) отклоняет снимок целиком до записи — не `500` и не
          подмена на `PD`;
        - `object_type` и `object_type_source` (`sod`/`gip`) — зеркало значений
          СОД; «не задано» (`null`/отсутствие/`""`) известное значение не
          стирает (§3.1.1).

        Снимок применяется целиком или не применяется вовсе: разбор идёт до
        первой записи, поэтому отклонённый конверт не оставляет полуправды.

        Args:
            project_code: Код проекта — `project_code` в пути К0-a.

        Returns:
            Результат применения: счётчики, статус (`ok`/`duplicate`/
            `rejected`/`skipped`), диагностика и версия применённого снимка.
        """
        if self._section_repo is None:
            await self._call_service.record_skipped(
                contract=SpineContract.K0,
                external_ids=[project_code],
                payload_version=K0_SECTIONS_SCHEMA,
                reason="mirror pull disabled (нет репозитория разделов)",
            )
            return K0SectionsPullResult(
                status=MIRROR_STATUS_SKIPPED,
                project_code=project_code,
                diagnostics=["pull разделов отключён (нет репозитория разделов)"],
            )
        project = await self._project_repo.get_by_code(project_code)
        if project is None:
            return await self._mirror_rejected(
                project_code, "проект не найден", payload_version=None
            )
        request = SpineRequest(
            contract=SpineContract.K0,
            method="GET",
            path=K0_SECTIONS_PATH.format(project_code=project_code),
            payload={},
            payload_version=K0_SECTIONS_SCHEMA,
            call_key=f"call:pull-k0a-{project_code}-{K0_SECTIONS_SCHEMA}",
            external_ids=[project_code],
            request_id=uuid.uuid4().hex,
        )
        try:
            response = await self._call_service.execute(request)
        except SpineNotFoundError as err:
            # 404 СОД — отдельный исход (§2.3): источника там нет, зеркало не
            # меняется. Раньше проваливался в общий `SpineUnavailableError`.
            return await self._mirror_rejected(
                project_code,
                f"состав проекта не найден в СОД (404): {err}",
                payload_version=None,
                http_status=404,
                request_id=request.request_id,
                status=PULL_STATUS_NOT_FOUND,
            )
        except SpineUnavailableError as err:
            return await self._mirror_rejected(
                project_code,
                f"СОД недоступен: {err}",
                payload_version=None,
                request_id=request.request_id,
                status=PULL_STATUS_UNAVAILABLE,
            )
        except (
            SpineAuthError,
            SpineScopeError,
            SpinePayloadRejectedError,
            SpinePayloadConflictError,
        ) as err:
            return await self._mirror_rejected(
                project_code,
                f"СОД отклонил вызов: {err}",
                payload_version=None,
                request_id=request.request_id,
            )
        if response.final_status == SpineCallStatus.SKIPPED:
            return await self._mirror_rejected(
                project_code,
                "спайн отключён (skipped)",
                payload_version=None,
                request_id=request.request_id,
                call_status=SpineCallStatus.SKIPPED,
            )
        body = response.body
        if not isinstance(body, dict) or not body:
            return await self._mirror_rejected(
                project_code,
                "ответ СОД пуст или не является объектом",
                payload_version=None,
                request_id=request.request_id,
                http_status=response.http_status,
            )
        schema = str(body.get("schema_version") or K0_SECTIONS_SCHEMA)
        if schema != K0_SECTIONS_SCHEMA:
            return await self._mirror_rejected(
                project_code,
                f"неизвестная версия схемы: {schema} "
                f"(поддерживается: {K0_SECTIONS_SCHEMA})",
                payload_version=None,
                request_id=request.request_id,
                http_status=response.http_status,
            )
        try:
            snapshot, parse_diagnostics = parse_k0_sections(body)
        except PullValidationError as err:
            return await self._mirror_rejected(
                project_code,
                f"снимок состава отклонён: {err}",
                payload_version=None,
                request_id=request.request_id,
                http_status=response.http_status,
            )
        if snapshot.project_code != project_code:
            return await self._mirror_rejected(
                project_code,
                "снимок относится к другому проекту: "
                f"{snapshot.project_code} ≠ {project_code}",
                payload_version=None,
                request_id=request.request_id,
                http_status=response.http_status,
            )

        payload_version = snapshot.payload_version or message_payload_version(
            K0_SECTIONS_SCHEMA, body
        )
        received_at = datetime.now(UTC)

        existing = await self._section_repo.list_by_project(project.id)
        by_code = {section.code: section for section in existing}
        diagnostics: list[str] = list(parse_diagnostics)
        for line in parse_diagnostics:
            logger.warning("К0-a %s: %s", project_code, line)
        created = updated = archived = orphaned = 0
        seen: set[str] = set()
        for row in snapshot.sections:
            seen.add(row.code)
            current = by_code.get(row.code)
            if current is None:
                await self._section_repo.save(
                    ProjectSection(
                        project_id=project.id,
                        code=row.code,
                        name=row.name,
                        order=row.order,
                        origin=row.origin,
                        assigned_by_label=row.assigned_by_label,
                        assigned_at=row.assigned_at,
                    )
                )
                created += 1
                continue
            changed_row = current.apply_mirror(name=row.name, order=row.order)
            # Признаки происхождения (origin/assigned_*, §3.2) — такая же
            # правда СОД, как name/order: локальная правка признака в ГИП
            # перекрывается следующим pull (§3.4), а `origin="assigned"` не
            # даёт ГИП никаких прав (§3.7).
            changed_row = (
                current.apply_provenance(
                    origin=row.origin,
                    assigned_by_label=row.assigned_by_label,
                    assigned_at=row.assigned_at,
                )
                or changed_row
            )
            if changed_row:
                await self._section_repo.save(current)
                updated += 1
        for code in sorted(by_code):
            if code in seen:
                continue
            current = by_code[code]
            references = await self._section_repo.count_references(
                project.id, code
            )
            target = (
                SectionMirrorState.ORPHAN_REFERENCED
                if references
                else SectionMirrorState.ARCHIVED
            )
            if not current.mirror_of(target):
                continue
            await self._section_repo.save(current)
            if target is SectionMirrorState.ORPHAN_REFERENCED:
                orphaned += 1
                diagnostics.append(
                    f"код {code} отсутствует в составе СОД, но используется "
                    f"фактами ГИП ({references} ссылок): нужна миграция "
                    "данных, автоматическая архивация запрещена (§3.4)"
                )
            else:
                archived += 1

        # Г4: тип объекта — зеркало значения СОД, второй половины ключа
        # пресета (§3.3). «Тип не задан» (поле отсутствует/`null`/`""`) — не
        # повод стирать известное значение и не повод отклонять состав:
        # разделы применяются, а неизвестность типа остаётся замечанием и
        # пустым полем проекта.
        object_type_changed = (
            snapshot.object_type is not None
            and project.object_type != snapshot.object_type
        )
        if object_type_changed:
            project.object_type = snapshot.object_type
        # Признак происхождения типа объекта (ред. 2.5 §3.1, Г5):
        # `sod`/`gip` — кем задано значение. Перезаписывается значением
        # снимка, чтобы ручная правка признака в ГИП не выживала (§3.4), а
        # снятие признака задания на стороне СОД доходило до ГИП следующим
        # pull'ом. «Не сообщили» (`None`) известный признак не стирает.
        source_changed = (
            snapshot.object_type_source is not None
            and project.object_type_source != snapshot.object_type_source
        )
        if source_changed:
            project.object_type_source = snapshot.object_type_source

        # Стадия проекта приходит из снимка и **применяется** (§3.1, §3.4,
        # §8 Г4/Г5): стадия — такая же правда СОД, как состав разделов, а ГИП
        # источником не становится. Разбор уже нормализовал значение
        # (`P` → `PD`), неизвестная стадия отклоняет снимок целиком в
        # `parse_k0_sections` — до этой точки дело не доходит, поэтому
        # подмены «неизвестное → PD» здесь нет и быть не может.
        stage_value = StageType(snapshot.project_stage)
        stage_changed = project.stage != stage_value
        if stage_changed:
            diagnostics.append(
                f"стадия проекта применена из снимка СОД: "
                f"{project.stage.value if project.stage else '—'} → "
                f"{stage_value.value}"
            )
            logger.info(
                "К0-a %s: стадия проекта применена из снимка (%s → %s)",
                project_code,
                project.stage.value if project.stage else "—",
                stage_value.value,
            )
            project.stage = stage_value
        if stage_changed or object_type_changed or source_changed:
            await self._project_repo.save(project)

        changed = bool(
            created
            or updated
            or archived
            or orphaned
            or object_type_changed
            or source_changed
            or stage_changed
        )
        status = PULL_STATUS_OK if changed else PULL_STATUS_DUPLICATE
        if not changed:
            diagnostics.append(
                "снимок совпадает с зеркалом: повторное применение "
                "пропущено (§3.4)"
            )
        await self._call_service.record_inbound(
            contract=SpineContract.K0,
            external_ids=[project_code],
            payload_version=payload_version,
            status=SpineCallStatus.OK if changed else SpineCallStatus.SKIPPED,
            # Замечания разбора (например, пустой `object_type`) — в журнал
            # применения: это единственная текстовая графа строки `from_sod`.
            error="; ".join(parse_diagnostics) or None,
            request_id=request.request_id,
            http_status=response.http_status,
        )
        return K0SectionsPullResult(
            status=status,
            project_code=project_code,
            object_type=project.object_type,
            object_type_source=project.object_type_source,
            stage=stage_value.value,
            stage_changed=stage_changed,
            created=created,
            updated=updated,
            archived=archived,
            orphan_referenced=orphaned,
            diagnostics=diagnostics,
            payload_version=payload_version,
            fetched_at=received_at,
        )

    async def pull_presets(
        self,
        stage: str,
        object_type: ObjectType | str,
    ) -> K0PresetPullResult:
        """Pull К0-b: получить пресет-образец разделов из СОД.

        Пресет СОД адресуется **парой** «стадия + тип объекта» (§3.3), потому
        что матрица `PRESETS[(stage, object_type)]` имеет 12 комбинаций (ред.
        2.5: четыре пары ПП + четыре ПД + четыре РД). К0-b —
        **образец, не правда проекта**: снимок не пишется в `project_sections`,
        на состав уже созданного проекта он не влияет (§3.3). Запись пресетов
        в зеркало ГИП — шаг Г1, здесь только получение и разбор.

        Args:
            stage: Стадия СОД (`P`, `RD`).
            object_type: Тип объекта (`residential`/`public`/`industrial`/
                `linear`).

        Returns:
            Результат: разобранный снимок либо отказ с диагностикой.

        Raises:
            ValueError: Аргумент не является стадией/типом объекта — это
                ошибка вызова, а не ответа СОД.
        """
        stage_code = str(stage or "").strip().upper()
        if not stage_code:
            raise ValueError("стадия пресета не задана")
        object_code = (
            object_type
            if isinstance(object_type, ObjectType)
            else ObjectType(str(object_type or "").strip().lower())
        )
        preset_key = f"{stage_code}:{object_code.value}"
        request = SpineRequest(
            contract=SpineContract.K0,
            method="GET",
            path=K0_PRESET_PATH.format(
                stage=stage_code, object_type=object_code.value
            ),
            payload={},
            payload_version=K0_PRESET_SCHEMA,
            call_key=f"call:pull-k0b-{preset_key}-{K0_PRESET_SCHEMA}",
            external_ids=[preset_key],
            request_id=uuid.uuid4().hex,
        )
        try:
            response = await self._call_service.execute(request)
        except SpineNotFoundError as err:
            return await self._preset_rejected(
                f"пресет не найден в СОД (404): {err}",
                preset_key=preset_key,
                request_id=request.request_id,
                status=PULL_STATUS_NOT_FOUND,
            )
        except SpineUnavailableError as err:
            return await self._preset_rejected(
                f"СОД недоступен: {err}",
                preset_key=preset_key,
                request_id=request.request_id,
                status=PULL_STATUS_UNAVAILABLE,
            )
        except (
            SpineAuthError,
            SpineScopeError,
            SpinePayloadRejectedError,
            SpinePayloadConflictError,
        ) as err:
            return await self._preset_rejected(
                f"СОД отклонил вызов: {err}",
                preset_key=preset_key,
                request_id=request.request_id,
            )
        if response.final_status == SpineCallStatus.SKIPPED:
            return await self._preset_rejected(
                "спайн отключён (skipped)",
                preset_key=preset_key,
                request_id=request.request_id,
                status=MIRROR_STATUS_SKIPPED,
                call_status=SpineCallStatus.SKIPPED,
            )
        body = response.body
        if not isinstance(body, dict) or not body:
            return await self._preset_rejected(
                "ответ СОД пуст или не является объектом",
                preset_key=preset_key,
                request_id=request.request_id,
                http_status=response.http_status,
            )
        schema = str(body.get("schema_version") or K0_PRESET_SCHEMA)
        if schema != K0_PRESET_SCHEMA:
            return await self._preset_rejected(
                f"неизвестная версия схемы: {schema} "
                f"(поддерживается: {K0_PRESET_SCHEMA})",
                preset_key=preset_key,
                request_id=request.request_id,
                http_status=response.http_status,
            )
        try:
            snapshot = parse_k0_preset(body)
        except PullValidationError as err:
            return await self._preset_rejected(
                f"пресет отклонён: {err}",
                preset_key=preset_key,
                request_id=request.request_id,
                http_status=response.http_status,
            )
        if snapshot.preset_key != preset_key:
            return await self._preset_rejected(
                "пресет относится к другой паре «стадия + тип объекта»: "
                f"{snapshot.preset_key} ≠ {preset_key}",
                preset_key=preset_key,
                request_id=request.request_id,
                http_status=response.http_status,
            )
        payload_version = snapshot.payload_version or message_payload_version(
            K0_PRESET_SCHEMA, body
        )
        received_at = datetime.now(UTC)
        await self._call_service.record_inbound(
            contract=SpineContract.K0,
            external_ids=[preset_key],
            payload_version=payload_version,
            status=SpineCallStatus.OK,
            request_id=request.request_id,
            http_status=response.http_status,
        )
        return K0PresetPullResult(
            status=PULL_STATUS_OK,
            preset=snapshot,
            payload_version=payload_version,
            fetched_at=received_at,
        )

    async def _mirror_rejected(
        self,
        project_code: str,
        reason: str,
        *,
        payload_version: str | None,
        http_status: int | None = None,
        request_id: str | None = None,
        status: str = PULL_STATUS_REJECTED,
        call_status: SpineCallStatus = SpineCallStatus.FAILED,
    ) -> K0SectionsPullResult:
        """Отказ применения снимка: зеркало не меняется, строка журнала — да.

        Журнал ведётся на **каждый** исход pull (успех, отказ, ошибка): иначе
        число вызовов (`to_sod`) и число применений (`from_sod`) расходится и
        по журналу нельзя понять, чем кончилась отправка (найдено живым
        прогоном: 7 отправок против 6 применений). `reason` уходит в графу
        `error` строки `from_sod` вместе с `http_status`, если он известен.
        """
        await self._call_service.record_inbound(
            contract=SpineContract.K0,
            external_ids=[project_code],
            payload_version=payload_version,
            status=call_status,
            error=reason,
            request_id=request_id,
            http_status=http_status,
        )
        return K0SectionsPullResult(
            status=status,
            project_code=project_code,
            diagnostics=[reason],
            payload_version=payload_version,
        )

    async def _preset_rejected(
        self,
        reason: str,
        *,
        preset_key: str,
        payload_version: str | None = None,
        http_status: int | None = None,
        request_id: str | None = None,
        status: str = PULL_STATUS_REJECTED,
        call_status: SpineCallStatus = SpineCallStatus.FAILED,
    ) -> K0PresetPullResult:
        """Отказ получения пресета: строка применения пишется так же, как у К0-a."""
        await self._call_service.record_inbound(
            contract=SpineContract.K0,
            external_ids=[preset_key],
            payload_version=payload_version,
            status=call_status,
            error=reason,
            request_id=request_id,
            http_status=http_status,
        )
        return K0PresetPullResult(
            status=status,
            diagnostics=[reason],
            payload_version=payload_version,
        )

    # ---------- pull: общие шаги ----------

    async def _start_pull(
        self, contract: SpineContract, release_stage_id: uuid.UUID
    ) -> _PullStart:
        """Фаза запроса: резолв этапа/проекта → GET СОД → проверки конверта."""
        if (
            self._progress_repo is None
            or self._outcome_repo is None
            or self._task_repo is None
            or self._decision_repo is None
        ):
            raise ValueError(
                "pull К3/К4/К5 не сконфигурирован: нет репозиториев"
            )
        schema = PULL_SCHEMAS[contract][-1]
        start = _PullStart(
            contract=contract, schema=schema, request_id=uuid.uuid4().hex
        )
        stage = await self._stage_repo.get(release_stage_id)
        if stage is None:
            start.rejection = "релиз-этап не найден"
            return start
        start.stage = stage
        start.stage_external_id = stage.spine_external_id or ""
        project = await self._project_repo.get_by_id(stage.project_id)
        if project is None:
            start.rejection = "проект этапа не найден"
            return start
        start.project = project
        if not stage.spine_external_id:
            start.rejection = (
                "у этапа нет идентификатора обмена: сначала синхронизируйте "
                "рамку этапа (К2)"
            )
            return start

        request = SpineRequest(
            contract=contract,
            method="GET",
            path=PULL_PATHS[contract].format(project_code=project.code),
            payload={},
            payload_version=schema,
            # Параметр не входит в `call_key` и не должен: ключ уже содержит
            # `stage_external_id`, который этим параметром и передаётся, —
            # повтор того же этапа даёт тот же ключ, размножения нет.
            query=pull_query_params(start.stage_external_id),
            call_key=(
                f"call:pull-{contract.value.lower()}-"
                f"{start.stage_external_id}-{schema}"
            ),
            external_ids=[start.stage_external_id],
            request_id=start.request_id,
        )
        response = await self._call_service.execute(request)
        if response.final_status == SpineCallStatus.SKIPPED:
            start.rejection = "спайн отключён (skipped)"
            return start
        body = response.body
        if not isinstance(body, dict) or not body:
            start.rejection = "ответ СОД пуст или не является объектом"
            return start

        response_schema = str(body.get("schema_version") or schema)
        start.schema = response_schema
        if response_schema not in PULL_SCHEMAS[contract]:
            start.rejection = (
                f"неизвестная версия схемы: {response_schema} "
                f"(поддерживаются: {', '.join(PULL_SCHEMAS[contract])})"
            )
            return start

        body_stage = str(body.get("release_stage_external_id") or "").strip()
        if not body_stage:
            start.rejection = "в ответе нет release_stage_external_id"
            return start
        if body_stage != start.stage_external_id:
            start.rejection = (
                "ответ СОД относится к другому этапу: "
                f"{body_stage} ≠ {start.stage_external_id}"
            )
            return start
        body_project = str(body.get("project_code") or "").strip()
        if body_project and body_project != project.code:
            start.rejection = (
                "ответ СОД относится к другому проекту: "
                f"{body_project} ≠ {project.code}"
            )
            return start

        start.body = body
        # Версия — **на факт**, не на пакет (§7.1). Конверт pull-ответа К3–К5
        # несёт `generated_at` (момент формирования снимка в СОД), поэтому хеш
        # всего тела менялся при каждом запросе и повторный pull без изменений
        # фактов создавал новый снимок в `stage_progress` (живой прогон К3,
        # дефект D2). `fact_payload_version` убирает волатильные поля конверта
        # (`generated_at` и сам `payload_version`) и хеширует остальное —
        # ровно то, из чего СОД считает свой `payload_version`
        # (`waves/domain/k3_sets.py: канонический JSON схемы, комплектов и
        # блока покрытия, без `generated_at`), с той же канонизацией. Поэтому
        # версия ГИП стабильна и совпадает с объявленной версией СОД. При этом
        # ГИП считает её сам: `payload_version` конверта не принимается на
        # веру и не подставляется вместо расчёта — иначе дефектный источник
        # мог бы склеить разные факты под одной версией.
        start.payload_version = fact_payload_version(response_schema, body)
        start.payload_hash = payload_digest(fact_payload(body))
        return start

    async def _version_rejection(
        self, start: _PullStart, external_id: str
    ) -> str | None:
        """Правила версий §2.1: откат/смешение и хранимая вне поддерживаемых."""
        if start.stage is None:
            return None
        if start.contract == SpineContract.K5:
            # Версия факта К5 — версия протокола в `presentation_outcomes`
            # (строка полноты на этап в `stage_progress` — диагностика, а не
            # факт, и правила версий по ней не считаются).
            stored = await self._outcome_repo.latest_version(
                start.stage.id, external_id
            )
        else:
            stored = await self._progress_repo.latest_version(
                start.stage.id, start.contract, external_id
            )
        if not stored:
            return None
        stored_schema = payload_schema(stored)
        incoming_number = schema_number(start.schema)
        stored_number = schema_number(stored_schema)
        if stored_number is not None and incoming_number is not None:
            if stored_number > incoming_number:
                return (
                    "откат версии: хранимая схема "
                    f"{stored_schema} новее входящей {start.schema}"
                )
            return None
        return (
            "хранимая версия вне поддерживаемых: "
            f"{stored_schema or stored}"
        )

    async def _reject_pull(
        self,
        start: _PullStart,
        reason: str,
        *,
        response_body: dict[str, Any] | None = None,
    ) -> str:
        """Отказ без частичной записи: одна строка применения + причина."""
        await self._call_service.record_inbound(
            contract=start.contract,
            external_ids=(
                [start.stage_external_id] if start.stage_external_id else []
            ),
            payload_version=start.payload_version or start.schema or None,
            status=(
                SpineCallStatus.SKIPPED
                if start.rejection and "skipped" in start.rejection
                else SpineCallStatus.FAILED
            ),
            error=reason,
            request_id=start.request_id or None,
            response_body=response_body,
        )
        return reason

    async def _rejected_k3(
        self,
        start: _PullStart,
        reason: str,
        *,
        response_body: dict[str, Any] | None = None,
    ) -> K3PullResult:
        await self._reject_pull(start, reason, response_body=response_body)
        return K3PullResult(
            status=PULL_STATUS_REJECTED,
            diagnostics=[reason],
            fetched_at=datetime.now(UTC),
        )

    async def _rejected_k4(
        self, start: _PullStart, reason: str
    ) -> K4PullResult:
        await self._reject_pull(start, reason)
        return K4PullResult(
            status=PULL_STATUS_REJECTED,
            diagnostics=[reason],
            fetched_at=datetime.now(UTC),
        )

    async def _rejected_k5(
        self, start: _PullStart, reason: str
    ) -> K5PullResult:
        await self._reject_pull(start, reason)
        return K5PullResult(
            status=PULL_STATUS_REJECTED,
            diagnostics=[reason],
            fetched_at=datetime.now(UTC),
        )

    @staticmethod
    def _pull_status(accepted: int, duplicates: int) -> str:
        if accepted == 0:
            # Пустой список фактов или всё уже принято — не «ok с нулём».
            return PULL_STATUS_DUPLICATE
        return PULL_STATUS_OK

    async def _derive_backlog_refs(
        self,
        release_stage_id: uuid.UUID,
        presentation: K5Presentation,
        diagnostics: list[str],
    ) -> list[str]:
        """Элементы состава комплекта из последнего К3-снимка (если есть)."""
        if not presentation.increment_external_id:
            return []
        rows = await self._progress_repo.list_by_stage(
            release_stage_id, contract=SpineContract.K3
        )
        latest = [
            row
            for row in rows
            if row.external_id == presentation.increment_external_id
        ]
        if not latest:
            diagnostics.append(
                f"комплект {presentation.increment_external_id}: снимок К3 "
                "не найден — привязка к элементам не определена"
            )
            return []
        return list(latest[-1].backlog_item_external_ids)

    async def _materialize_actions(
        self,
        *,
        project_id: uuid.UUID,
        presentation: K5Presentation,
        actions: list[Any],
        payload_version: str,
    ) -> list[dict[str, Any]]:
        """Создать Task/Decision по решению `map_remarks` и учесть их.

        Факты К5 при этом не меняются; идемпотентность — по `remark_actions`.
        """
        created: list[dict[str, Any]] = []
        now = datetime.now(UTC)
        for action in actions:
            if action.kind == "decision":
                decision = await self._decision_repo.save(
                    Decision(
                        project_id=project_id,
                        formulation=action.formulation,
                        rationale=action.rationale,
                        context=action.context,
                        state=DecisionState.PROPOSED,
                        decision_type=DecisionType.PRESENTATION,
                    )
                )
                await self._link_repo.supersede(
                    ExternalIdLink(
                        object_type=ExternalIdObjectType.DECISION,
                        object_id=decision.id,
                        source=ExternalIdSource.SOD,
                        external_id=presentation.external_id,
                        payload_version=payload_version,
                        idempotency_key=link_idempotency_key(
                            ExternalIdSource.SOD,
                            presentation.external_id,
                            payload_version,
                        ),
                        payload_hash=None,
                    )
                )
                object_id = decision.id
            else:
                task = await self._task_repo.save(
                    Task(
                        project_id=project_id,
                        title=action.formulation,
                        description=(
                            "Замечание предъявления "
                            f"{presentation.external_id} / комплект "
                            f"{presentation.increment_external_id or '—'}"
                        ),
                        status=TaskStatus.NOT_STARTED,
                        source="spine_k5",
                        deadline=action.due_date,
                        section_code=action.section_code,
                    )
                )
                object_id = task.id
            created.append(
                {
                    "kind": action.kind,
                    "source_key": action.source_key,
                    "remark_external_id": action.remark_external_id,
                    "object_id": str(object_id),
                    "created_at": now.isoformat(),
                }
            )
        return created


@dataclass
class _PullStart:
    """Состояние pull-вызова между фазами (запрос → проверки → запись)."""

    contract: SpineContract
    schema: str
    request_id: str
    stage: ReleaseStage | None = None
    project: Project | None = None
    body: dict[str, Any] = field(default_factory=dict)
    payload_version: str | None = None
    #: sha256 факта (тело без волатильных полей) — та же величина, по которой
    #: посчитана `payload_version`, поэтому хеш и версия описывают одно.
    payload_hash: str | None = None
    stage_external_id: str = ""
    rejection: str | None = None


# ---------- Канонизация (для тестов и повторного использования) ----------

def canonical_body(body: dict[str, Any]) -> str:
    """Каноническая форма тела (sort_keys, без пробелов)."""
    return canonical_json(body)


def body_digest(body: dict[str, Any]) -> str:
    """sha256 канонического тела."""
    return payload_digest(body)
