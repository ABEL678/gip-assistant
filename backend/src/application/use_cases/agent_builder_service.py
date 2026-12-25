"""Use case конструктора агентов СОД (К7): привязка проекта и BFF-сценарии.

Правила:
- проект берётся только из пути/guard'а GIP; `project_external_id` — из
  привязки `SOD_AGENT_BUILDER_PROJECT_MAP` (проект вне привязки → ошибка без
  сетевого вызова);
- `actor_external_id` = UUID текущего пользователя GIP, `on_behalf_of` —
  человекочитаемый идентификатор (email/имя) для аудита СОД;
- запуски СОД привязаны к компании токена, поэтому выдача/управление чужим
  (по проекту) запуском отклоняется в GIP с 404 до проксирования;
- интеграция выключена (`port is None`) → `AgentBuilderDisabledError` (503).
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from backend.src.application.dto.agent_builder import (
    AgentBuilderResumeRequest,
    AgentBuilderRunCreateRequest,
)
from backend.src.domain.entities.user import User
from backend.src.domain.ports.agent_builder_port import (
    AgentBuilderDisabledError,
    AgentBuilderEventPage,
    AgentBuilderGraph,
    AgentBuilderGraphList,
    AgentBuilderNotFoundError,
    AgentBuilderPort,
    AgentBuilderProjectNotBoundError,
    AgentBuilderResumeDecision,
    AgentBuilderRun,
    AgentBuilderRunContext,
    AgentBuilderRunList,
    AgentBuilderRunRequest,
    AgentBuilderTemplateList,
    AgentBuilderTrace,
    AgentBuilderValidationResult,
)


class AgentBuilderService:
    """BFF-сценарии раздела «Агенты» поверх `AgentBuilderPort`."""

    def __init__(
        self,
        *,
        port: AgentBuilderPort | None,
        project_map: dict[str, str] | None = None,
    ) -> None:
        self._port = port
        self._project_map = {
            str(key).strip().lower(): str(value).strip()
            for key, value in (project_map or {}).items()
            if str(key).strip() and str(value).strip()
        }

    @property
    def enabled(self) -> bool:
        return self._port is not None

    def _require_port(self) -> AgentBuilderPort:
        if self._port is None:
            raise AgentBuilderDisabledError(
                "интеграция конструктора агентов выключена",
                code="agent_builder_disabled",
            )
        return self._port

    # ---------- привязка проекта и контекст ----------

    def project_external_id(self, project_id: UUID) -> str:
        """`project_external_id` СОД для проекта GIP или ошибка привязки."""
        value = self._project_map.get(str(project_id).lower())
        if not value:
            raise AgentBuilderProjectNotBoundError(
                "Проект не привязан к СОД: задайте привязку проекта в "
                "настройках интеграции конструктора агентов",
                code="project_not_bound",
                details={"project_id": str(project_id)},
            )
        return value

    @staticmethod
    def on_behalf_of(actor: User) -> str:
        """Человекочитаемый инициатор для аудита СОД (email/имя/UUID)."""
        value = (getattr(actor, "email", None) or "").strip()
        if not value:
            value = (getattr(actor, "name", None) or "").strip()
        if not value:
            value = str(actor.id)
        return value[:255]

    def build_context(self, project_id: UUID, actor: User) -> AgentBuilderRunContext:
        """Контекст запуска: проект из привязки, инициатор — текущий пользователь."""
        return AgentBuilderRunContext(
            project_external_id=self.project_external_id(project_id),
            actor_external_id=str(actor.id),
            on_behalf_of=self.on_behalf_of(actor),
        )

    @staticmethod
    def _ensure_run_in_project(run_payload: dict[str, Any], external_id: str) -> None:
        """Запуск принадлежит проекту (по контексту запуска) или 404."""
        context = run_payload.get("context")
        if (
            not isinstance(context, dict)
            or context.get("project_external_id") != external_id
        ):
            raise AgentBuilderNotFoundError(
                "Объект не найден",
                code="run_not_found",
                http_status=404,
            )

    # ---------- графы и шаблоны (уровень компании СОД) ----------

    async def list_graphs(self) -> AgentBuilderGraphList:
        return await self._require_port().list_graphs()

    async def get_graph(
        self, graph_id: str, version: int | None = None
    ) -> AgentBuilderGraph:
        return await self._require_port().get_graph(graph_id, version)

    async def list_templates(self) -> AgentBuilderTemplateList:
        return await self._require_port().list_templates()

    async def create_graph(self, payload: dict[str, Any]) -> AgentBuilderGraph:
        return await self._require_port().create_graph(payload)

    async def update_graph(
        self, graph_id: str, payload: dict[str, Any]
    ) -> AgentBuilderGraph:
        return await self._require_port().update_graph(graph_id, payload)

    async def validate_graph(
        self, payload: dict[str, Any]
    ) -> AgentBuilderValidationResult:
        return await self._require_port().validate_graph(payload)

    # ---------- запуски ----------

    async def create_run(
        self,
        project_id: UUID,
        actor: User,
        request: AgentBuilderRunCreateRequest,
        idempotency_key: str,
    ) -> AgentBuilderRun:
        port = self._require_port()
        context = self.build_context(project_id, actor)
        run_request = AgentBuilderRunRequest(
            graph_version=request.graph_version,
            graph=request.graph,
            version=request.version,
            input=request.input,
            context=context,
        )
        return await port.create_run(run_request, idempotency_key)

    async def list_runs(
        self,
        project_id: UUID,
        status: str | None = None,
        graph: str | None = None,
    ) -> AgentBuilderRunList:
        port = self._require_port()
        external_id = self.project_external_id(project_id)
        result = await port.list_runs(status=status, graph=graph)
        runs = [
            run
            for run in result.runs
            if isinstance(run.get("context"), dict)
            and run["context"].get("project_external_id") == external_id
        ]
        payload = dict(result.raw)
        payload["runs"] = runs
        payload["count"] = len(runs)
        return AgentBuilderRunList.from_payload(payload)

    async def get_run(self, project_id: UUID, run_id: str) -> AgentBuilderRun:
        port = self._require_port()
        external_id = self.project_external_id(project_id)
        result = await port.get_run(run_id)
        self._ensure_run_in_project(result.run, external_id)
        return result

    async def list_run_events(
        self, project_id: UUID, run_id: str, after_seq: int = 0
    ) -> AgentBuilderEventPage:
        port = self._require_port()
        external_id = self.project_external_id(project_id)
        current = await port.get_run(run_id)
        self._ensure_run_in_project(current.run, external_id)
        return await port.list_run_events(run_id, after_seq)

    async def get_run_trace(
        self, project_id: UUID, run_id: str
    ) -> AgentBuilderTrace:
        port = self._require_port()
        external_id = self.project_external_id(project_id)
        current = await port.get_run(run_id)
        self._ensure_run_in_project(current.run, external_id)
        return await port.get_run_trace(run_id)

    def _initiator(self, actor: User) -> dict[str, str]:
        return {
            "actor_external_id": str(actor.id),
            "on_behalf_of": self.on_behalf_of(actor),
        }

    async def cancel_run(
        self, project_id: UUID, run_id: str, actor: User
    ) -> AgentBuilderRun:
        port = self._require_port()
        external_id = self.project_external_id(project_id)
        current = await port.get_run(run_id)
        self._ensure_run_in_project(current.run, external_id)
        return await port.cancel_run(run_id, self._initiator(actor))

    async def resume_run(
        self,
        project_id: UUID,
        run_id: str,
        actor: User,
        request: AgentBuilderResumeRequest,
    ) -> AgentBuilderRun:
        port = self._require_port()
        external_id = self.project_external_id(project_id)
        current = await port.get_run(run_id)
        self._ensure_run_in_project(current.run, external_id)
        decision = AgentBuilderResumeDecision(
            decision=request.decision,
            data=request.data,
            comment=request.comment,
        )
        payload = decision.to_dict()
        payload.update(self._initiator(actor))
        return await port.resume_run(run_id, payload)
