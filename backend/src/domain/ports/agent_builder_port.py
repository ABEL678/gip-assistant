"""Порт конструктора агентов СОД (К7, `/api/v1/agent-builder/`).

Чистый домен: только stdlib (dataclasses, abc, typing). Никаких httpx,
FastAPI, SQLAlchemy, Pydantic — транспорт живёт в `adapters/agent_builder`.

Данные — dataclass'ы stdlib; ответы СОД обёрнуты в типизированные DTO,
которые сохраняют исходный `raw`-payload (BFF отдаёт его без изменений).
Исключения различают смысл ответа СОД (коды К7), чтобы BFF маппил их в
коды GIP без разбора текста ошибки.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

AGENT_BUILDER_SCHEMA_VERSION = "agent-builder-v1"
#: Сегмент пути после `SOD_BASE_URL` (который включает `/api/v1`).
AGENT_BUILDER_SECTION = "/agent-builder"

SCOPE_READ = "agent:read"
SCOPE_WRITE = "agent:write"
SCOPE_RUN = "agent:run"
SCOPE_RESUME = "agent:resume"
#: Полный набор ожидаемых scope сервисного токена GIP → СОД (К7 §2.1).
AGENT_BUILDER_SCOPES: tuple[str, ...] = (
    SCOPE_READ,
    SCOPE_WRITE,
    SCOPE_RUN,
    SCOPE_RESUME,
)

RUN_SOURCE_GIP = "gip"


class AgentBuilderError(RuntimeError):
    """Базовая ошибка контура конструктора (К7)."""

    def __init__(
        self,
        message: str = "",
        *,
        code: str | None = None,
        details: dict[str, Any] | None = None,
        issues: list[Any] | None = None,
        http_status: int | None = None,
    ) -> None:
        super().__init__(message)
        self.code: str | None = code
        self.details: dict[str, Any] = dict(details or {})
        self.issues: list[Any] = list(issues or [])
        self.http_status: int | None = http_status

    @property
    def reason(self) -> str | None:
        """`details.reason` конверта ошибок СОД (§5 К7)."""
        value = self.details.get("reason")
        return str(value) if isinstance(value, str) else None


class AgentBuilderDisabledError(AgentBuilderError):
    """Интеграция выключена или не настроена (fail-closed, без сети)."""


class AgentBuilderAuthError(AgentBuilderError):
    """401 СОД: сервисный токен не принят (невалиден/отозван/истёк)."""


class AgentBuilderForbiddenError(AgentBuilderError):
    """403 СОД или отсутствие ожидаемого scope в локальной настройке."""


class AgentBuilderNotFoundError(AgentBuilderError):
    """404 СОД: граф/версия/запуск/проект отсутствует или чужой компании."""


class AgentBuilderValidationError(AgentBuilderError):
    """422 СОД: схема запроса/контекст/граф не прошли валидацию."""


class AgentBuilderConflictError(AgentBuilderError):
    """409 СОД: идемпотентность, состояние запуска, версия графа, таймаут HITL."""


class AgentBuilderUnavailableError(AgentBuilderError):
    """СОД недоступен: транспорт, 5xx после попыток, лимит попыток."""


class AgentBuilderTimeoutError(AgentBuilderUnavailableError):
    """Таймаут обращения к СОД (или лимит попыток исчерпан по таймаутам)."""


class AgentBuilderProjectNotBoundError(AgentBuilderError):
    """Проект GIP не сопоставлен с проектом СОД (сеть не вызывается)."""


# --------------------------------------------------------------------------
# DTO запросов
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class AgentBuilderRunContext:
    """Контекст внешнего запуска (`context` в `POST runs/`, §4 К7)."""

    project_external_id: str
    actor_external_id: str
    on_behalf_of: str
    source: str = RUN_SOURCE_GIP

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "project_external_id": self.project_external_id,
            "actor_external_id": self.actor_external_id,
            "on_behalf_of": self.on_behalf_of,
        }


@dataclass
class AgentBuilderRunRequest:
    """Тело создания запуска: граф/версия, вход и серверный контекст."""

    graph_version: int | None = None
    graph: int | None = None
    version: int | None = None
    input: dict[str, Any] = field(default_factory=dict)
    context: AgentBuilderRunContext | None = None

    def to_dict(self) -> dict[str, Any]:
        body: dict[str, Any] = {"input": dict(self.input)}
        if self.graph_version is not None:
            body["graph_version"] = self.graph_version
        if self.graph is not None:
            # К7 требует целые числа; приводим и здесь, чтобы в СОД не ушла
            # строка, даже если запрос собрали в обход DTO.
            body["graph"] = int(self.graph)
            body["version"] = int(self.version) if self.version is not None else None
        if self.context is not None:
            body["context"] = self.context.to_dict()
        return body


@dataclass(frozen=True)
class AgentBuilderResumeDecision:
    """Решение HITL для `POST runs/{id}/resume/` (§3.4 К7)."""

    decision: str
    data: dict[str, Any] | None = None
    comment: str | None = None

    def to_dict(self) -> dict[str, Any]:
        body: dict[str, Any] = {"decision": self.decision}
        if self.data is not None:
            body["data"] = dict(self.data)
        if self.comment is not None:
            body["comment"] = self.comment
        return body


# --------------------------------------------------------------------------
# DTO ответов: типизированные обёртки над payload СОД (`raw` сохраняется)
# --------------------------------------------------------------------------


@dataclass
class AgentBuilderPayload:
    """База ответа: исходный JSON-объект СОД без изменений."""

    raw: dict[str, Any] = field(default_factory=dict)
    http_status: int = 200

    def to_dict(self) -> dict[str, Any]:
        return dict(self.raw)


@dataclass
class AgentBuilderGraphList(AgentBuilderPayload):
    graphs: list[dict[str, Any]] = field(default_factory=list)
    count: int = 0

    @classmethod
    def from_payload(
        cls, payload: dict[str, Any], *, http_status: int = 200
    ) -> AgentBuilderGraphList:
        graphs = payload.get("graphs")
        items = list(graphs) if isinstance(graphs, list) else []
        count = payload.get("count")
        return cls(
            raw=dict(payload),
            http_status=http_status,
            graphs=items,
            count=int(count) if isinstance(count, int) else len(items),
        )


@dataclass
class AgentBuilderGraph(AgentBuilderPayload):
    graph: dict[str, Any] = field(default_factory=dict)
    version: int | None = None

    @classmethod
    def from_payload(
        cls, payload: dict[str, Any], *, http_status: int = 200
    ) -> AgentBuilderGraph:
        graph = payload.get("graph")
        version = payload.get("version")
        return cls(
            raw=dict(payload),
            http_status=http_status,
            graph=dict(graph) if isinstance(graph, dict) else {},
            version=version if isinstance(version, int) else None,
        )


@dataclass
class AgentBuilderTemplateList(AgentBuilderPayload):
    templates: list[dict[str, Any]] = field(default_factory=list)
    count: int = 0

    @classmethod
    def from_payload(
        cls, payload: dict[str, Any], *, http_status: int = 200
    ) -> AgentBuilderTemplateList:
        templates = payload.get("templates")
        items = list(templates) if isinstance(templates, list) else []
        count = payload.get("count")
        return cls(
            raw=dict(payload),
            http_status=http_status,
            templates=items,
            count=int(count) if isinstance(count, int) else len(items),
        )


@dataclass
class AgentBuilderValidationResult(AgentBuilderPayload):
    valid: bool = False
    errors: list[Any] = field(default_factory=list)
    warnings: list[Any] = field(default_factory=list)

    @classmethod
    def from_payload(
        cls, payload: dict[str, Any], *, http_status: int = 200
    ) -> AgentBuilderValidationResult:
        errors = payload.get("errors")
        warnings = payload.get("warnings")
        return cls(
            raw=dict(payload),
            http_status=http_status,
            valid=bool(payload.get("valid")),
            errors=list(errors) if isinstance(errors, list) else [],
            warnings=list(warnings) if isinstance(warnings, list) else [],
        )


@dataclass
class AgentBuilderRun(AgentBuilderPayload):
    run: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_payload(
        cls, payload: dict[str, Any], *, http_status: int = 200
    ) -> AgentBuilderRun:
        run = payload.get("run")
        return cls(
            raw=dict(payload),
            http_status=http_status,
            run=dict(run) if isinstance(run, dict) else {},
        )

    @property
    def run_id(self) -> Any:
        return self.run.get("id")


@dataclass
class AgentBuilderRunList(AgentBuilderPayload):
    runs: list[dict[str, Any]] = field(default_factory=list)
    count: int = 0

    @classmethod
    def from_payload(
        cls, payload: dict[str, Any], *, http_status: int = 200
    ) -> AgentBuilderRunList:
        runs = payload.get("runs")
        items = list(runs) if isinstance(runs, list) else []
        count = payload.get("count")
        return cls(
            raw=dict(payload),
            http_status=http_status,
            runs=items,
            count=int(count) if isinstance(count, int) else len(items),
        )


@dataclass
class AgentBuilderEventPage(AgentBuilderPayload):
    run_id: Any = None
    status: str | None = None
    is_terminal: bool = False
    events: list[dict[str, Any]] = field(default_factory=list)
    next_after_seq: int = 0
    has_more: bool = False

    @classmethod
    def from_payload(
        cls, payload: dict[str, Any], *, http_status: int = 200
    ) -> AgentBuilderEventPage:
        events = payload.get("events")
        next_seq = payload.get("next_after_seq")
        return cls(
            raw=dict(payload),
            http_status=http_status,
            run_id=payload.get("run_id"),
            status=payload.get("status")
            if isinstance(payload.get("status"), str)
            else None,
            is_terminal=bool(payload.get("is_terminal")),
            events=list(events) if isinstance(events, list) else [],
            next_after_seq=int(next_seq) if isinstance(next_seq, int) else 0,
            has_more=bool(payload.get("has_more")),
        )


@dataclass
class AgentBuilderTrace(AgentBuilderPayload):
    run_id: Any = None

    @classmethod
    def from_payload(
        cls, payload: dict[str, Any], *, http_status: int = 200
    ) -> AgentBuilderTrace:
        return cls(
            raw=dict(payload),
            http_status=http_status,
            run_id=payload.get("run_id"),
        )


# --------------------------------------------------------------------------
# Порт
# --------------------------------------------------------------------------


class AgentBuilderPort(ABC):
    """Транспортный контракт конструктора агентов СОД (К7)."""

    @abstractmethod
    async def list_graphs(self) -> AgentBuilderGraphList: ...

    @abstractmethod
    async def get_graph(
        self, graph_id: str, version: int | None = None
    ) -> AgentBuilderGraph: ...

    @abstractmethod
    async def list_templates(self) -> AgentBuilderTemplateList: ...

    @abstractmethod
    async def create_graph(self, payload: dict[str, Any]) -> AgentBuilderGraph: ...

    @abstractmethod
    async def update_graph(
        self, graph_id: str, payload: dict[str, Any]
    ) -> AgentBuilderGraph: ...

    @abstractmethod
    async def validate_graph(
        self, payload: dict[str, Any]
    ) -> AgentBuilderValidationResult: ...

    @abstractmethod
    async def create_run(
        self, request: AgentBuilderRunRequest, idempotency_key: str
    ) -> AgentBuilderRun: ...

    @abstractmethod
    async def list_runs(
        self, status: str | None = None, graph: str | None = None
    ) -> AgentBuilderRunList: ...

    @abstractmethod
    async def get_run(self, run_id: str) -> AgentBuilderRun: ...

    @abstractmethod
    async def list_run_events(
        self, run_id: str, after_seq: int = 0
    ) -> AgentBuilderEventPage: ...

    @abstractmethod
    async def get_run_trace(self, run_id: str) -> AgentBuilderTrace: ...

    @abstractmethod
    async def cancel_run(
        self, run_id: str, payload: dict[str, Any] | None = None
    ) -> AgentBuilderRun: ...

    @abstractmethod
    async def resume_run(
        self, run_id: str, payload: dict[str, Any]
    ) -> AgentBuilderRun: ...
