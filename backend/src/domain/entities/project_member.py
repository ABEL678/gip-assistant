"""Доменная сущность ProjectMember (членство пользователя в проекте)."""

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID, uuid4

from backend.src.domain.value_objects.enums import ProjectMemberRole


class ProjectMemberNotFoundError(Exception):
    """Членство в проекте не найдено (роуты отображают в 404)."""


class ProjectMemberSectionConflictError(Exception):
    """Раздел нельзя закрепить за участником (доменное правило, не ошибка БД).

    Возникает, когда раздел принадлежит **другому** проекту (подзадача R1.4,
    план §2.2): составной FK в БД такую связь тоже отверг бы
    (`IntegrityError`), но вызывающий слой должен получить 409 с понятной
    причиной, а не 500.
    """


class ProjectMemberDeniedError(Exception):
    """Актору не разрешено управлять составом проекта (роуты отображают 403).

    Право проверяется в домене (`ProjectMemberService._ensure_can_manage`), а
    не только ролевым гейтом API: `Operation.MEMBERS` в матрице даёт операцию
    роли `GIP` **в любом** проекте, где он участник, поэтому без доменного
    правила ГИП одного проекта мог бы менять состав другого, где он всего
    лишь наблюдатель.
    """


class ProjectMemberUserNotFoundError(Exception):
    """Пользователя с таким email нет (роуты отображают 404).

    Добавление участника адресуется email-ом **существующего** пользователя:
    учётки создаёт API пользователей (`POST /api/users`, шаг R2.7), а не
    управление составом проекта.
    """


class ProjectMemberInactiveError(Exception):
    """Пользователь деактивирован (`users.is_active = false`) — 409.

    Деактивированной учётке членство не выдаётся: вход ей закрыт
    (`auth_service`, `dependencies`), поэтому строка была бы мёртвой.
    """


class ProjectMemberOrganizationMismatchError(Exception):
    """Целевой пользователь — другой организации или без организации (409).

    G-B07: доступ к проекту даёт только совпадение организации (NULL с любой
    стороны — отказ), поэтому членство пользователя чужой/без организации
    оставляло бы несогласованную строку. Проверка — до записи членства.
    """


class ProjectMemberConflictError(Exception):
    """Конфликт состава проекта (роуты отображают 409).

    Правила: у проекта один `gip` (частичный `uq_project_members_one_gip`);
    владелец проекта обязан оставаться `gip` (правило П-1 иначе развалится —
    владелец без `gip`-членства не сможет управлять проектом); понизить или
    снять единственного `gip` нельзя — это делается сменой владельца
    (`ProjectService.change_owner`).
    """


@dataclass
class ProjectMember:
    """Членство пользователя в проекте.

    Параллельно с `projects.owner_user_id` (deprecated, решение D2): владелец
    проекта пишется и в колонку, и строкой членства `role_in_project='gip'`.
    """

    project_id: UUID
    user_id: UUID
    role_in_project: ProjectMemberRole = ProjectMemberRole.OBSERVER
    id: UUID = field(default_factory=uuid4)
    created_at: datetime | None = None
    updated_at: datetime | None = None
