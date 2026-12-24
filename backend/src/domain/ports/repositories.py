"""Абстрактные интерфейсы репозиториев (порты).

Домен общается с БД через эти интерфейсы.
Реализации — в backend.src.adapters.db.repositories.
"""

from abc import ABC, abstractmethod
from datetime import date, datetime
from uuid import UUID

from backend.src.domain.entities.action import Action
from backend.src.domain.entities.agent_log import AgentLogEntry
from backend.src.domain.entities.backlog_item import BacklogItem
from backend.src.domain.entities.backlog_item_rfi_link import BacklogItemRfiLink
from backend.src.domain.entities.change import Change
from backend.src.domain.entities.cross_task import CrossTask
from backend.src.domain.entities.decision import Decision
from backend.src.domain.entities.decision_link import DecisionLink
from backend.src.domain.entities.document import Document
from backend.src.domain.entities.document_link import DocumentLink
from backend.src.domain.entities.document_type import DocumentType
from backend.src.domain.entities.document_version import DocumentVersion
from backend.src.domain.entities.email_verification_token import (
    EmailVerificationToken,
)
from backend.src.domain.entities.entity import Entity
from backend.src.domain.entities.entity_type import EntityType
from backend.src.domain.entities.external_id_link import ExternalIdLink
from backend.src.domain.entities.goal import Goal
from backend.src.domain.entities.implementation_plan import (
    ImplementationPlan,
    ImplementationPlanItem,
)
from backend.src.domain.entities.import_log import ImportLog
from backend.src.domain.entities.llm_call_log import LLMCallLog
from backend.src.domain.entities.llm_settings import LLMSettings
from backend.src.domain.entities.management_decision import ManagementDecision
from backend.src.domain.entities.norm import Norm
from backend.src.domain.entities.premise import Premise
from backend.src.domain.entities.presentation_outcome import PresentationOutcome
from backend.src.domain.entities.project import Project
from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.entities.project_section import ProjectSection
from backend.src.domain.entities.project_standard import ProjectStandard
from backend.src.domain.entities.release_stage import ReleaseStage
from backend.src.domain.entities.release_stage_milestone import ReleaseStageMilestone
from backend.src.domain.entities.result import Result
from backend.src.domain.entities.revision import Revision
from backend.src.domain.entities.revision_decision import RevisionDecision
from backend.src.domain.entities.section_executor_plan import (
    SectionExecutorPlan,
    SectionExecutorPlanHistory,
)
from backend.src.domain.entities.spine_assignment import AssignmentFact
from backend.src.domain.entities.spine_call_log import SpineCallLog
from backend.src.domain.entities.spine_outbox import SpineOutboxEntry
from backend.src.domain.entities.stage_progress import StageProgress
from backend.src.domain.entities.stop_flag import StopFlag
from backend.src.domain.entities.task import Task
from backend.src.domain.entities.user import User

# Журнал решений/предложений (G-B05/G-B06): порты вынесены в отдельный
# модуль и реэкспортируются здесь для единой точки импорта.
from backend.src.domain.ports.decision_journal import (  # noqa: E402,F401
    DecisionJournalRepository,
    RfiEscalationProposalRepository,
)
from backend.src.domain.value_objects.document import LifecycleStatus
from backend.src.domain.value_objects.enums import (
    ExternalIdObjectType,
    ExternalIdSource,
    ManagementDecisionStatus,
    ProjectStandardType,
    SpineContract,
    TaskStatus,
)


class ProjectRepository(ABC):
    """Репозиторий проектов."""

    @abstractmethod
    async def get_by_id(self, project_id: UUID) -> Project | None: ...

    @abstractmethod
    async def get_by_code(self, code: str) -> Project | None:
        """Проект по коду — периметр pull-контрактов К0/К1/К3 (ред. 2.1 §2).

        Код проекта — `project_code` в пути `/api/v1/projects/{code}/…`;
        искать проект по внутреннему UUID там нечем.
        """
        ...

    @abstractmethod
    async def get_all(self, limit: int = 100, offset: int = 0) -> list[Project]:
        """Все проекты (администратор): терпимое чтение стадии.

        Список — агрегирующее чтение: строка с неизвестной стадией не роняет
        ответ, а приходит с `stage=None` и фактическим кодом в `stage_raw`
        (аудит Г12, S-1: дефект одной строки не должен делать недоступным
        главный экран всем, включая администратора).
        """
        ...

    @abstractmethod
    async def get_by_member(
        self, user_id: UUID, limit: int = 100, offset: int = 0
    ) -> list[Project]:
        """Проекты, в которых у пользователя есть членство и та же организация.

        Заменил `get_by_owner` в R2.3: изоляция и список проектов решаются
        членством, а не колонкой `projects.owner_user_id` (deprecated, D2).
        Владелец попадает в выборку через членство `role_in_project='gip'`,
        которое пишет двойная запись (П-1). Проекты без членства не видны
        никому, кроме администратора (fail-closed, П-3). Стадия читается
        терпимо — как у `get_all` (S-1).

        G-B07: поверх членства — организация. Выборка связывает пользователя
        (`users.organization_id`) и проект (`projects.organization_id`);
        `NULL` у любой стороны или несовпадение — строка не возвращается
        (fail-closed, а не «все компании»).
        """
        ...

    @abstractmethod
    async def get_by_organization(
        self, organization_id: UUID | None, limit: int = 100, offset: int = 0
    ) -> list[Project]:
        """Проекты организации — область `ORG_HEAD` (G-B07).

        `None` — организации нет: пустой список (fail-closed). Стадия
        читается терпимо — как у `get_all` (S-1).
        """
        ...

    @abstractmethod
    async def get_organization_id(self, project_id: UUID) -> UUID | None:
        """`projects.organization_id` без декодирования стадии (G-B07).

        Нужен гейту доступа для строки с нечитаемой стадией: решение о доступе
        принимается по организации и членству **до** декодирования стадии
        (`access.raise_unreadable_stage`). `None` — строки нет или организация
        не задана; оба случая для не-администратора означают отказ (404).
        """
        ...

    @abstractmethod
    async def get_id_by_code(self, code: str) -> UUID | None:
        """id проекта по коду — **без** декодирования стадии.

        Нужен гейту доступа: строку проекта с неизвестной стадией нельзя
        прочитать как домен, но решение о доступе принимается по `id` и
        членству, а дефект выходит наружу только после него (аудит Г12, S-3:
        «нет прав → 404», декодирование стадии — после проверки доступа).
        """
        ...

    @abstractmethod
    async def save(self, project: Project) -> Project: ...

    @abstractmethod
    async def delete(self, project_id: UUID) -> None: ...


class TaskRepository(ABC):
    """Репозиторий задач."""

    @abstractmethod
    async def get_by_id(self, task_id: UUID) -> Task | None: ...

    @abstractmethod
    async def get_by_project(
        self,
        project_id: UUID,
        limit: int = 500,
        offset: int = 0,
        status: TaskStatus | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
    ) -> list[Task]:
        """Задачи проекта; список — терпимое чтение статуса (M-3).

        Строка с нераспознанным `tasks.status` не роняет список: приходит с
        `status=None` и фактическим кодом в `status_raw`. Фильтр по
        конкретному статусу (`status=<член TaskStatus>`) такие строки **не**
        показывает — они не относятся ни к одному статусу перечня; общий
        список (без фильтра) показывает их всегда.

        Окно дат (`date_from`/`date_to`) — пересечение полосы задачи
        `[created_at.date(), deadline]` с окном. Фильтр применяется **до**
        `limit`: иначе задачи окна, стоящие в порядке `sort_order, created_at`
        после предела выборки, теряются молча (MAJOR-1 аудита 15.12.2026).
        День начала полосы считается в той же зоне, что и `start_date`
        домена (`TIMELINE_TZ`).
        """
        ...

    @abstractmethod
    async def get_overdue(self, as_of: date | None = None) -> list[Task]: ...

    @abstractmethod
    async def get_upcoming(self, days: int = 3) -> list[Task]: ...

    @abstractmethod
    async def save(self, task: Task) -> Task: ...

    @abstractmethod
    async def bulk_save(self, tasks: list[Task]) -> list[Task]: ...

    @abstractmethod
    async def delete(self, task_id: UUID) -> None: ...

    @abstractmethod
    async def get_by_pair(
        self,
        project_id: UUID,
        from_section: str,
        to_section: str,
    ) -> list[Task]:
        """Задачи конкретной пары разделов."""
        ...


class CrossTaskRepository(ABC):
    """Репозиторий заданий смежникам (ячейки матрицы)."""

    @abstractmethod
    async def get_by_id(self, cross_task_id: UUID) -> CrossTask | None: ...

    @abstractmethod
    async def get_by_project(self, project_id: UUID) -> list[CrossTask]: ...

    @abstractmethod
    async def find(
        self,
        project_id: UUID,
        from_section_code: str,
        to_section_code: str,
    ) -> CrossTask | None: ...

    @abstractmethod
    async def save(self, cross_task: CrossTask) -> CrossTask: ...


class ImportLogRepository(ABC):
    """Репозиторий логов импорта Excel."""

    @abstractmethod
    async def get_by_id(self, log_id: UUID) -> ImportLog | None: ...

    @abstractmethod
    async def get_by_project(self, project_id: UUID) -> list[ImportLog]: ...

    @abstractmethod
    async def get_pending(self) -> ImportLog | None:
        """Взять первый лог со статусом 'parsing' для воркера."""
        ...

    @abstractmethod
    async def save(self, log: ImportLog) -> ImportLog: ...


class UserRepository(ABC):
    """Репозиторий пользователей."""

    @abstractmethod
    async def get_by_id(self, user_id: UUID) -> User | None: ...

    @abstractmethod
    async def get_by_telegram_id(self, telegram_id: int) -> User | None: ...

    @abstractmethod
    async def get_by_email(self, email: str) -> User | None: ...

    @abstractmethod
    async def get_all_with_telegram(self) -> list[User]:
        """Все активные пользователи с привязанным Telegram."""
        ...

    @abstractmethod
    async def save(self, user: User) -> User: ...


class EmailVerificationRepository(ABC):
    """Порт одноразовых токенов подтверждения email (задача 6.1a).

    Отдельный порт, а не методы `UserRepository`: реализацию `UserRepository`
    подменяют in-memory дублёры в роут-тестах, и новые абстрактные методы
    сломали бы их все без пользы для проверки подтверждения.
    """

    @abstractmethod
    async def create(
        self, user_id: UUID, token_hash: str, expires_at: datetime
    ) -> None:
        """Выдать токен (хеш + срок). Прежние непогашенные не трогает."""

    @abstractmethod
    async def get_pending_for_user(
        self, user_id: UUID
    ) -> EmailVerificationToken | None:
        """Последняя живая выдача кода пользователя (None — живой нет).

        Нужна подтверждению по коду: код короткий и не уникален глобально,
        поэтому поиск идёт по пользователю (email → user_id), а не по хешу
        кода. Возвращается самая свежая непогашенная запись — перевыпуск
        гасит прежние, так что живая обычно одна.
        """

    @abstractmethod
    async def register_failed_attempt(
        self, token_hash: str, now: datetime, max_attempts: int
    ) -> int:
        """Учесть неверный ввод кода; вернуть новое число неудачных попыток.

        Инкремент атомарный (один UPDATE). При достижении `max_attempts`
        запись гасится (`used_at = now`) — исчерпанный код больше не
        принимается, нужен новый запрос письма.

        Реализация обязана зафиксировать счётчик так, чтобы он пережил откат
        транзакции запроса: неверный код завершается доменной ошибкой, и
        обычная (откатываемая) запись лимит бы не исполняла (аудит B-1).
        """

    @abstractmethod
    async def consume(self, token_hash: str, now: datetime) -> UUID | None:
        """Погасить токен атомарно; вернуть `user_id` или None.

        Условия в одном UPDATE: `used_at IS NULL` и `expires_at > now`.
        Повторный/протухший токен → None (одноразовость не на честном слове).
        """

    @abstractmethod
    async def invalidate_pending(
        self, user_id: UUID, now: datetime, keep_token_hash: str | None = None
    ) -> int:
        """Погасить все непогашенные токены пользователя (перед перевыпуском).

        `keep_token_hash` — токен, который гасить нельзя (только что
        отправленная ссылка, аудит M2: прежние гасятся **после** успешной
        отправки, а не до неё).
        """

    @abstractmethod
    async def invalidate(self, token_hash: str, now: datetime) -> None:
        """Погасить один конкретный токен (компенсация неудачной отправки)."""

    @abstractmethod
    async def last_pending_issued_at(self, user_id: UUID) -> datetime | None:
        """Момент последней **живой** выдачи — основание кулдауна (аудит M1).

        Считаются только непогашенные токены: выдача, отменённая компенсацией
        из-за отказа SMTP, кулдаун не запускает.
        """

    @abstractmethod
    async def purge_expired(self, cutoff: datetime) -> int:
        """Удалить строки с `expires_at < cutoff` (уборка мусора, аудит S6)."""

    @abstractmethod
    async def mark_user_verified(
        self, user_id: UUID, now: datetime
    ) -> User | None:
        """Выставить `users.email_verified_at`, если он ещё не выставлен."""


class ProjectMemberRepository(ABC):
    """Репозиторий членства пользователей в проектах (`project_members`).

    Введён подзадачей R1.2 (таблица и backfill владельцев); с шага R2.3 —
    основание изоляции: `access.enforce_ownership` читает пару
    «проект + пользователь» этим портом и передаёт результат в доменную
    политику `project_access.ensure_access`. `projects.owner_user_id` в
    решении об доступе не участвует (deprecated, решение D2).
    """

    @abstractmethod
    async def get_by_id(self, member_id: UUID) -> ProjectMember | None: ...

    @abstractmethod
    async def get_by_id_and_project(
        self,
        member_id: UUID,
        project_id: UUID,
    ) -> ProjectMember | None:
        """Членство по id **вместе с** проверкой проекта (аудит безопасности F-2).

        `get_by_id` адресует членство только суррогатным ключом: гвард
        проверяет `project_id` из пути, а мутация по `member_id` ушла бы в
        чужой проект — тот же класс дефекта, что закрытый IDOR B1. Сервис
        обязан адресовать членство парой «id + проект»; `None` здесь означает и
        «нет такого членства», и «членство другого проекта» — вызывающий слой
        отвечает 404 в обоих случаях, чтобы не раскрывать существование.
        """
        ...

    @abstractmethod
    async def get_by_project(self, project_id: UUID) -> list[ProjectMember]:
        """Все участники проекта."""
        ...

    @abstractmethod
    async def get_by_project_and_user(
        self,
        project_id: UUID,
        user_id: UUID,
    ) -> ProjectMember | None:
        """Членство конкретного пользователя в проекте (`UNIQUE(project, user)`)."""
        ...

    @abstractmethod
    async def save(self, member: ProjectMember) -> ProjectMember: ...

    @abstractmethod
    async def upsert(self, member: ProjectMember) -> ProjectMember:
        """Создать или сменить роль членства **идемпотентно** (правило П-1).

        Вставка `INSERT … ON CONFLICT (project_id, user_id) DO UPDATE` по
        `uq_project_members_project_user`: повторная обработка (повторный
        вызов создания проекта, повторный бэкфилл, смена владельца на того же
        пользователя) не создаёт дубль и не падает от `IntegrityError`.
        В отличие от `save` (merge по `id`), ключ здесь — пара
        «проект + пользователь», то есть именно бизнес-ключ членства.
        """
        ...

    @abstractmethod
    async def delete(self, member_id: UUID) -> None: ...


class ProjectSectionRepository(ABC):
    """Репозиторий разделов проекта (`project_sections`).

    Введён подзадачей R1.3: раздел — сущность проекта, а не константа кода
    (план §1.5). Порт отдаёт домену коды проекта, но сам остаётся
    единственным местом, знающим о БД: домен I/O не делает.
    """

    @abstractmethod
    async def get_by_id(self, section_id: UUID) -> ProjectSection | None: ...

    @abstractmethod
    async def list_by_project(self, project_id: UUID) -> list[ProjectSection]:
        """Все разделы проекта в порядке `order`, затем код."""
        ...

    @abstractmethod
    async def get_by_project_and_code(
        self,
        project_id: UUID,
        code: str,
    ) -> ProjectSection | None:
        """Раздел по паре `(project_id, code)` — `UNIQUE(project_id, code)`."""
        ...

    @abstractmethod
    async def list_codes(self, project_id: UUID) -> list[str]:
        """Коды разделов проекта (валидатор гранулярности, правило П-4/П-5)."""
        ...

    @abstractmethod
    async def next_order(self, project_id: UUID) -> int:
        """Следующий порядковый номер: `max(order) + 1`, либо 0."""
        ...

    @abstractmethod
    async def count_references(self, project_id: UUID, code: str) -> int:
        """Сколько фактов проекта ссылается на код раздела.

        Считаются `backlog_items.section_code`, `tasks.section_code`,
        `tasks.to_section_code`, `cross_tasks.from_section_code`,
        `cross_tasks.to_section_code`, `documents.section_code` и
        `release_stages.section_codes` (JSONB-массив).

        Внимание: это **счёт для сообщения об ошибке**, а не защита. Проверка
        до записи не атомарна (между `count` и `DELETE`/`UPDATE` факт может
        появиться), поэтому решения «удалять / переименовывать» принимают
        только `delete_if_unreferenced` и `rename_code_if_unreferenced` —
        `NOT EXISTS` входит в сам DML-запрос.
        """
        ...

    @abstractmethod
    async def delete_if_unreferenced(self, section_id: UUID) -> bool:
        """Атомарно удалить раздел, если на его код не ссылается ни один факт.

        Один запрос `DELETE … WHERE id = :id AND NOT EXISTS (…факты…) RETURNING
        id`: проверка ссылок и удаление выполняются **одной инструкцией**, окна
        «проверили → удалили» нет (правило П-5).

        Returns:
            `True` — раздел удалён; `False` — раздела нет **или** на его код
            ссылаются факты (различает вызывающий слой через `get_by_id`).
        """
        ...

    @abstractmethod
    async def rename_code_if_unreferenced(self, section_id: UUID, code: str) -> bool:
        """Атомарно сменить `code`, если на текущий код не ссылается ни один факт.

        Один запрос `UPDATE … SET code = :code WHERE id = :id AND NOT EXISTS
        (…факты…) RETURNING id` — условие «нет ссылок» проверяется в той же
        инструкции, что и запись (правило П-4).

        Returns:
            `True` — код изменён; `False` — раздела нет **или** есть ссылки
            (занятость нового кода проверяется отдельно вызывающим слоем).
        """
        ...

    @abstractmethod
    async def list_fact_codes(self, project_id: UUID) -> list[str]:
        """Коды разделов, фактически использованные фактами проекта.

        Нужен сиду (R1.5): существующий проект получает пресет **и** все коды,
        которые уже встречаются в `backlog_items`, `tasks`,
        `cross_tasks`, `documents` и JSONB-массиве
        `release_stages.section_codes` — иначе код «вне пресета» (`СП`, `АИ`)
        остался бы без раздела и стал бы «сиротой» после ревизии M4.
        Возвращает уникальные коды в порядке возрастания.
        """
        ...

    @abstractmethod
    async def save(self, section: ProjectSection) -> ProjectSection: ...

    # Метода `delete(section_id)` в порте сознательно нет: удаление раздела без
    # проверки ссылок обходило бы правило П-5. Единственная точка удаления —
    # `delete_if_unreferenced` (условие «нет ссылок» внутри самого DELETE).


class ProjectMemberSectionRepository(ABC):
    """Репозиторий дисциплин участника проекта (`project_member_sections`).

    Введён подзадачей R1.4: связь «участник ↔ раздел» — join-таблица, а не
    массив кодов (план §2.2). Порт отдаёт домену разделы участника и участников
    раздела; составной FK в БД гарантирует, что и участник, и раздел — из
    одного проекта, поэтому сервис проверяет то же самое до вставки (409, а не
    `IntegrityError`).
    """

    @abstractmethod
    async def link(
        self,
        project_id: UUID,
        member_id: UUID,
        section_id: UUID,
    ) -> bool:
        """Выдать участнику раздел; `False` — связь уже была (идемпотентно)."""
        ...

    @abstractmethod
    async def unlink(
        self,
        project_id: UUID,
        member_id: UUID,
        section_id: UUID,
    ) -> bool:
        """Снять раздел с участника **этого** проекта (аудит F-2, F-9).

        `project_id` входит в условие `DELETE`, как и в `get_by_id_and_project`
        у членства: пара «участник + раздел» уникальна в пределах проекта, и
        снятие без проекта было бы ещё одним адресованием «второго
        идентификатора» в обход проверки `project_id` из пути.
        `False` — связи не было (идемпотентно).
        """
        ...

    @abstractmethod
    async def list_sections(self, member_id: UUID) -> list[ProjectSection]:
        """Разделы участника в порядке `order`, затем код."""
        ...

    @abstractmethod
    async def list_member_ids(
        self,
        project_id: UUID,
        section_id: UUID,
    ) -> list[UUID]:
        """Участники, за которыми закреплён раздел проекта.

        `project_id` — в условии выборки: иначе перечисление участников чужого
        проекта утекало бы по одному `section_id` (аудит F-2).
        """
        ...

    @abstractmethod
    async def count_sections(self, member_id: UUID) -> int:
        """Сколько дисциплин закреплено за участником (предупреждения сервиса)."""
        ...


class RevokedTokenRepository(ABC):
    """Список израсходованных/отозванных JWT (jti)."""

    @abstractmethod
    async def revoke_if_absent(
        self,
        jti: UUID,
        user_id: UUID,
        token_type: str,
        expires_at: datetime,
        reason: str | None = None,
    ) -> bool:
        """Атомарно занять jti. False — уже был отозван/использован."""

    @abstractmethod
    async def is_revoked(self, jti: UUID) -> bool: ...

    @abstractmethod
    async def delete_expired(self, now: datetime) -> int: ...


class EntityTypeRepository(ABC):
    """Репозиторий типов пользовательских сущностей."""

    @abstractmethod
    async def get_by_id(self, entity_type_id: UUID) -> EntityType | None: ...

    @abstractmethod
    async def list_by_project(self, project_id: UUID) -> list[EntityType]: ...

    @abstractmethod
    async def save(self, entity_type: EntityType) -> EntityType: ...

    @abstractmethod
    async def delete(self, entity_type_id: UUID) -> None: ...


class EntityRepository(ABC):
    """Репозиторий экземпляров пользовательских сущностей."""

    @abstractmethod
    async def get_by_id(self, entity_id: UUID) -> Entity | None: ...

    @abstractmethod
    async def list_by_type(self, entity_type_id: UUID) -> list[Entity]: ...

    @abstractmethod
    async def save(self, entity: Entity) -> Entity: ...

    @abstractmethod
    async def delete(self, entity_id: UUID) -> None: ...


class DocumentTypeRepository(ABC):
    """Порт репозитория типов ГОСТ-документов (справочник)."""

    @abstractmethod
    async def get_by_id(self, id: UUID) -> DocumentType | None:
        """Найти тип по ID."""

    @abstractmethod
    async def get_by_code(self, code: str) -> DocumentType | None:
        """Найти тип по коду (drawing, scheme, ...)."""

    @abstractmethod
    async def list_all(self) -> list[DocumentType]:
        """Все типы, сортировка по code."""


class DocumentRepository(ABC):
    """Порт репозитория ГОСТ-документов."""

    @abstractmethod
    async def get_by_id(self, id: UUID) -> Document | None:
        """Найти документ по ID."""

    @abstractmethod
    async def get_by_guid(self, guid: UUID) -> Document | None:
        """Найти документ по GUID (ГОСТ Р 21.101-2026, 4.1.2.2)."""

    @abstractmethod
    async def list_by_project(
        self,
        project_id: UUID,
        *,
        lifecycle_status: LifecycleStatus | None = None,
    ) -> list[Document]:
        """Документы проекта, опционально — фильтр по статусу жизненного цикла."""

    @abstractmethod
    async def save(self, document: Document) -> Document:
        """Создать или обновить документ (merge по id)."""

    @abstractmethod
    async def delete(self, id: UUID) -> None:
        """Удалить документ по ID (CASCADE на версии и связи)."""


class DocumentVersionRepository(ABC):
    """Порт репозитория версий ГОСТ-документов."""

    @abstractmethod
    async def get_by_id(self, id: UUID) -> DocumentVersion | None:
        """Найти версию по ID."""

    @abstractmethod
    async def list_by_document(self, document_id: UUID) -> list[DocumentVersion]:
        """Все версии документа, сортировка по uploaded_at DESC."""

    @abstractmethod
    async def get_current(self, document_id: UUID) -> DocumentVersion | None:
        """Текущая версия документа (is_current = TRUE)."""

    @abstractmethod
    async def save(self, version: DocumentVersion) -> DocumentVersion:
        """Создать или обновить версию."""

    @abstractmethod
    async def set_current(self, document_id: UUID, version_id: UUID) -> None:
        """Сделать version_id текущей для document_id.
        Атомарно: сбросить is_current у прежней текущей, установить у новой."""


class DocumentLinkRepository(ABC):
    """Порт репозитория связей между ГОСТ-документами."""

    @abstractmethod
    async def get_by_id(self, id: UUID) -> DocumentLink | None:
        """Найти связь по ID."""

    @abstractmethod
    async def list_by_source(self, document_id: UUID) -> list[DocumentLink]:
        """Связи, где document_id — источник."""

    @abstractmethod
    async def list_by_target(self, document_id: UUID) -> list[DocumentLink]:
        """Связи, где document_id — цель."""

    @abstractmethod
    async def save(self, link: DocumentLink) -> DocumentLink:
        """Создать или обновить связь."""

    @abstractmethod
    async def delete(self, id: UUID) -> None:
        """Удалить связь по ID."""


class PremiseRepository(ABC):
    """Порт репозитория вводных (Premise)."""

    @abstractmethod
    async def get_by_id(self, premise_id: UUID) -> Premise | None:
        """Найти вводную по ID."""

    @abstractmethod
    async def list_by_project(self, project_id: UUID) -> list[Premise]:
        """Вводные проекта, сортировка по created_at DESC."""

    @abstractmethod
    async def list_by_source_goal(self, goal_id: UUID) -> list[Premise]:
        """Вводные, где goal_id — source_goal_id."""

    @abstractmethod
    async def save(self, premise: Premise) -> Premise:
        """Создать или обновить вводную (merge по id)."""

    @abstractmethod
    async def delete(self, premise_id: UUID) -> None:
        """Удалить вводную по ID."""


class GoalRepository(ABC):
    """Порт репозитория целей (Goal)."""

    @abstractmethod
    async def get_by_id(self, goal_id: UUID) -> Goal | None:
        """Найти цель по ID."""

    @abstractmethod
    async def list_by_project(self, project_id: UUID) -> list[Goal]:
        """Цели проекта, сортировка по created_at DESC."""

    @abstractmethod
    async def save(self, goal: Goal) -> Goal:
        """Создать или обновить цель (merge по id)."""

    @abstractmethod
    async def delete(self, goal_id: UUID) -> None:
        """Удалить цель по ID."""


class DecisionRepository(ABC):
    """Порт репозитория решений (Decision)."""

    @abstractmethod
    async def get_by_id(self, decision_id: UUID) -> Decision | None:
        """Найти решение по ID."""

    @abstractmethod
    async def list_by_project(self, project_id: UUID) -> list[Decision]:
        """Решения проекта, сортировка по created_at DESC."""

    @abstractmethod
    async def get_by_ids(self, decision_ids: list[UUID]) -> list[Decision]:
        """Решения по списку ID (карточки решений, созданных из К5).

        Пустой список ID → пустой результат без запроса в БД.
        """

    @abstractmethod
    async def save(self, decision: Decision) -> Decision:
        """Создать или обновить решение (merge по id)."""

    @abstractmethod
    async def delete(self, decision_id: UUID) -> None:
        """Удалить решение по ID."""


class NormRepository(ABC):
    """Порт репозитория нормативных документов (Norm)."""

    @abstractmethod
    async def get_by_id(self, norm_id: UUID) -> Norm | None:
        """Найти норму по ID."""

    @abstractmethod
    async def get_by_code(self, project_id: UUID, code: str) -> Norm | None:
        """Найти норму по обозначению (уникально в проекте)."""

    @abstractmethod
    async def list_by_project(self, project_id: UUID) -> list[Norm]:
        """Нормы проекта, сортировка по created_at DESC."""

    @abstractmethod
    async def save(self, norm: Norm) -> Norm:
        """Создать или обновить норму (merge по id)."""

    @abstractmethod
    async def delete(self, norm_id: UUID) -> None:
        """Удалить норму по ID."""


class DecisionLinkRepository(ABC):
    """Порт репозитория связей решений (DecisionLink)."""

    @abstractmethod
    async def get_by_id(self, link_id: UUID) -> DecisionLink | None:
        """Найти связь по ID."""

    @abstractmethod
    async def list_by_decision(self, decision_id: UUID) -> list[DecisionLink]:
        """Связи, где decision_id — from или to."""

    @abstractmethod
    async def list_by_project(self, project_id: UUID) -> list[DecisionLink]:
        """Связи проекта, сортировка по created_at DESC."""

    @abstractmethod
    async def save(self, link: DecisionLink) -> DecisionLink:
        """Создать или обновить связь (merge по id)."""

    @abstractmethod
    async def delete(self, link_id: UUID) -> None:
        """Удалить связь по ID."""


class DecisionNormRepository(ABC):
    """Порт репозитория связи Decision ↔ Norm (M:N)."""

    @abstractmethod
    async def list_norms_by_decision(self, decision_id: UUID) -> list[UUID]:
        """UUID норм, связанных с решением."""

    @abstractmethod
    async def list_decisions_by_norm(self, norm_id: UUID) -> list[UUID]:
        """UUID решений, связанных с нормой."""

    @abstractmethod
    async def link(self, decision_id: UUID, norm_id: UUID) -> None:
        """Связать решение с нормой (идемпотентно)."""

    @abstractmethod
    async def unlink(self, decision_id: UUID, norm_id: UUID) -> None:
        """Разорвать связь решения с нормой."""


class RfiRepository(ABC):
    """Порт репозитория RFI (Task с is_rfi=true)."""

    @abstractmethod
    async def list_rfis_by_project(self, project_id: UUID) -> list[Task]: ...

    @abstractmethod
    async def get_rfi_by_id(self, id: UUID) -> Task | None: ...

    @abstractmethod
    async def list_by_cause_decision(self, decision_id: UUID) -> list[Task]: ...

    @abstractmethod
    async def list_by_cause_goal(self, goal_id: UUID) -> list[Task]: ...

    @abstractmethod
    async def list_overdue(
        self, today: date, project_id: UUID
    ) -> list[Task]: ...


class RevisionRepository(ABC):
    """Порт репозитория Revision."""

    @abstractmethod
    async def get_by_id(self, revision_id: UUID) -> Revision | None:
        """Найти ревизию по ID."""

    @abstractmethod
    async def list_by_document(
        self,
        document_id: UUID,
    ) -> list[Revision]:
        """Ревизии документа, сортировка по version DESC."""

    @abstractmethod
    async def save(self, revision: Revision) -> Revision:
        """Создать или обновить ревизию (merge по id)."""

    @abstractmethod
    async def delete(self, revision_id: UUID) -> None:
        """Удалить ревизию по ID."""


class ChangeRepository(ABC):
    """Порт репозитория Change."""

    @abstractmethod
    async def get_by_id(self, change_id: UUID) -> Change | None:
        """Найти изменение по ID."""

    @abstractmethod
    async def list_by_revision(self, revision_id: UUID) -> list[Change]:
        """Изменения ревизии, сортировка по field."""

    @abstractmethod
    async def save(self, change: Change) -> Change:
        """Создать или обновить изменение (merge по id)."""

    @abstractmethod
    async def delete(self, change_id: UUID) -> None:
        """Удалить изменение по ID."""


class RevisionDecisionRepository(ABC):
    """Порт репозитория RevisionDecision."""

    @abstractmethod
    async def get_by_id(self, decision_id: UUID) -> RevisionDecision | None:
        """Найти решение по ID."""

    @abstractmethod
    async def list_by_change(
        self,
        change_id: UUID,
    ) -> list[RevisionDecision]:
        """Решения по изменению, сортировка по created_at."""

    @abstractmethod
    async def save(self, decision: RevisionDecision) -> RevisionDecision:
        """Создать или обновить решение (merge по id)."""

    @abstractmethod
    async def delete(self, decision_id: UUID) -> None:
        """Удалить решение по ID."""


class StopFlagRepository(ABC):
    """Порт репозитория StopFlag."""

    @abstractmethod
    async def get_by_id(self, stop_flag_id: UUID) -> StopFlag | None:
        """Найти стоп-сигнал по ID."""

    @abstractmethod
    async def list_by_revision(self, revision_id: UUID) -> list[StopFlag]:
        """Стоп-сигналы ревизии, сортировка по created_at."""

    @abstractmethod
    async def save(self, stop_flag: StopFlag) -> StopFlag:
        """Создать или обновить стоп-сигнал (merge по id)."""

    @abstractmethod
    async def delete(self, stop_flag_id: UUID) -> None:
        """Удалить стоп-сигнал по ID."""


class ResultRepository(ABC):
    """Порт репозитория Result."""

    @abstractmethod
    async def get_by_id(self, result_id: UUID) -> Result | None:
        """Найти результат по ID."""

    @abstractmethod
    async def list_by_project(self, project_id: UUID) -> list[Result]:
        """Результаты проекта."""

    @abstractmethod
    async def list_by_goal(self, goal_id: UUID) -> list[Result]:
        """Результаты, связанные с целью."""

    @abstractmethod
    async def save(self, result: Result) -> Result:
        """Создать или обновить результат (merge по id)."""

    @abstractmethod
    async def delete(self, result_id: UUID) -> None:
        """Удалить результат по ID."""


class ProjectStandardRepository(ABC):
    """Порт репозитория ProjectStandard."""

    @abstractmethod
    async def get_by_id(self, standard_id: UUID) -> ProjectStandard | None:
        """Найти стандарт по ID."""

    @abstractmethod
    async def list_by_premise(self, premise_id: UUID) -> list[ProjectStandard]:
        """Стандарты вводной."""

    @abstractmethod
    async def list_by_type(self, type: ProjectStandardType) -> list[ProjectStandard]:
        """Стандарты типа."""

    @abstractmethod
    async def list_by_goal(self, goal_id: UUID) -> list[ProjectStandard]:
        """Стандарты, связанные с целью."""

    @abstractmethod
    async def save(self, standard: ProjectStandard) -> ProjectStandard:
        """Создать или обновить стандарт (merge по id)."""

    @abstractmethod
    async def delete(self, standard_id: UUID) -> None:
        """Удалить стандарт по ID."""


class ActionRepository(ABC):
    """Порт репозитория действий (Action)."""

    @abstractmethod
    async def get_by_id(self, action_id: UUID) -> Action | None:
        """Найти действие по ID."""

    @abstractmethod
    async def list_by_task(self, task_id: UUID) -> list[Action]:
        """Действия задачи."""

    @abstractmethod
    async def list_by_project(self, project_id: UUID) -> list[Action]:
        """Действия проекта."""

    @abstractmethod
    async def save(self, action: Action) -> Action:
        """Создать или обновить действие (merge по id)."""

    @abstractmethod
    async def delete(self, action_id: UUID) -> None:
        """Удалить действие по ID."""


class AgentLogRepository(ABC):
    """Порт журнала действий агентов (6.12e, RULES.md §12.5.5)."""

    @abstractmethod
    async def save(self, entry: AgentLogEntry) -> AgentLogEntry:
        """Записать действие агента (merge по id)."""

    @abstractmethod
    async def list_recent(
        self,
        *,
        project_id: UUID | None = None,
        organization_id: UUID | None = None,
        limit: int = 50,
    ) -> list[AgentLogEntry]:
        """Последние записи журнала, сортировка по created_at DESC.

        G-B07: `organization_id` сужает «глобальный» журнал (без `project_id`)
        до проектов этой организации; `None` — без сужения (только `ADMIN`
        либо вызов по уже проверенному `project_id`).
        """


class LLMSettingsRepository(ABC):
    """Порт репозитория настроек LLM (6.14a)."""

    @abstractmethod
    async def get_by_id(self, settings_id: UUID) -> LLMSettings | None:
        """Найти настройки по ID."""

    @abstractmethod
    async def get_active(self) -> LLMSettings | None:
        """Активная настройка (is_active = true) или None."""

    @abstractmethod
    async def list_all(self) -> list[LLMSettings]:
        """Все настройки, сортировка по created_at DESC."""

    @abstractmethod
    async def save(self, settings: LLMSettings) -> LLMSettings:
        """Создать или обновить настройки (merge по id)."""

    @abstractmethod
    async def delete(self, settings_id: UUID) -> None:
        """Удалить настройки по ID."""

    @abstractmethod
    async def deactivate_all(self) -> None:
        """Снять is_active со всех строк (перед активацией новой)."""


class LLMCallLogRepository(ABC):
    """Порт журнала вызовов LLM (`llm_call_logs`, G-B02, FR-9/FR-24).

    Журнал append-only: `add` только добавляет строку; правка/удаление не
    предусмотрены. Записи доступны для проверки и будущей передачи трасс в
    СОД (G-B11) — без сырых prompt/response/ключей.
    """

    @abstractmethod
    async def add(self, entry: LLMCallLog) -> LLMCallLog:
        """Дописать запись журнала (INSERT, без merge)."""

    @abstractmethod
    async def get_by_id(self, log_id: UUID) -> LLMCallLog | None:
        """Запись по ID."""

    @abstractmethod
    async def list_by_correlation(
        self, correlation_id: str, *, limit: int = 100
    ) -> list[LLMCallLog]:
        """Все попытки одной корреляции, от старых к новым."""

    @abstractmethod
    async def list_by_project(
        self, project_id: UUID, *, limit: int = 100
    ) -> list[LLMCallLog]:
        """Последние записи проекта, от новых к старым."""


class ReleaseStageRepository(ABC):
    """Порт репозитория релиз-этапов (ReleaseStage, шаг 5.1)."""

    @abstractmethod
    async def save(self, stage: ReleaseStage) -> ReleaseStage:
        """Создать или обновить этап (merge по id, M:N — delete + insert)."""

    @abstractmethod
    async def get(self, stage_id: UUID) -> ReleaseStage | None:
        """Найти этап по ID."""

    @abstractmethod
    async def list_by_project(self, project_id: UUID) -> list[ReleaseStage]:
        """Этапы проекта, сортировка по planned_start_date, created_at."""

    @abstractmethod
    async def get_by_spine_external_id(
        self, external_id: str
    ) -> ReleaseStage | None:
        """Этап по стабильному идентификатору обмена с СОД (pull К3/К4/К5)."""

    @abstractmethod
    async def add_result_link(self, stage_id: UUID, result_id: UUID) -> None:
        """Связать этап с результатом (M:N, идемпотентно)."""

    @abstractmethod
    async def result_ids(self, stage_id: UUID) -> list[UUID]:
        """UUID результатов, реализуемых этапом."""

    @abstractmethod
    async def project_id_of(self, stage_id: UUID) -> UUID | None:
        """Проект этапа — запросом только по id, **без** декодирования стадии.

        Нужен гейту доступа: строку этапа с неизвестной стадией нельзя
        прочитать как домен, но решение о доступе принимается по id проекта и
        членству, а дефект выходит наружу только после него (аудит Г12, S-3).
        `None` — этапа нет.
        """


class BacklogItemRepository(ABC):
    """Порт репозитория элементов состава работ (BacklogItem, шаг 5.1)."""

    @abstractmethod
    async def save(self, item: BacklogItem) -> BacklogItem:
        """Создать или обновить элемент (merge по id, M:N — delete + insert)."""

    @abstractmethod
    async def get(self, item_id: UUID) -> BacklogItem | None:
        """Найти элемент по ID."""

    @abstractmethod
    async def list_by_stage(self, release_stage_id: UUID) -> list[BacklogItem]:
        """Элементы этапа, сортировка по order_index."""

    @abstractmethod
    async def premise_ids(self, item_id: UUID) -> list[UUID]:
        """UUID вводных, из которых создан элемент."""


class ExternalIdLinkRepository(ABC):
    """Порт реестра соответствия внутренних объектов и external_id (шаг 5.1)."""

    @abstractmethod
    async def save(self, link: ExternalIdLink) -> ExternalIdLink:
        """Сохранить ссылку идемпотентно.

        Активная пара `(source, external_id)` сверяется с `idempotency_key`
        (`external_id + payload_version`) и `(object_type, object_id)`:

        - полное совпадение — вернуть существующую запись (идемпотентный
          повтор);
        - расхождение (новая версия payload или другой объект) —
          `ExternalIdLinkConflictError`: нужна явная деактивация старой
          ссылки (`deactivate`/`supersede`).
        """

    @abstractmethod
    async def deactivate(self, link_id: UUID) -> bool:
        """Снять `is_active` со ссылки (supersede-история: строка остаётся).

        Returns:
            `True` — строка найдена и деактивирована, `False` — строки нет.
        """

    @abstractmethod
    async def supersede(self, link: ExternalIdLink) -> ExternalIdLink:
        """Явно заменить активную ссылку новой: деактивировать старую + save."""

    @abstractmethod
    async def get_or_none(
        self,
        source: ExternalIdSource,
        external_id: str,
    ) -> ExternalIdLink | None:
        """Активная ссылка по паре `(source, external_id)` или None."""

    @abstractmethod
    async def list_by_object(
        self,
        object_type: ExternalIdObjectType,
        object_id: UUID,
    ) -> list[ExternalIdLink]:
        """Ссылки объекта, сортировка по created_at DESC."""

    @abstractmethod
    async def list_active_by_objects(
        self,
        object_type: ExternalIdObjectType,
        object_ids: list[UUID],
    ) -> list[ExternalIdLink]:
        """Активные ссылки батчем по списку объектов (без N+1).

        Пустой список ID → пустой результат без запроса в БД.
        """


class SpineCallLogRepository(ABC):
    """Порт журнала вызовов спайна (SpineCallLog, шаг 5.1)."""

    @abstractmethod
    async def save(self, entry: SpineCallLog) -> SpineCallLog:
        """Записать вызов спайна (merge по id)."""

    @abstractmethod
    async def list_recent(
        self,
        limit: int = 50,
        *,
        contract: SpineContract | None = None,
        external_id: str | None = None,
    ) -> list[SpineCallLog]:
        """Последние записи журнала, сортировка по created_at DESC.

        `external_id` фильтрует по JSONB-вхождению в `external_ids`.
        """

    @abstractmethod
    async def last_ok(
        self,
        contract: SpineContract,
        external_id: str,
    ) -> SpineCallLog | None:
        """Последняя успешная запись контракта с данным external_id."""


class SpineAssignmentRepository(ABC):
    """Порт замороженных фактов заданий сверху (Г11, §3.7).

    Запись — единственное место, где живёт момент решения (`assigned_at`) и
    тело задания: без неё повтор после недоставленного ответа приносил бы в
    СОД другой `payload_hash` при том же `external_id` и читался бы человеком
    как расхождение (аудит Г11, B1).
    """

    @abstractmethod
    async def get(self, external_id: str) -> AssignmentFact | None:
        """Факт задания по `external_id` либо `None`, если задания не было."""

    @abstractmethod
    async def save(self, fact: AssignmentFact) -> AssignmentFact:
        """Создать или обновить факт задания (merge по `external_id`)."""


class ReleaseStageMilestoneRepository(ABC):
    """Порт репозитория вех этапа (шаг 5.2, закрывает пробел 5.1)."""

    @abstractmethod
    async def save(self, milestone: ReleaseStageMilestone) -> ReleaseStageMilestone:
        """Создать или обновить веху (merge по id)."""

    @abstractmethod
    async def get(self, milestone_id: UUID) -> ReleaseStageMilestone | None:
        """Найти веху по ID."""

    @abstractmethod
    async def list_by_stage(
        self, release_stage_id: UUID
    ) -> list[ReleaseStageMilestone]:
        """Вехи этапа, сортировка по planned_date, created_at."""


class ManagementDecisionRepository(ABC):
    """Порт репозитория решений со следом (шаг 5.2)."""

    @abstractmethod
    async def save(self, decision: ManagementDecision) -> ManagementDecision:
        """Создать или обновить решение (merge по id)."""

    @abstractmethod
    async def get(self, decision_id: UUID) -> ManagementDecision | None:
        """Найти решение по ID."""

    @abstractmethod
    async def get_for_update(
        self, decision_id: UUID
    ) -> ManagementDecision | None:
        """Найти решение по ID с блокировкой строки (SELECT ... FOR UPDATE).

        Блокировка держится до конца транзакции сессии. Нужна для
        сериализации переходов/создания версий плана (G-B08: гонка send).
        """

    @abstractmethod
    async def list_by_project(self, project_id: UUID) -> list[ManagementDecision]:
        """Решения проекта, сортировка по created_at DESC."""

    @abstractmethod
    async def list_by_stage(
        self, release_stage_id: UUID
    ) -> list[ManagementDecision]:
        """Решения этапа, сортировка по created_at DESC."""

    @abstractmethod
    async def list_by_status(
        self, status: ManagementDecisionStatus
    ) -> list[ManagementDecision]:
        """Решения в статусе."""


class ImplementationPlanRepository(ABC):
    """Порт репозитория реализационных планов (шаг 5.2)."""

    @abstractmethod
    async def save(self, plan: ImplementationPlan) -> ImplementationPlan:
        """Создать или обновить план (merge по id, items — delete+insert)."""

    @abstractmethod
    async def get(self, plan_id: UUID) -> ImplementationPlan | None:
        """Найти план по ID (со строками)."""

    @abstractmethod
    async def get_for_update(
        self, plan_id: UUID
    ) -> ImplementationPlan | None:
        """Найти план по ID с блокировкой строки (SELECT ... FOR UPDATE).

        Блокировка держится до конца транзакции сессии. Все изменяющие
        операции плана и его строк сначала берут блокировку решения
        (`ManagementDecisionRepository.get_for_update`), затем — строки
        плана; порядок «решение → план» един для всех, дедлока нет.
        """

    @abstractmethod
    async def list_by_decision(
        self, decision_id: UUID
    ) -> list[ImplementationPlan]:
        """Планы решения, сортировка по version DESC."""

    @abstractmethod
    async def active_for_decision(
        self, decision_id: UUID
    ) -> ImplementationPlan | None:
        """Активный план: последняя версия в статусе draft/ready/sent."""

    @abstractmethod
    async def save_item(self, item: ImplementationPlanItem) -> ImplementationPlanItem:
        """Создать или обновить строку плана (merge по id)."""

    @abstractmethod
    async def list_items(self, plan_id: UUID) -> list[ImplementationPlanItem]:
        """Строки плана, сортировка по order_index, created_at."""

    @abstractmethod
    async def get_item(self, item_id: UUID) -> ImplementationPlanItem | None:
        """Строка плана по ID (G-B08: правка/удаление адресуются по id)."""

    @abstractmethod
    async def get_item_for_update(
        self, item_id: UUID
    ) -> ImplementationPlanItem | None:
        """Строка плана по ID с блокировкой и перечитыванием из БД.

        Нужна после ожидания блокировки решения: строка могла быть уже
        загружена в identity map до неё и без перечитывания дала бы
        устаревшие значения (потеря изменений параллельного запроса).
        """

    @abstractmethod
    async def delete_item(self, item_id: UUID) -> None:
        """Удалить одну строку плана (G-B08, пока план редактируется)."""

    @abstractmethod
    async def delete_items(self, plan_id: UUID) -> None:
        """Удалить строки плана (перед пересборкой)."""


class SpineOutboxRepository(ABC):
    """Порт очереди недоставленного (шаг 5.2)."""

    @abstractmethod
    async def add(self, entry: SpineOutboxEntry) -> SpineOutboxEntry:
        """Идемпотентно поставить строку по `call_key` (см. семантику §1.5)."""

    @abstractmethod
    async def get_by_call_key(self, call_key: str) -> SpineOutboxEntry | None:
        """Строка очереди по ключу вызова."""

    @abstractmethod
    async def claim_due(self, limit: int = 10) -> list[SpineOutboxEntry]:
        """Взять до `limit` готовых строк (pending, next_attempt_at <= now)."""

    @abstractmethod
    async def mark_sent(self, outbox_id: UUID) -> None:
        """Пометить строку доставленной."""

    @abstractmethod
    async def mark_failed(
        self,
        outbox_id: UUID,
        *,
        error: str,
        http_status: int | None,
        next_attempt_at,
        dead: bool,
    ) -> None:
        """Учесть неудачный разбор: attempts++, backoff или dead."""

    @abstractmethod
    async def supersede_pending(
        self,
        contract: SpineContract,
        external_ids: list[str],
        keep_call_key: str,
        *,
        mode: str,
        decision_id: UUID | None,
    ) -> int:
        """Погасить устаревшие pending/in_flight того же режима/решения."""

    @abstractmethod
    async def reset_dead(self, call_key: str) -> bool:
        """Оживить `dead`-строку: pending, attempts=0."""

    @abstractmethod
    async def count_by_status(self) -> dict[str, int]:
        """Счётчики строк по статусам (health)."""


# ---------- Шаг 5.3: приём К3/К4/К5 (pull) ----------


class StageProgressRepository(ABC):
    """Порт снимков фактов К3/К4 (append-only, шаг 5.3)."""

    @abstractmethod
    async def add_if_absent(self, entry: StageProgress) -> bool:
        """Вставить снимок; `False` — такой ключ идемпотентности уже есть.

        Адаптер — `INSERT … ON CONFLICT DO NOTHING` по
        `uq_stage_progress_idempotency`; БД-уникальность — последний рубеж
        идемпотентности (в т.ч. при гонке).
        """

    @abstractmethod
    async def list_by_stage(
        self,
        release_stage_id: UUID,
        *,
        contract: SpineContract | None = None,
    ) -> list[StageProgress]:
        """Снимки этапа, сортировка по received_at, created_at."""

    @abstractmethod
    async def latest_version(
        self,
        release_stage_id: UUID,
        contract: SpineContract,
        external_id: str,
    ) -> str | None:
        """`payload_version` последнего снимка позиции (для правил версий)."""

    @abstractmethod
    async def exists(
        self,
        contract: SpineContract,
        source: ExternalIdSource,
        external_id: str,
        payload_version: str,
    ) -> bool:
        """Есть ли уже снимок с этим ключом идемпотентности."""


class PresentationOutcomeRepository(ABC):
    """Порт протоколов предъявления К5 (append-only, шаг 5.3)."""

    @abstractmethod
    async def add_if_absent(self, entry: PresentationOutcome) -> bool:
        """Вставить протокол; `False` — ключ идемпотентности уже есть."""

    @abstractmethod
    async def list_by_stage(
        self, release_stage_id: UUID
    ) -> list[PresentationOutcome]:
        """Протоколы этапа, сортировка по presented_at, received_at."""

    @abstractmethod
    async def exists(
        self,
        source: ExternalIdSource,
        external_id: str,
        payload_version: str,
    ) -> bool:
        """Есть ли уже протокол с этим ключом идемпотентности."""

    @abstractmethod
    async def latest_version(
        self,
        release_stage_id: UUID,
        external_id: str,
    ) -> str | None:
        """Последняя принятая версия payload протокола (правила §2.1)."""

    @abstractmethod
    async def set_remark_actions(
        self,
        outcome_id: UUID,
        actions: list[dict],
    ) -> None:
        """Записать учёт `remark_actions` (не факты) после материализации.

        Вызывается в той же транзакции, что и `add_if_absent`: факты
        (`remarks`/`raw`) не редактируются, меняется только бухгалтерия
        созданных Task/Decision.
        """


class BacklogItemRfiLinkRepository(ABC):
    """Порт SLA-зависимостей «элемент состава ↔ RFI» (шаг 5.3)."""

    @abstractmethod
    async def save(self, link: BacklogItemRfiLink) -> BacklogItemRfiLink:
        """Создать или обновить связь (merge по id)."""

    @abstractmethod
    async def get(self, link_id: UUID) -> BacklogItemRfiLink | None:
        """Связь по ID."""

    @abstractmethod
    async def list_by_stage(
        self, release_stage_id: UUID
    ) -> list[BacklogItemRfiLink]:
        """Связи этапа (через `backlog_items.release_stage_id`)."""

    @abstractmethod
    async def get_by_pair(
        self, backlog_item_id: UUID, rfi_task_id: UUID
    ) -> BacklogItemRfiLink | None:
        """Связь по паре (идемпотентность привязки)."""


class SectionExecutorPlanRepository(ABC):
    """Порт решений руководителей разделов (`section_executor_plans`).

    Решение адресуется **парой** «этап договора + раздел»: объём и срок заданы
    этапом, а раздел — единица ответственности руководителя. История решений —
    append-only (`section_executor_plan_history`), править её нельзя.
    """

    @abstractmethod
    async def get(
        self,
        release_stage_id: UUID,
        project_section_id: UUID,
    ) -> SectionExecutorPlan | None:
        """Решение по паре «этап + раздел» (`None` — решения ещё нет)."""

    @abstractmethod
    async def list_by_stage(
        self, release_stage_id: UUID
    ) -> list[SectionExecutorPlan]:
        """Все решения этапа (по коду раздела)."""

    @abstractmethod
    async def save(self, plan: SectionExecutorPlan) -> SectionExecutorPlan:
        """Создать или обновить решение (`merge` по id).

        Идемпотентность пары «этап + раздел» держит БД
        (`uq_section_executor_plans_stage_section`): вызывающий слой обязан
        сначала прочитать существующее решение (`get`), иначе вставка второй
        строки упрётся в уникальность.
        """

    @abstractmethod
    async def add_history(self, entry: SectionExecutorPlanHistory) -> None:
        """Дописать строку истории решения (append-only)."""

    @abstractmethod
    async def list_history(
        self, plan_id: UUID
    ) -> list[SectionExecutorPlanHistory]:
        """История решения в порядке `changed_at` (от старого к новому)."""
