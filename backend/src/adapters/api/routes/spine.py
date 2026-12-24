"""Роуты спайна и управленческих решений (5.2) + pull К3/К4/К5 (5.3).

Все эндпоинты — под `get_current_user`; действия «вниз» (sync/approve/send/
PATCH/flush) и pull-триггеры — ГИП или администратор (403 иначе): на границе
уходит утверждённое. Право — роль, а не легаси-флаг `users.is_admin`
(шаг R2.x, аудит R3.1 F3). Pull К3/К4/К5 — **чтение фактов СОД** через
`SpinePort` (решение владельца 09.12.2026, план 5.3 ред. 5), не приём извне.
"""

import logging
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from backend.src.adapters.api.access import (
    AUTH_GUARDED,
    NOT_FOUND_DETAIL,
    project_membership,
    raise_unreadable_stage,
    require_gip_or_admin,
    require_operation,
    stage_for_access,
)
from backend.src.adapters.api.dependencies import (
    CurrentUserDep,
    ManagementDecisionServiceDep,
    ProjectMemberRepoDep,
    ProjectRepoDep,
    ReleaseStageRepoDep,
    SpineAssignmentServiceDep,
    SpineCallLogRepoDep,
    SpineOutboxServiceDep,
    SpineSyncServiceDep,
)
from backend.src.application.dto.decision_journal import (
    ManagementDecisionTransitionIn,
)
from backend.src.application.dto.management_decision import (
    ManagementDecisionRead,
    ManagementDecisionStatusUpdate,
    ReleaseStageSyncRequest,
    SpineSyncResult,
)
from backend.src.application.dto.spine import SpineCallLogRead
from backend.src.application.dto.spine_assignment import (
    SpineAssignmentRequest,
    SpineAssignmentResult,
)
from backend.src.application.dto.spine_pull import (
    SpineHealthRead,
    SpineK0PresetPullRequest,
    SpineK0PresetPullResult,
    SpineK0PresetSectionRead,
    SpineK0SectionsPullRequest,
    SpineK0SectionsPullResult,
    SpinePullRequest,
    SpinePullResult,
)
from backend.src.domain.entities.project import DuplicateProjectCodeError
from backend.src.domain.entities.user import User
from backend.src.domain.ports.spine_port import SpineUnavailableError
from backend.src.domain.services.project_access import (
    AccessDeniedError,
    ensure_access,
)
from backend.src.domain.value_objects.enums import (
    SpineCallStatus,
    SpineContract,
    UnknownStageError,
)
from backend.src.domain.value_objects.permissions import Operation
from backend.src.domain.value_objects.spine import GoalCandidate, K2PushResult
from backend.src.domain.value_objects.spine_assignment import (
    OUTCOME_HTTP_STATUS,
)
from backend.src.domain.value_objects.spine_pull import (
    PULL_STATUS_NOT_FOUND,
    PULL_STATUS_REJECTED,
    PULL_STATUS_UNAVAILABLE,
)

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api",
    tags=["spine"],
    dependencies=AUTH_GUARDED,
)


class OutboxFlushRequest(BaseModel):
    """Ручной разбор очереди (действие ГИПа)."""

    limit: int = Field(default=10, ge=1, le=100)
    call_key: str | None = None


class OutboxFlushResult(BaseModel):
    processed: int = 0
    sent: int = 0
    failed: int = 0
    dead: int = 0
    errors: list[str] = Field(default_factory=list)
    revived: bool = False


def _require_gip_or_admin(user: User) -> None:
    """Журналы/health спайна: чтение глобальных журналов по матрице (R2.x).

    Право `READ_GLOBAL_JOURNALS` есть у `GIP` и `ADMIN`; у остальных ролей —
    нет, поэтому `ORG_HEAD`/`GROUP_LEAD`/`OBSERVER` остаются вне доступа, как
    и до перевода (это глобальная диагностика, а не проектные данные).
    """
    require_operation(user, Operation.READ_GLOBAL_JOURNALS)


async def _ensure_project_access(project, user: User, member_repo) -> None:
    """Проект доступен актору по **членству** — та же доменная политика (R2.3).

    Нужна pull-триггерам, у которых проекта нет в path: К3/К4/К5 берут этап
    телом запроса, К0-a — код проекта телом, поэтому `enforce_ownership` до
    них не доходит (fail-open гварда). Отказ — 404 с тем же телом, что и «нет
    проекта»: существование чужого проекта по ответу не определяется
    (fail-closed, правило П-3).
    """
    membership = await project_membership(project, user, member_repo)
    try:
        ensure_access(project, user, membership)
    except AccessDeniedError as err:
        raise _not_found(NOT_FOUND_DETAIL) from err


async def _ensure_stage_access(
    stage, user: User, project_repo, member_repo
) -> None:
    """Этап доступен, если у актора есть членство в проекте этапа (R2.3).

    Нужна pull-триггерам К3/К4/К5: этап приходит **телом** запроса
    (`release_stage_id`), path-параметра владения у этих маршрутов нет,
    поэтому `enforce_ownership` до них не доходит (fail-open гварда).
    Решение — та же доменная политика, что и в `access._project`, а не
    вторая inline-копия условия.

    Отказ — 404 с тем же телом, что и «этапа нет»: существование чужого
    этапа по ответу не определяется (fail-closed, правило П-3). Дефект
    строки проекта (`UnknownStageError`) в этот инвариант встроен: сначала
    доступ по членству, потом доменный `409` (аудит Г12, S-3).
    """
    try:
        project = await project_repo.get_by_id(stage.project_id)
    except UnknownStageError as err:
        await raise_unreadable_stage(
            stage.project_id, user, member_repo, err, project_repo
        )
        raise  # pragma: no cover - хелпер всегда бросает исключение
    if project is None:
        raise _not_found(NOT_FOUND_DETAIL)
    await _ensure_project_access(project, user, member_repo)


async def _project_by_code_for_access(
    project_code: str, user: User, project_repo, member_repo
):
    """Проект по коду для решения о доступе; дефект стадии — после гейта.

    Код проекта приходит **телом** и угадывается (в отличие от UUID), поэтому
    отвечать дефектом строки до проверки членства нельзя: по ответу можно
    было бы перечислять чужие проекты и видеть их стадию (аудит Г12, S-3).
    Если строку нельзя прочитать как домен, `project_id` берётся запросом
    только по id (`get_id_by_code`), и доступ решается по нему: участник
    видит дефект как `409`, остальные — как унифицированный `404`.
    """
    try:
        project = await project_repo.get_by_code(project_code)
    except DuplicateProjectCodeError as err:
        # Дубль кода — адрес не называет один периметр: явный отказ, а не
        # «первая строка» (аудит 15.12.2026, MAJOR-4).
        raise _ambiguous_code(project_code) from err
    except UnknownStageError as err:
        try:
            project_id = await project_repo.get_id_by_code(project_code)
        except DuplicateProjectCodeError as dup:
            raise _ambiguous_code(project_code) from dup
        if project_id is None:
            raise _not_found(NOT_FOUND_DETAIL) from err
        await raise_unreadable_stage(
            project_id, user, member_repo, err, project_repo
        )
        raise  # pragma: no cover - хелпер всегда бросает исключение
    if project is None:
        raise _not_found(NOT_FOUND_DETAIL)
    return project


def _not_found(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND, detail=detail
    )


def _ambiguous_code(project_code: str) -> HTTPException:
    """Код проекта не уникален — адрес двусмысленен (MAJOR-4, аудит 15.12.2026).

    Вторая линия отвечает так же, как гвард (`access._ambiguous_code`):
    `409`, а не `404` — доступа нет ни у кого, пока дубли кодов не разведены,
    и выбирать произвольную строку из нескольких нельзя.
    """
    logger.error(
        "projects.code не уникален: code=%s — периметр по адресу не определён",
        project_code,
    )
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail="код проекта не уникален: адрес не называет один проект",
    )


def _bad_request(err: Exception) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)
    )


def _carry_k2_outcome(result: SpineSyncResult, k2: K2PushResult) -> None:
    """Перенести разобранный отказ СОД по области/этапу в тело ответа.

    Один помощник на **оба** пути отправки К2 (`/release-stages/{id}/sync` и
    `/management-decisions/{id}/send`): разбор исхода живёт в домене
    (`classify_section_scope_refusal`), и оба роута обязаны показать человеку
    одно и то же. Иначе второй путь терял `outcome`/`message` и рапортовал
    «в очереди» при пустой очереди (аудит Г9, M2).
    """
    result.outcome = k2.outcome
    result.message = k2.message
    result.unknown_section_codes = list(k2.unknown_section_codes)


def _mark_sync_status(result: SpineSyncResult) -> None:
    """Итоговый `status` тела по фактическим статусам контрактов.

    `queued` ставится **только** когда событие действительно положено в
    `spine_outbox` (есть `outbox_ids`). Отказ СОД по факту состава или иной
    неуспех без очереди — `failed`: повторять из очереди нечего, и «в
    очереди» было бы ложным утверждением (§8 Г9, «нет тихого успеха»).
    """
    statuses = {result.k1_status, result.k2_status} - {None}
    if "failed" in statuses:
        result.status = "queued" if result.outbox_ids else "failed"
    elif statuses == {"skipped"}:
        result.status = "skipped"


def _rejection_response(result: SpineSyncResult) -> JSONResponse | None:
    """Отказ СОД, разобранный в домене: `409` тем же телом, что у успеха.

    `409`, а не `202 queued`: запрос до СОД дошёл и был отвергнут по факту,
    повторять его вслепую из очереди нельзя — сначала человек разбирает
    причину (§8 Г9). `raise HTTPException` откатил бы транзакцию вместе со
    строкой `spine_call_log`, поэтому `JSONResponse` (то же решение, что у Г11
    и pull К0/К3/К4/К5).
    """
    if not result.outcome:
        return None
    result.status = "rejected"
    return JSONResponse(
        status_code=status.HTTP_409_CONFLICT,
        content=result.model_dump(mode="json"),
    )


def _finish_sync(result: SpineSyncResult) -> SpineSyncResult | JSONResponse:
    """Единая концовка отправки К1/К2: отказ → `409`, иначе `status`."""
    rejection = _rejection_response(result)
    if rejection is not None:
        return rejection
    _mark_sync_status(result)
    return result


@router.post(
    "/release-stages/{stage_id}/sync",
    response_model=SpineSyncResult,
    summary="Утвердить и отправить состав/рамку этапа (К1/К2, действие ГИПа)",
)
async def sync_release_stage(
    stage_id: UUID,
    payload: ReleaseStageSyncRequest,
    user: CurrentUserDep,
    stage_repo: ReleaseStageRepoDep,
    sync_service: SpineSyncServiceDep,
) -> SpineSyncResult | JSONResponse:
    require_gip_or_admin(user)
    stage = await stage_repo.get(stage_id)
    if stage is None:
        raise _not_found(f"ReleaseStage {stage_id} not found")

    candidate = (
        GoalCandidate(
            formulation=payload.goal_candidate.formulation,
            approved_by=payload.goal_candidate.approved_by,
            approved_at=payload.goal_candidate.approved_at,
        )
        if payload.goal_candidate
        else None
    )
    result = SpineSyncResult(status="ok")
    try:
        if SpineContract.K1 in payload.contracts:
            k1 = await sync_service.push_backlog_items(
                stage_id, mode="all", force=payload.force
            )
            result.k1_status = k1.status.value
            result.diagnostics.extend(k1.diagnostics)
            if k1.outbox_id:
                result.outbox_ids.append(k1.outbox_id)
            if k1.skipped:
                result.skipped = True
        if SpineContract.K2 in payload.contracts:
            k2 = await sync_service.push_release_stage_calendar(
                stage_id,
                goal_candidate=candidate,
                force=payload.force,
            )
            result.k2_status = k2.status.value
            result.diagnostics.extend(k2.diagnostics)
            if k2.outbox_id:
                result.outbox_ids.append(k2.outbox_id)
            if k2.skipped:
                result.skipped = True
            # Отказ СОД по области этапа (Г9, §5.2.1): не «сбой сети», а
            # расхождение состава. Разбор — в домене, здесь только перенос
            # исхода в HTTP: тело то же, что у успеха, чтобы UI не разбирал
            # axios-ошибку и не показывал «ошибку запроса» вместо причины.
            _carry_k2_outcome(result, k2)
    except UnknownStageError:
        # Дефект строки (`UnknownStageError`) не должен уходить в `400`
        # «плохой запрос»: клиент не виноват в дефекте своих данных. Правка
        # по аудиту Г12 (M1/S-2): раньше он наследовал `ValueError` и этот
        # широкий перехват подменял обещанный `409` на `400`.
        raise
    except ValueError as err:
        raise _bad_request(err) from err

    # Отказ → `409` (`status="rejected"`), иначе `status` по факту: `queued`
    # только при непустой очереди (§8 Г9: «нет тихого успеха»).
    return _finish_sync(result)


@router.post(
    "/management-decisions/{decision_id}/approve",
    response_model=ManagementDecisionRead,
    summary="Утвердить решение (ГИП)",
)
async def approve_management_decision(
    decision_id: UUID,
    user: CurrentUserDep,
    service: ManagementDecisionServiceDep,
    payload: ManagementDecisionTransitionIn | None = None,
) -> ManagementDecisionRead:
    require_gip_or_admin(user)
    if await service.get(decision_id) is None:
        raise _not_found(f"ManagementDecision {decision_id} not found")
    try:
        if payload is not None:
            decision = await service.approve(
                decision_id, user, reason=payload.reason
            )
        else:
            decision = await service.approve(decision_id, user)
    except ValueError as err:
        raise _bad_request(err) from err
    return ManagementDecisionRead.model_validate(decision)


@router.post(
    "/management-decisions/{decision_id}/send",
    response_model=SpineSyncResult,
    summary="Передать след решения вниз по К1/К2 (ГИП)",
)
async def send_management_decision(
    decision_id: UUID,
    user: CurrentUserDep,
    service: ManagementDecisionServiceDep,
    payload: ManagementDecisionTransitionIn | None = None,
) -> SpineSyncResult | JSONResponse:
    require_gip_or_admin(user)
    if await service.get(decision_id) is None:
        raise _not_found(f"ManagementDecision {decision_id} not found")
    try:
        if payload is not None:
            k1, k2, _decision = await service.send(
                decision_id, user, reason=payload.reason
            )
        else:
            k1, k2, _decision = await service.send(decision_id, user)
    except ValueError as err:
        raise _bad_request(err) from err

    result = SpineSyncResult(
        status="ok",
        k1_status=k1.status.value,
        k2_status=k2.status.value,
        diagnostics=[*k1.diagnostics, *k2.diagnostics],
        # G-B08: повторный send по уже переданному решению — идемпотентный
        # ответ `skipped` (без вызовов СОД, перехода и журнала).
        skipped=bool(k1.skipped and k2.skipped),
    )
    if k1.outbox_id:
        result.outbox_ids.append(k1.outbox_id)
    if k2.outbox_id:
        result.outbox_ids.append(k2.outbox_id)
    # Второй путь отправки К2 разбирает отказ **тем же** помощником, что и
    # `/release-stages/{id}/sync`: `ManagementDecisionService.send()` вызывает
    # тот же `push_release_stage_calendar`, поэтому исход уже разобран в
    # домене. Раньше он здесь терялся, и человек видел `status="queued"` при
    # пустой очереди вместо причины отказа (аудит Г9, M2).
    _carry_k2_outcome(result, k2)
    return _finish_sync(result)


@router.patch(
    "/management-decisions/{decision_id}",
    response_model=ManagementDecisionRead,
    summary="Ручной переход implemented/verified (только вперёд, ГИП)",
)
async def patch_management_decision(
    decision_id: UUID,
    payload: ManagementDecisionStatusUpdate,
    user: CurrentUserDep,
    service: ManagementDecisionServiceDep,
) -> ManagementDecisionRead:
    require_gip_or_admin(user)
    if await service.get(decision_id) is None:
        raise _not_found(f"ManagementDecision {decision_id} not found")
    try:
        if payload.status == "implemented":
            if payload.reason is None:
                decision = await service.mark_implemented(decision_id, user)
            else:
                decision = await service.mark_implemented(
                    decision_id, user, reason=payload.reason
                )
        else:
            if payload.reason is None:
                decision = await service.mark_verified(decision_id, user)
            else:
                decision = await service.mark_verified(
                    decision_id, user, reason=payload.reason
                )
    except ValueError as err:
        raise _bad_request(err) from err
    return ManagementDecisionRead.model_validate(decision)


@router.get(
    "/spine/call-log",
    response_model=list[SpineCallLogRead],
    summary="Health: последние вызовы спайна",
)
async def get_spine_call_log(
    user: CurrentUserDep,
    log_repo: SpineCallLogRepoDep,
    limit: int = 50,
    contract: SpineContract | None = None,
    external_id: str | None = None,
) -> list[SpineCallLogRead]:
    _require_gip_or_admin(user)
    entries = await log_repo.list_recent(
        min(max(limit, 1), 200),
        contract=contract,
        external_id=external_id,
    )
    return [SpineCallLogRead.model_validate(e) for e in entries]


@router.post(
    "/spine/outbox/flush",
    response_model=OutboxFlushResult,
    summary="Ручной разбор очереди недоставленного (ГИП)",
)
async def flush_spine_outbox(
    payload: OutboxFlushRequest,
    user: CurrentUserDep,
    outbox_service: SpineOutboxServiceDep,
) -> OutboxFlushResult:
    require_gip_or_admin(user)
    revived = False
    if payload.call_key:
        revived = await outbox_service.reset_dead(payload.call_key)
    processed = await outbox_service.process_due(payload.limit)
    return OutboxFlushResult(
        processed=processed.processed,
        sent=processed.sent,
        failed=processed.failed,
        dead=processed.dead,
        errors=processed.errors,
        revived=revived,
    )


# ---------- Pull К3/К4/К5 (шаг 5.3, решение владельца: PULL) ----------


def _pull_result(result: Any) -> SpinePullResult:
    """Единый маппинг доменного результата pull в ответ роута (без UUID)."""
    return SpinePullResult(
        status=result.status,
        contract=result.contract,
        accepted=result.accepted,
        duplicates=result.duplicates,
        diagnostics=list(result.diagnostics or []),
        payload_version=result.payload_version,
        fetched_at=result.fetched_at,
        # К3: снимок покрытия — отдельный факт, `accepted` его не считает
        # (§5.8.1, дефект N2 прогона К3). У К4/К5 поля в результате нет.
        coverage_stored=getattr(result, "coverage_stored", None),
    )


async def _run_pull(
    contract: SpineContract,
    payload: SpinePullRequest,
    project_code: str,
    user: User,
    sync_service: Any,
    stage_repo: Any,
    project_repo: Any,
    member_repo: Any,
) -> SpinePullResult | JSONResponse:
    """Выполнить pull и отдать 200/422 без `raise` на отказе.

    Отказ применения — `JSONResponse(422)` **без** `raise`: зависимость
    `get_db_session` коммитит транзакцию, поэтому строки журнала (попытки
    `to_sod` + одна строка применения `from_sod`) сохраняются. Через
    `HTTPException` это невозможно (rollback унесёт журнал).

    Адрес — единственный источник периметра (вариант A): проект приходит
    **путём** (`/api/spine/projects/{project_code}/pull/k{3,4,5}`), владельца
    по коду уже проверил router-level гвард (`enforce_ownership` → ветка
    `project_code`). Здесь обработчик остаётся второй линией и проверяет то,
    чего гвард проверить не может:

    * проект по коду доступен актору (`_project_by_code_for_access` +
      `_ensure_project_access`) — та же доменная политика и тот же `404` с
      телом `NOT_FOUND_DETAIL`;
    * **этап принадлежит проекту из пути** (R2): иначе адрес перестаёт быть
      адресом («мой код + чужой этап»), и отказ — тот же `404`;
    * дефект стадии строки (`UnknownStageError`) до проверки доступа не
      выходит: сначала доступ, потом доменный `409` (аудит Г12, S-3) —
      поэтому здесь `stage_for_access`, а не прямой `stage_repo.get`.

    `release_stage_id` остаётся ключом этапа в теле: адрес проекта в
    `call_key` не входит (`call:pull-k3-<stage_external_id>-<schema>`), поэтому
    смена адресации идемпотентность журнала не сдвигает.
    """
    require_gip_or_admin(user)
    project = await _project_by_code_for_access(
        project_code, user, project_repo, member_repo
    )
    await _ensure_project_access(project, user, member_repo)
    stage = await stage_for_access(
        stage_repo,
        payload.release_stage_id,
        user,
        member_repo,
        project_repo,
    )
    if stage is None:
        raise _not_found(NOT_FOUND_DETAIL)
    if stage.project_id != project.id:
        # Этап чужого проекта по своему коду: отказ неотличим от «нет такого
        # этапа», иначе адрес сообщал бы о существовании чужой строки (П-3).
        raise _not_found(NOT_FOUND_DETAIL)
    await _ensure_stage_access(stage, user, project_repo, member_repo)
    try:
        if contract is SpineContract.K3:
            result = await sync_service.pull_k3(payload.release_stage_id)
        elif contract is SpineContract.K4:
            result = await sync_service.pull_k4(payload.release_stage_id)
        else:
            result = await sync_service.pull_k5(payload.release_stage_id)
    except SpineUnavailableError as err:
        # Pull не ставится в outbox: недоступность СОД — 503, не 202.
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="СОД недоступен: повторите позже",
        ) from err

    dto = _pull_result(result)
    if result.status == PULL_STATUS_REJECTED:
        return JSONResponse(
            status_code=422,
            content=dto.model_dump(mode="json"),
        )
    return dto


@router.post(
    "/spine/projects/{project_code}/pull/k3",
    response_model=SpinePullResult,
    summary="Прочитать статусы комплектов из СОД (К3, действие ГИПа)",
)
async def pull_k3(
    project_code: str,
    payload: SpinePullRequest,
    user: CurrentUserDep,
    sync_service: SpineSyncServiceDep,
    stage_repo: ReleaseStageRepoDep,
    project_repo: ProjectRepoDep,
    member_repo: ProjectMemberRepoDep,
) -> Any:
    return await _run_pull(
        SpineContract.K3,
        payload,
        project_code,
        user,
        sync_service,
        stage_repo,
        project_repo,
        member_repo,
    )


@router.post(
    "/spine/projects/{project_code}/pull/k4",
    response_model=SpinePullResult,
    summary="Прочитать скорость и прогноз из СОД (К4, действие ГИПа)",
)
async def pull_k4(
    project_code: str,
    payload: SpinePullRequest,
    user: CurrentUserDep,
    sync_service: SpineSyncServiceDep,
    stage_repo: ReleaseStageRepoDep,
    project_repo: ProjectRepoDep,
    member_repo: ProjectMemberRepoDep,
) -> Any:
    return await _run_pull(
        SpineContract.K4,
        payload,
        project_code,
        user,
        sync_service,
        stage_repo,
        project_repo,
        member_repo,
    )


@router.post(
    "/spine/projects/{project_code}/pull/k5",
    response_model=SpinePullResult,
    summary="Прочитать исходы предъявлений из СОД (К5, действие ГИПа)",
)
async def pull_k5(
    project_code: str,
    payload: SpinePullRequest,
    user: CurrentUserDep,
    sync_service: SpineSyncServiceDep,
    stage_repo: ReleaseStageRepoDep,
    project_repo: ProjectRepoDep,
    member_repo: ProjectMemberRepoDep,
) -> Any:
    return await _run_pull(
        SpineContract.K5,
        payload,
        project_code,
        user,
        sync_service,
        stage_repo,
        project_repo,
        member_repo,
    )


# ---------- Pull К0-a/К0-b (ред. 2.1 §3: зеркало разделов) ----------


def _k0_sections_dto(result: Any) -> SpineK0SectionsPullResult:
    """Доменный результат К0-a → ответ роута (без UUID и без id БД)."""
    return SpineK0SectionsPullResult(
        status=result.status,
        contract=result.contract,
        project_code=result.project_code,
        object_type=(
            result.object_type.value if result.object_type is not None else None
        ),
        object_type_source=(
            result.object_type_source.value
            if result.object_type_source is not None
            else None
        ),
        stage=result.stage,
        stage_changed=result.stage_changed,
        created=result.created,
        updated=result.updated,
        archived=result.archived,
        orphan_referenced=result.orphan_referenced,
        diagnostics=list(result.diagnostics or []),
        payload_version=result.payload_version,
        fetched_at=result.fetched_at,
    )


def _k0_preset_dto(result: Any) -> SpineK0PresetPullResult:
    """Доменный результат К0-b → ответ роута; образец не пишется в БД."""
    preset = result.preset
    return SpineK0PresetPullResult(
        status=result.status,
        contract=result.contract,
        preset_key=preset.preset_key if preset is not None else None,
        stage=preset.stage if preset is not None else None,
        object_type=(
            preset.object_type.value if preset is not None else None
        ),
        template=preset.template if preset is not None else None,
        sections=(
            [
                SpineK0PresetSectionRead(
                    code=row.code,
                    name=row.name,
                    order=row.order,
                    parent_code=row.parent_code,
                    canonical_mark=row.canonical_mark,
                    note=row.note,
                )
                for row in preset.sections
            ]
            if preset is not None
            else []
        ),
        diagnostics=list(result.diagnostics or []),
        payload_version=result.payload_version,
        fetched_at=result.fetched_at,
    )


#: Статус применения К0 → HTTP-код. Отсутствие в таблице — 200: успех,
#: повтор (`duplicate`) и отключённый pull (`skipped`) — не ошибки запроса.
_K0_HTTP_STATUS: dict[str, int] = {
    PULL_STATUS_NOT_FOUND: 404,
    PULL_STATUS_REJECTED: 422,
    PULL_STATUS_UNAVAILABLE: 503,
}


def _k0_response(dto: Any) -> Any:
    """Отдать ответ по исходу применения К0 без `raise` на отказе.

    `raise` через `HTTPException` откатил бы транзакцию зависимости
    `get_db_session` вместе со строкой журнала применения, поэтому отказы
    возвращаются `JSONResponse` (то же решение, что у pull К3/К4/К5).
    Для 503 тело фиксированное: текст исключения и диагностика в ответ не
    попадают (§6.2 плана 5.3), причина остаётся в журнале `spine_call_log`.
    """
    code = _K0_HTTP_STATUS.get(dto.status)
    if code is None:
        return dto
    if code == status.HTTP_503_SERVICE_UNAVAILABLE:
        return JSONResponse(
            status_code=code,
            content={"detail": "СОД недоступен: повторите позже"},
        )
    return JSONResponse(status_code=code, content=dto.model_dump(mode="json"))


@router.post(
    "/spine/projects/{project_code}/pull/k0-sections",
    response_model=SpineK0SectionsPullResult,
    summary="Прочитать состав разделов проекта из СОД (К0-a, действие ГИПа)",
)
async def pull_k0_sections(
    project_code: str,
    payload: SpineK0SectionsPullRequest,
    user: CurrentUserDep,
    sync_service: SpineSyncServiceDep,
    project_repo: ProjectRepoDep,
    member_repo: ProjectMemberRepoDep,
) -> Any:
    """Pull К0-a: привести зеркало разделов проекта к составу СОД (§3.4).

    Права — как у остальных pull-триггеров: действие «вниз/из СОД» доступно
    ГИПу или администратору (`require_gip_or_admin`), плюс **членство** в
    проекте, чей состав запрашивается. Код проекта теперь приходит **путём**
    (`/api/spine/projects/{project_code}/pull/k0-sections`), поэтому владельца
    первым разрешает router-level гвард, а обработчик остаётся второй линией
    (`_project_by_code_for_access` + `_ensure_project_access`) — на случай,
    если гвард когда-нибудь перестанет видеть это имя.

    Код проекта в теле больше не нужен (адрес авторитетен, R1): поле осталось
    необязательным ради уже развёрнутых клиентов, но при расхождении с путём
    запрос отвергается `400` — два разных периметра в одном запросе
    недопустимы.
    """
    require_gip_or_admin(user)
    if payload.project_code is not None and payload.project_code != project_code:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="project_code в теле не совпадает с кодом проекта в адресе",
        )
    project = await _project_by_code_for_access(
        project_code, user, project_repo, member_repo
    )
    await _ensure_project_access(project, user, member_repo)

    result = await sync_service.pull_sections(project_code)
    return _k0_response(_k0_sections_dto(result))


@router.post(
    "/spine/pull/k0-presets",
    response_model=SpineK0PresetPullResult,
    summary="Прочитать пресет-образец разделов из СОД (К0-b, действие ГИПа)",
)
async def pull_k0_presets(
    payload: SpineK0PresetPullRequest,
    user: CurrentUserDep,
    sync_service: SpineSyncServiceDep,
) -> Any:
    """Pull К0-b: пресет-образец по паре «стадия + тип объекта» (§3.3).

    Права — `require_gip_or_admin`, как у остальных pull-триггеров. Проверки
    членства здесь нет и она не нужна: К0-b — **глобальный образец** СОД, а не
    данные проекта (на состав уже созданного проекта он не влияет), поэтому
    проекта, к которому можно было бы привязать членство, у маршрута нет.
    """
    require_gip_or_admin(user)
    try:
        result = await sync_service.pull_presets(
            payload.stage, payload.object_type
        )
    except UnknownStageError:
        # Стадия в обозначении СОД уходит в путь запроса, поэтому дефект
        # стадии (если появится разбор стадии на этом пути) обязан давать
        # доменный `409`, а не `400` от широкого перехвата (M1/S-2).
        raise
    except ValueError as err:
        raise _bad_request(err) from err
    return _k0_response(_k0_preset_dto(result))


@router.get(
    "/spine/health",
    response_model=SpineHealthRead,
    summary="Health-панель спайна: очередь и последние вызовы (JWT)",
)
async def get_spine_health(
    user: CurrentUserDep,
    outbox_service: SpineOutboxServiceDep,
    log_repo: SpineCallLogRepoDep,
) -> SpineHealthRead:
    _require_gip_or_admin(user)
    counts = await outbox_service.status_counts()
    recent = await log_repo.list_recent(20)
    errors = [
        entry.error
        for entry in recent
        if entry.error
        and entry.status in (SpineCallStatus.FAILED, SpineCallStatus.TIMEOUT)
    ]
    return SpineHealthRead(
        outbox=counts,
        last_calls=[SpineCallLogRead.model_validate(e) for e in recent],
        errors=errors[:10],
    )

# ---------- Задание сверху (Г11, ред. 2.5 §3.7) ----------


def _assignment_dto(result: Any) -> SpineAssignmentResult:
    """Доменный результат задания → ответ роута (UUID и токенов нет)."""
    return SpineAssignmentResult(
        outcome=result.outcome,
        ok=result.ok,
        message=result.message,
        external_id=result.external_id,
        http_status=result.http_status,
        applied_value=result.applied_value,
        payload_version=result.payload_version,
        sent=result.sent,
    )


def _assignment_response(dto: SpineAssignmentResult) -> Any:
    """Отдать исход задания, не теряя строку журнала вызова.

    `raise` через `HTTPException` откатил бы транзакцию зависимости
    `get_db_session` вместе со строкой журнала `spine_call_log`, поэтому
    неуспешные исходы возвращаются `JSONResponse` (то же решение, что у pull
    К0/К3/К4/К5). `409 value_already_set` — именно 409: расхождение факта,
    а не сбой, и человек должен увидеть это как расхождение (§3.7, §8 Г11).

    Неизвестный исход по умолчанию — **502**, а не 200: исход без записи в
    словаре не должен выглядеть успехом («успех с `ok=false`» — тот же тихий
    успех, аудит Г11, S8).
    """
    code = OUTCOME_HTTP_STATUS.get(dto.outcome, status.HTTP_502_BAD_GATEWAY)
    if code == status.HTTP_200_OK:
        return dto
    return JSONResponse(status_code=code, content=dto.model_dump(mode="json"))


@router.post(
    "/spine/projects/{project_code}/assignments",
    response_model=SpineAssignmentResult,
    summary="Задать в СОД тип объекта или раздел (К6, разовое исключение)",
)
async def send_assignment(
    project_code: str,
    payload: SpineAssignmentRequest,
    user: CurrentUserDep,
    assignment_service: SpineAssignmentServiceDep,
    project_repo: ProjectRepoDep,
    member_repo: ProjectMemberRepoDep,
) -> Any:
    """Разовое задание сверху: один вызов — один объект (ред. 2.5 §3.7).

    Это **исключение** из штатного режима (§1.4), а не поток: ГИП задаёт
    пустой в СОД тип объекта или раздел/марку вне набора, указывая основание.
    Права — ГИП/ADMIN (`require_gip_or_admin`), плюс членство в проекте: код
    проекта приходит путём и угадывается, поэтому чужой проект отвечает тем
    же 404, что и несуществующий (fail-closed).

    `initiator_label` берётся из текущего пользователя ГИП (отображаемое имя),
    `assigned_at` — момент решения на сервере: внутренние UUID наружу не
    уходят (§1.1, §3.7).
    """
    require_gip_or_admin(user)
    project = await _project_by_code_for_access(
        project_code, user, project_repo, member_repo
    )
    await _ensure_project_access(project, user, member_repo)

    result = await assignment_service.send(
        project_code=project.code,
        kind=payload.kind,
        value=payload.value,
        name=payload.name,
        reason=payload.reason,
        initiator_label=user.name,
    )
    return _assignment_response(_assignment_dto(result))
