"""Сервисные маршруты инструментов GIP для агентов СОД (задачи 4.1–4.2).

Префикс: `/api/agent-gateway/agent-tools`. Авторизация — ТОЛЬКО сервисный
JWT HS256 (`Authorization: Bearer`, aud=`gip-backend`, jti в реестре
`gateway_service_tokens`, scopes из реестра) — как в существующем
`agent-gateway`. Пользовательский JWT GIP здесь не принимается (401/403).

Scopes:
- `agent-tools:project:read` — проект;
- `agent-tools:tasks:read`   — список задач, статус задачи;
- `agent-tools:rfi:read`     — просроченные RFI;
- `agent-tools:tasks:write`  — создание/изменение задачи (без удаления).

Периметр проекта: `project_id` пути обязан быть в привязке интеграции
`SOD_AGENT_BUILDER_PROJECT_MAP` (вне привязки → 404 без чтения данных).

Пишущие вызовы: обязательны `approval_id` в теле и `Idempotency-Key`
(нет → 422); повтор ключа с тем же телом возвращает сохранённый ответ и не
создаёт дубль; ключ с другим телом → 409. Гонка одинаковых запросов (F-6а):
вставка задачи и записи ключа идёт в SAVEPOINT; при `IntegrityError` от
частичного UNIQUE `uq_agent_tool_audit_idem` вложенная транзакция
откатывается, запись перечитывается и возвращается сохранённый replay-ответ
(как при обычном повторе; ручного `commit` нет — сессией управляет
зависимость). Каждый выполненный вызов (чтение,
успешная запись, повтор) пишется в аудит `agent_tool_audit`: кто
(сервисный субъект и `jti`), что (инструмент, операция, сущность), проект,
`approval_id`, SHA-256 ключа, статус; без секретов и сырых тел.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy.exc import IntegrityError

from backend.src.adapters.api.dependencies import (
    DbSession,
    ProjectRepoDep,
    RfiAgentServiceDep,
    SettingsDep,
    TaskRepoDep,
)
from backend.src.adapters.api.gateway_auth import (
    require_gateway_service_scope,
)
from backend.src.adapters.db.repositories.agent_tool_audit_repo import (
    SqlAlchemyAgentToolAuditRepository,
)
from backend.src.adapters.security.gateway_token import GatewayPrincipal
from backend.src.application.dto.agent import RfiOverdueRead
from backend.src.application.dto.agent_tools import (
    AgentToolProjectRead,
    AgentToolTaskCreate,
    AgentToolTaskRead,
    AgentToolTaskUpdate,
)
from backend.src.domain.entities.agent_tool_audit import AgentToolAudit
from backend.src.domain.entities.task import Task
from backend.src.domain.ports.agent_tool_audit import AgentToolAuditRepository
from backend.src.domain.value_objects.enums import TaskStatus

router = APIRouter(prefix="/api/agent-gateway/agent-tools", tags=["agent-tools"])

SCOPE_PROJECT_READ = "agent-tools:project:read"
SCOPE_TASKS_READ = "agent-tools:tasks:read"
SCOPE_TASKS_WRITE = "agent-tools:tasks:write"
SCOPE_RFI_READ = "agent-tools:rfi:read"

PROJECT_NOT_FOUND_DETAIL = "Объект не найден"
TASK_NOT_FOUND_DETAIL = "Объект не найден"
IDEMPOTENCY_KEY_HEADER = "Idempotency-Key"
_MAX_TASK_PAGE = 200


def get_agent_tool_audit_repo(session: DbSession) -> AgentToolAuditRepository:
    """Репозиторий аудита инструментов (override в тестах)."""
    return SqlAlchemyAgentToolAuditRepository(session)


AgentToolAuditRepoDep = Annotated[
    AgentToolAuditRepository, Depends(get_agent_tool_audit_repo)
]


def _project_map(app_settings: Any) -> dict[str, str]:
    """Привязка проектов GIP → project_external_id СОД (fail-closed)."""
    mapping = getattr(app_settings, "agent_builder_project_map", None)
    if isinstance(mapping, dict):
        return {str(k).strip().lower(): str(v).strip() for k, v in mapping.items()}
    raw = str(getattr(app_settings, "SOD_AGENT_BUILDER_PROJECT_MAP", "") or "")
    result: dict[str, str] = {}
    for pair in raw.split(","):
        key, sep, value = pair.partition("=")
        if sep and key.strip() and value.strip():
            result[key.strip().lower()] = value.strip()
    return result


def _require_bound_project(project_id: UUID, app_settings: Any) -> str:
    """Проект в привязке интеграции или 404 (существование не раскрывается)."""
    external_id = _project_map(app_settings).get(str(project_id).lower())
    if not external_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=PROJECT_NOT_FOUND_DETAIL,
        )
    return external_id


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


IDEMPOTENCY_CONFLICT_DETAIL = "Idempotency-Key уже использован с другим телом запроса"


def _request_hash(payload: dict[str, Any]) -> str:
    canonical = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        default=str,
    )
    return _sha256(canonical)


def _idempotency_key(raw: str | None) -> str:
    key = (raw or "").strip()
    if not key:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Требуется заголовок Idempotency-Key",
        )
    if len(key) > 100:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Idempotency-Key длиннее 100 символов",
        )
    return key


def _iso(value: date | None) -> str | None:
    return value.isoformat() if value is not None else None


async def _audit(
    repo: AgentToolAuditRepository,
    principal: GatewayPrincipal,
    *,
    project_id: UUID,
    tool: str,
    operation: str,
    scope: str,
    status_value: str = "ok",
    approval_id: str | None = None,
    idempotency_key_hash: str | None = None,
    request_hash: str | None = None,
    entity_type: str | None = None,
    entity_id: UUID | None = None,
    error_code: str | None = None,
    details: dict[str, Any] | None = None,
    response: dict[str, Any] | None = None,
) -> AgentToolAudit:
    entry = AgentToolAudit(
        project_id=project_id,
        tool=tool,
        operation=operation,
        status=status_value,
        actor=str(principal.sub)[:100],
        token_jti=principal.jti,
        scope=scope,
        approval_id=approval_id,
        idempotency_key_hash=idempotency_key_hash,
        request_hash=request_hash,
        entity_type=entity_type,
        entity_id=entity_id,
        error_code=error_code,
        details=details,
        response=response,
    )
    return await repo.add(entry)


async def _replay_write(
    audit_repo: AgentToolAuditRepository,
    principal: GatewayPrincipal,
    existing: AgentToolAudit,
    *,
    project_id: UUID,
    tool: str,
    request_hash: str,
    approval_id: str | None,
) -> AgentToolTaskRead:
    """Повтор пишущего вызова по уже сохранённой записи идемпотентности.

    Тот же ключ с другим хешем тела → 409; тот же хеш → сохранённый ответ и
    запись аудита ``replayed`` (без новой строки ключа).
    """
    if existing.request_hash != request_hash:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=IDEMPOTENCY_CONFLICT_DETAIL,
        )
    await _audit(
        audit_repo,
        principal,
        project_id=project_id,
        tool=tool,
        operation="write",
        scope=SCOPE_TASKS_WRITE,
        status_value="replayed",
        approval_id=approval_id,
        entity_type="task",
        entity_id=existing.entity_id,
        details={"replayed_of": str(existing.id)},
    )
    return AgentToolTaskRead.model_validate(existing.response or {})


def _project_status(project: Any) -> str | None:
    stage = getattr(project, "stage", None)
    if stage is None:
        return None
    return str(getattr(stage, "value", stage))


# --------------------------------------------------------------------------
# Чтение
# --------------------------------------------------------------------------


@router.get(
    "/projects/{project_id}",
    response_model=AgentToolProjectRead,
    summary="Проект GIP (agent-tools:project:read)",
)
async def get_project(
    project_id: UUID,
    principal: Annotated[
        GatewayPrincipal,
        Depends(require_gateway_service_scope(SCOPE_PROJECT_READ)),
    ],
    app_settings: SettingsDep,
    project_repo: ProjectRepoDep,
    audit_repo: AgentToolAuditRepoDep,
) -> AgentToolProjectRead:
    _require_bound_project(project_id, app_settings)
    project = await project_repo.get_by_id(project_id)
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=PROJECT_NOT_FOUND_DETAIL,
        )
    result = AgentToolProjectRead(
        id=project.id,
        name=project.name,
        code=project.code,
        status=_project_status(project),
    )
    await _audit(
        audit_repo,
        principal,
        project_id=project_id,
        tool="get_project",
        operation="read",
        scope=SCOPE_PROJECT_READ,
        entity_type="project",
        entity_id=project_id,
    )
    return result


@router.get(
    "/projects/{project_id}/tasks",
    response_model=list[AgentToolTaskRead],
    summary="Задачи проекта GIP (agent-tools:tasks:read)",
)
async def list_tasks(
    project_id: UUID,
    principal: Annotated[
        GatewayPrincipal,
        Depends(require_gateway_service_scope(SCOPE_TASKS_READ)),
    ],
    app_settings: SettingsDep,
    task_repo: TaskRepoDep,
    audit_repo: AgentToolAuditRepoDep,
) -> list[AgentToolTaskRead]:
    _require_bound_project(project_id, app_settings)
    tasks = await task_repo.get_by_project(project_id, limit=_MAX_TASK_PAGE)
    result = [
        AgentToolTaskRead.model_validate(task, from_attributes=True)
        for task in tasks
    ]
    await _audit(
        audit_repo,
        principal,
        project_id=project_id,
        tool="list_tasks",
        operation="read",
        scope=SCOPE_TASKS_READ,
        entity_type="project",
        entity_id=project_id,
        details={"count": len(result)},
    )
    return result


@router.get(
    "/projects/{project_id}/tasks/{task_id}",
    response_model=AgentToolTaskRead,
    summary="Статус задачи проекта GIP (agent-tools:tasks:read)",
)
async def get_task(
    project_id: UUID,
    task_id: UUID,
    principal: Annotated[
        GatewayPrincipal,
        Depends(require_gateway_service_scope(SCOPE_TASKS_READ)),
    ],
    app_settings: SettingsDep,
    task_repo: TaskRepoDep,
    audit_repo: AgentToolAuditRepoDep,
) -> AgentToolTaskRead:
    _require_bound_project(project_id, app_settings)
    task = await task_repo.get_by_id(task_id)
    if task is None or task.project_id != project_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=TASK_NOT_FOUND_DETAIL,
        )
    result = AgentToolTaskRead.model_validate(task, from_attributes=True)
    await _audit(
        audit_repo,
        principal,
        project_id=project_id,
        tool="get_task",
        operation="read",
        scope=SCOPE_TASKS_READ,
        entity_type="task",
        entity_id=task_id,
    )
    return result


@router.get(
    "/projects/{project_id}/rfis/overdue",
    response_model=list[RfiOverdueRead],
    summary="Просроченные RFI проекта GIP (agent-tools:rfi:read)",
)
async def list_overdue_rfis(
    project_id: UUID,
    principal: Annotated[
        GatewayPrincipal,
        Depends(require_gateway_service_scope(SCOPE_RFI_READ)),
    ],
    app_settings: SettingsDep,
    service: RfiAgentServiceDep,
    audit_repo: AgentToolAuditRepoDep,
) -> list[RfiOverdueRead]:
    _require_bound_project(project_id, app_settings)
    try:
        rfis = await service.list_overdue(project_id)
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)
        ) from err
    result = [
        RfiOverdueRead.model_validate(rfi, from_attributes=True) for rfi in rfis
    ]
    await _audit(
        audit_repo,
        principal,
        project_id=project_id,
        tool="list_overdue_rfis",
        operation="read",
        scope=SCOPE_RFI_READ,
        entity_type="project",
        entity_id=project_id,
        details={"count": len(result)},
    )
    return result


# --------------------------------------------------------------------------
# Запись (HITL: approval_id + Idempotency-Key, идемпотентность, аудит)
# --------------------------------------------------------------------------


@router.post(
    "/projects/{project_id}/tasks",
    response_model=AgentToolTaskRead,
    status_code=status.HTTP_201_CREATED,
    summary="Создать задачу проекта GIP (agent-tools:tasks:write)",
)
async def create_task(
    project_id: UUID,
    payload: AgentToolTaskCreate,
    principal: Annotated[
        GatewayPrincipal,
        Depends(require_gateway_service_scope(SCOPE_TASKS_WRITE)),
    ],
    app_settings: SettingsDep,
    session: DbSession,
    task_repo: TaskRepoDep,
    audit_repo: AgentToolAuditRepoDep,
    idempotency_key: Annotated[
        str | None, Header(alias=IDEMPOTENCY_KEY_HEADER)
    ] = None,
) -> AgentToolTaskRead:
    key = _idempotency_key(idempotency_key)
    key_hash = _sha256(key)
    request_hash = _request_hash(
        {
            "tool": "create_task",
            "approval_id": payload.approval_id,
            "title": payload.title,
            "description": payload.description,
            "status": payload.status.value if payload.status else None,
            "deadline": _iso(payload.deadline),
        }
    )
    _require_bound_project(project_id, app_settings)
    existing = await audit_repo.find_by_idempotency_key(project_id, key_hash)
    if existing is not None:
        return await _replay_write(
            audit_repo,
            principal,
            existing,
            project_id=project_id,
            tool="create_task",
            request_hash=request_hash,
            approval_id=payload.approval_id,
        )

    task = Task(
        project_id=project_id,
        title=payload.title,
        description=payload.description,
        deadline=payload.deadline,
        status=payload.status or TaskStatus.NOT_STARTED,
        source="agent_gateway",
    )
    try:
        # SAVEPOINT: при гонке откатываются только вставка задачи и запись
        # ключа; внешняя транзакция запроса остаётся рабочей (её коммитит
        # зависимость get_db_session, ручного commit здесь нет).
        async with session.begin_nested():
            saved = await task_repo.save(task)
            result = AgentToolTaskRead.model_validate(saved, from_attributes=True)
            await _audit(
                audit_repo,
                principal,
                project_id=project_id,
                tool="create_task",
                operation="write",
                scope=SCOPE_TASKS_WRITE,
                approval_id=payload.approval_id,
                idempotency_key_hash=key_hash,
                request_hash=request_hash,
                entity_type="task",
                entity_id=saved.id,
                details={"idempotency_key_hash": key_hash},
                response=result.model_dump(mode="json"),
            )
    except IntegrityError:
        # Гонка одинаковых запросов (F-6а): частичный UNIQUE
        # uq_agent_tool_audit_idem не дал дубль — параллельный запрос успел
        # первым. Своя задача и запись откатились SAVEPOINT-ом; перечитываем
        # сохранённую запись и отвечаем replay-ответом (или 409 на другое тело).
        existing = await audit_repo.find_by_idempotency_key(project_id, key_hash)
        if existing is None:
            raise
        return await _replay_write(
            audit_repo,
            principal,
            existing,
            project_id=project_id,
            tool="create_task",
            request_hash=request_hash,
            approval_id=payload.approval_id,
        )
    return result


@router.patch(
    "/projects/{project_id}/tasks/{task_id}",
    response_model=AgentToolTaskRead,
    summary="Изменить задачу проекта GIP (agent-tools:tasks:write)",
)
async def update_task(
    project_id: UUID,
    task_id: UUID,
    payload: AgentToolTaskUpdate,
    principal: Annotated[
        GatewayPrincipal,
        Depends(require_gateway_service_scope(SCOPE_TASKS_WRITE)),
    ],
    app_settings: SettingsDep,
    session: DbSession,
    task_repo: TaskRepoDep,
    audit_repo: AgentToolAuditRepoDep,
    idempotency_key: Annotated[
        str | None, Header(alias=IDEMPOTENCY_KEY_HEADER)
    ] = None,
) -> AgentToolTaskRead:
    key = _idempotency_key(idempotency_key)
    key_hash = _sha256(key)
    changes = payload.changes()
    request_hash = _request_hash(
        {
            "tool": "update_task",
            "task_id": str(task_id),
            "approval_id": payload.approval_id,
            "changes": {
                field: (
                    value.value
                    if isinstance(value, TaskStatus)
                    else _iso(value)
                    if isinstance(value, date)
                    else value
                )
                for field, value in changes.items()
            },
        }
    )
    _require_bound_project(project_id, app_settings)
    existing = await audit_repo.find_by_idempotency_key(project_id, key_hash)
    if existing is not None:
        return await _replay_write(
            audit_repo,
            principal,
            existing,
            project_id=project_id,
            tool="update_task",
            request_hash=request_hash,
            approval_id=payload.approval_id,
        )

    task = await task_repo.get_by_id(task_id)
    if task is None or task.project_id != project_id:
        await _audit(
            audit_repo,
            principal,
            project_id=project_id,
            tool="update_task",
            operation="write",
            scope=SCOPE_TASKS_WRITE,
            status_value="error",
            approval_id=payload.approval_id,
            entity_type="task",
            entity_id=task_id,
            error_code="task_not_found",
        )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=TASK_NOT_FOUND_DETAIL
        )
    try:
        # SAVEPOINT: изменения задачи вносятся внутри него, чтобы при гонке
        # ключа откатились и UPDATE, и запись ключа (F-6а).
        async with session.begin_nested():
            for field, value in changes.items():
                setattr(task, field, value)
            saved = await task_repo.save(task)
            result = AgentToolTaskRead.model_validate(saved, from_attributes=True)
            await _audit(
                audit_repo,
                principal,
                project_id=project_id,
                tool="update_task",
                operation="write",
                scope=SCOPE_TASKS_WRITE,
                approval_id=payload.approval_id,
                idempotency_key_hash=key_hash,
                request_hash=request_hash,
                entity_type="task",
                entity_id=saved.id,
                details={
                    "idempotency_key_hash": key_hash,
                    "fields": sorted(changes),
                },
                response=result.model_dump(mode="json"),
            )
    except IntegrityError:
        existing = await audit_repo.find_by_idempotency_key(project_id, key_hash)
        if existing is None:
            raise
        return await _replay_write(
            audit_repo,
            principal,
            existing,
            project_id=project_id,
            tool="update_task",
            request_hash=request_hash,
            approval_id=payload.approval_id,
        )
    return result
