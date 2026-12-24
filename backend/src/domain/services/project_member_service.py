"""ProjectMemberService — состав проекта и дисциплины участника (R1.4, R2.5).

Две группы правил.

**Состав проекта (шаг R2.5).** До этого шага членство нельзя было выдать
через API: маршрутов управления составом не было, `ProjectMemberServiceDep`
не использовался ни одним роутером, а единственным способом оставался
`bootstrap_admin --assign-legacy-projects`, отдававший все бесхозные проекты
одному человеку (аудит `audit_gip_membership_isolation.md`, F-1). Здесь —
`add_member` (по email существующего пользователя), `change_role`,
`remove_member` и `list_members`; HTTP-перевод — `routes/project_members.py`.

Право проверяется **внутри домена** (`_ensure_can_manage`), а не только
матрицей `Operation.MEMBERS`: матрица даёт `GIP` операцию без привязки к
проекту, поэтому ГИП проекта A, состоящий наблюдателем в проекте B, прошёл бы
ролевой гейт. Правило: `ADMIN` — везде; `gip` проекта — в своём проекте;
`ORG_HEAD` — в проектах своей организации; `GROUP_LEAD`/`OBSERVER` — нигде.
Владелец проекта проходит как `gip` (правило П-1 даёт ему это членство).

Инварианты состава: `gip` у проекта один (частичный
`uq_project_members_one_gip`); владелец проекта остаётся `gip`, а понизить или
снять `gip` можно только сменой владельца (`ProjectService.change_owner`) —
иначе проект остаётся без ГИПа и без единственного, кто вправе менять состав.

**Дисциплины участника (подзадача R1.4).** Владелец требует привязку
`GROUP_LEAD` к разделам проекта (план `_analysis/plan_roles_v3.md`, §1.2 и
§2.2): связь хранится join-таблицей `project_member_sections`, потому что
массив кодов в `project_members` не даёт ни FK, ни гарантии «раздел и
участник — из одного проекта».

Правила сервиса:

- **Членство только своего проекта** (аудит безопасности F-2). Каждый метод
  принимает `project_id` и грузит членство парой `(member_id, project_id)`
  (`get_by_id_and_project`), а не по одному суррогатному id. Без этого мутация
  адресовалась бы «второму идентификатору»: гвард `enforce_ownership` проверяет
  `project_id` из пути, а сервис менял бы объект из другого проекта — тот же
  класс дефекта, что закрытый IDOR B1. Несовпадение проекта — 404
  (`ProjectMemberNotFoundError`), а не 403: чужое существование не раскрываем.
- **Раздел только своего проекта.** Попытка выдать участнику раздел чужого
  проекта — `ProjectMemberSectionConflictError` (409), а не `IntegrityError`
  из недр БД. Проверка доменная: составной FK в БД остаётся вторым рубежом.
- **Идемпотентная выдача.** Повторная выдача той же дисциплины не создаёт
  дубль и не поднимает ошибку (порт отвечает `False` — «уже было»).
- **`group_lead` без дисциплин допустим, но виден.** Сервис возвращает
  предупреждения (`warnings`), а не отказ: руководитель группы может получить
  разделы позже, а «молчаливая» выдача прав без дисциплин — источник
  необъяснимых отказов доступа. `gip`/`observer` предупреждений не получают:
  у них права на проект, а не на дисциплину.

Домен без I/O: всё через порты `ProjectRepository`, `ProjectMemberRepository`,
`ProjectSectionRepository`, `ProjectMemberSectionRepository`,
`UserRepository`.
"""

from __future__ import annotations

from uuid import UUID

from backend.src.domain.entities.project import Project, ProjectNotFoundError
from backend.src.domain.entities.project_member import (
    ProjectMember,
    ProjectMemberConflictError,
    ProjectMemberDeniedError,
    ProjectMemberInactiveError,
    ProjectMemberNotFoundError,
    ProjectMemberOrganizationMismatchError,
    ProjectMemberSectionConflictError,
    ProjectMemberUserNotFoundError,
)
from backend.src.domain.entities.project_section import (
    ProjectSection,
    ProjectSectionNotFoundError,
)
from backend.src.domain.entities.user import User
from backend.src.domain.ports.repositories import (
    ProjectMemberRepository,
    ProjectMemberSectionRepository,
    ProjectRepository,
    ProjectSectionRepository,
    UserRepository,
)
from backend.src.domain.services.project_access import same_organization
from backend.src.domain.value_objects.enums import ProjectMemberRole, UserRole

#: Предупреждение: руководитель группы не закреплён ни за одним разделом.
GROUP_LEAD_WITHOUT_SECTIONS_WARNING: str = (
    "руководитель группы не закреплён ни за одним разделом проекта: "
    "доступ к работам по дисциплинам не выдан"
)


class ProjectMemberService:
    """Состав проекта и дисциплины участника проекта (R2.5, R1.4)."""

    def __init__(
        self,
        member_repo: ProjectMemberRepository,
        section_repo: ProjectSectionRepository,
        member_section_repo: ProjectMemberSectionRepository,
        project_repo: ProjectRepository,
        user_repo: UserRepository,
    ) -> None:
        self._member_repo = member_repo
        self._section_repo = section_repo
        self._member_section_repo = member_section_repo
        self._project_repo = project_repo
        self._user_repo = user_repo

    # ---------- Состав проекта (R2.5) ----------

    async def list_members(
        self,
        project_id: UUID,
        *,
        actor: User,
    ) -> list[ProjectMember]:
        """Участники проекта — чтение по членству (или `ADMIN`).

        Raises:
            ProjectNotFoundError: проекта нет (404).
            ProjectMemberDeniedError: актор не участник и не администратор
                (403). Через HTTP сюда не попасть — изоляция отдаёт 404
                раньше; проверка держит правило и на прямом вызове сервиса.
        """
        project = await self._require_project(project_id)
        await self._ensure_can_read(project, actor)
        return await self._member_repo.get_by_project(project_id)

    async def add_member(
        self,
        project_id: UUID,
        *,
        email: str,
        role_in_project: ProjectMemberRole,
        actor: User,
    ) -> ProjectMember:
        """Добавить участника по email существующего пользователя.

        Право проверяется **до** поиска пользователя: иначе чужой актор по
        коду ответа узнавал бы, зарегистрирован ли email (тот же приём, что в
        `ProjectService.change_owner` — аудит F-1).

        Повторная выдача того же email идемпотентна (`upsert` по паре
        «проект + пользователь»): роль приводится к переданной, дубля нет.

        Raises:
            ProjectNotFoundError: проекта нет (404).
            ProjectMemberDeniedError: актор не `ADMIN`/`gip` проекта/`ORG_HEAD`
                своей организации (403).
            ProjectMemberUserNotFoundError: пользователя с таким email нет (404).
            ProjectMemberInactiveError: пользователь деактивирован (409).
            ProjectMemberOrganizationMismatchError: пользователь из другой
                организации или без организации (409).
            ProjectMemberConflictError: нарушен инвариант состава (409).
        """
        project = await self._require_project(project_id)
        await self._ensure_can_manage(project, actor)

        user = await self._user_repo.get_by_email(email)
        if user is None:
            raise ProjectMemberUserNotFoundError(
                f"пользователь {email!r} не найден: в проект добавляется "
                "существующая учётка"
            )
        if not user.is_active:
            raise ProjectMemberInactiveError(
                f"пользователь {email!r} деактивирован: членство ему недоступно"
            )
        # G-B07 (MINOR): членство — только пользователю той же организации.
        # NULL у любой стороны — отказ (fail-closed, как в same_organization):
        # строка членства для чужой/без организации была бы несогласованной.
        if not same_organization(project, user.organization_id):
            raise ProjectMemberOrganizationMismatchError(
                f"пользователь {email!r} не из организации проекта {project.id}: "
                "членство выдаётся только пользователю той же организации, "
                "организация пользователя и проекта должна быть задана"
            )

        await self._ensure_role_allowed(project, user.id, role_in_project)
        return await self._member_repo.upsert(
            ProjectMember(
                project_id=project.id,
                user_id=user.id,
                role_in_project=role_in_project,
            )
        )

    async def change_role(
        self,
        project_id: UUID,
        member_id: UUID,
        *,
        role_in_project: ProjectMemberRole,
        actor: User,
    ) -> ProjectMember:
        """Изменить роль участника **этого** проекта.

        Raises:
            ProjectNotFoundError: проекта нет (404).
            ProjectMemberDeniedError: у актора нет права менять состав (403).
            ProjectMemberNotFoundError: членства нет или оно другого проекта
                (404 — существование чужого не раскрываем).
            ProjectMemberConflictError: понижение владельца/`gip` или второй
                `gip` в проекте (409).
        """
        project = await self._require_project(project_id)
        await self._ensure_can_manage(project, actor)
        member = await self._require_member(project_id, member_id)

        await self._ensure_role_allowed(project, member.user_id, role_in_project)
        member.role_in_project = role_in_project
        return await self._member_repo.save(member)

    async def remove_member(
        self,
        project_id: UUID,
        member_id: UUID,
        *,
        actor: User,
    ) -> None:
        """Снять участника с проекта.

        Повторное снятие даёт 404: членства уже нет (`_require_member`), а
        чужой `member_id` — 404 по той же причине (существование не
        раскрывается).

        Владельца и `gip` снять нельзя: проект остался бы без ГИПа, а
        `owner_user_id` ссылался бы на человека без членства (нарушение П-1).
        Передача проекта — `PATCH /api/projects/{project_id}/owner`.

        Raises:
            ProjectNotFoundError: проекта нет (404).
            ProjectMemberDeniedError: у актора нет права менять состав (403).
            ProjectMemberNotFoundError: членства нет или оно другого проекта (404).
            ProjectMemberConflictError: попытка снять владельца/`gip` (409).
        """
        project = await self._require_project(project_id)
        await self._ensure_can_manage(project, actor)
        member = await self._require_member(project_id, member_id)

        if member.user_id == project.owner_user_id:
            raise ProjectMemberConflictError(
                f"участник {member.user_id} — владелец проекта {project.id}: "
                "сначала передайте владение (PATCH /api/projects/{id}/owner)"
            )
        if member.role_in_project is ProjectMemberRole.GIP:
            raise ProjectMemberConflictError(
                f"участник {member.user_id} — ГИП проекта {project.id}: "
                "снять ГИПа можно только сменой владельца"
            )
        await self._member_repo.delete(member.id)

    # ---------- Чтение ----------

    async def list_sections(
        self,
        project_id: UUID,
        member_id: UUID,
    ) -> list[ProjectSection]:
        """Разделы, закреплённые за участником, в порядке `order`.

        Raises:
            ProjectMemberNotFoundError: членства нет или оно в другом проекте.
        """
        await self._require_member(project_id, member_id)
        return await self._member_section_repo.list_sections(member_id)

    async def list_member_ids(
        self,
        project_id: UUID,
        section_id: UUID,
    ) -> list[UUID]:
        """Участники, за которыми закреплён раздел **этого** проекта.

        Raises:
            ProjectSectionNotFoundError: раздела нет или он в другом проекте.
        """
        await self._require_section(project_id, section_id)
        return await self._member_section_repo.list_member_ids(
            project_id, section_id
        )

    async def warnings(
        self,
        project_id: UUID,
        member_id: UUID,
    ) -> list[str]:
        """Предупреждения по участнику (не ошибки: выдача прав не блокируется).

        Сейчас одно правило: `group_lead` без дисциплин. Возвращает список
        строк — его же отдаёт API участников в поле `warnings` (R2.5).
        """
        member = await self._require_member(project_id, member_id)
        if member.role_in_project is not ProjectMemberRole.GROUP_LEAD:
            return []
        count = await self._member_section_repo.count_sections(member_id)
        return [] if count else [GROUP_LEAD_WITHOUT_SECTIONS_WARNING]

    # ---------- Выдача и снятие дисциплин ----------

    async def assign_sections(
        self,
        project_id: UUID,
        member_id: UUID,
        section_ids: list[UUID],
    ) -> list[ProjectSection]:
        """Закрепить за участником разделы (идемпотентно, добавляет недостающие).

        Args:
            project_id: Проект из запроса; членство обязано быть его же (F-2).
            member_id: Членство в проекте.
            section_ids: Разделы; дубликаты в списке безвредны.

        Raises:
            ProjectMemberNotFoundError: членства нет **или** оно принадлежит
                другому проекту (404 — существование чужого не раскрываем).
            ProjectSectionNotFoundError: одного из разделов нет.
            ProjectMemberSectionConflictError: раздел принадлежит другому
                проекту.

        Returns:
            Актуальный список дисциплин участника после операции.
        """
        member = await self._require_member(project_id, member_id)
        for section_id in await self._check_sections(member, section_ids):
            await self._member_section_repo.link(
                project_id=member.project_id,
                member_id=member_id,
                section_id=section_id,
            )
        return await self._member_section_repo.list_sections(member_id)

    async def revoke_section(
        self,
        project_id: UUID,
        member_id: UUID,
        section_id: UUID,
    ) -> None:
        """Снять раздел с участника (идемпотентно).

        Raises:
            ProjectMemberNotFoundError: членства нет или оно в другом проекте.
        """
        await self._require_member(project_id, member_id)
        await self._member_section_repo.unlink(project_id, member_id, section_id)

    async def replace_sections(
        self,
        project_id: UUID,
        member_id: UUID,
        section_ids: list[UUID],
    ) -> list[ProjectSection]:
        """Привести дисциплины участника ровно к переданному набору.

        Нужен правке участника одной операцией (`PATCH /members`, R2.5):
        снимает откреплённые разделы и выдаёт недостающие. Неизменённые связи
        не трогаются — `created_at` (след «когда выдали») сохраняется.

        Raises:
            ProjectMemberNotFoundError: членства нет или оно в другом проекте.
            ProjectSectionNotFoundError: одного из разделов нет.
            ProjectMemberSectionConflictError: раздел другого проекта.
        """
        member = await self._require_member(project_id, member_id)
        wanted = await self._check_sections(member, section_ids)

        current = {
            section.id
            for section in await self._member_section_repo.list_sections(member_id)
        }
        for section_id in current - set(wanted):
            await self._member_section_repo.unlink(
                project_id, member_id, section_id
            )
        for section_id in wanted:
            if section_id not in current:
                await self._member_section_repo.link(
                    project_id=member.project_id,
                    member_id=member_id,
                    section_id=section_id,
                )
        return await self._member_section_repo.list_sections(member_id)

    # ---------- Внутренние проверки ----------

    async def _check_sections(
        self,
        member: ProjectMember,
        section_ids: list[UUID],
    ) -> list[UUID]:
        """Проверить набор разделов целиком до записи; вернуть без дубликатов.

        Raises:
            ProjectSectionNotFoundError: раздела нет.
            ProjectMemberSectionConflictError: раздел другого проекта.
        """
        checked: list[UUID] = []
        for section_id in dict.fromkeys(section_ids):
            section = await self._section_repo.get_by_id(section_id)
            if section is None:
                raise ProjectSectionNotFoundError(f"раздел не найден: {section_id}")
            if section.project_id != member.project_id:
                raise ProjectMemberSectionConflictError(
                    f"раздел {section.code!r} принадлежит другому проекту: "
                    f"участник в проекте {member.project_id}"
                )
            checked.append(section_id)
        return checked

    async def _require_member(
        self,
        project_id: UUID,
        member_id: UUID,
    ) -> ProjectMember:
        """Членство **этого** проекта по id; иначе 404 (аудит F-2).

        Загрузка парой `(member_id, project_id)` — единственный способ, которым
        сервис адресует членство: `get_by_id` вернул бы объект чужого проекта,
        и мутация (дисциплины, роль) прошла бы мимо проверки `project_id`.
        """
        member = await self._member_repo.get_by_id_and_project(
            member_id, project_id
        )
        if member is None:
            raise ProjectMemberNotFoundError(
                f"членство не найдено: {member_id} в проекте {project_id}"
            )
        return member

    async def _require_section(
        self,
        project_id: UUID,
        section_id: UUID,
    ) -> ProjectSection:
        """Раздел **этого** проекта по id; иначе 404 (аудит F-2, F-9)."""
        section = await self._section_repo.get_by_id(section_id)
        if section is None or section.project_id != project_id:
            raise ProjectSectionNotFoundError(
                f"раздел не найден: {section_id} в проекте {project_id}"
            )
        return section

    # ---------- Внутренние проверки состава (R2.5) ----------

    async def _require_project(self, project_id: UUID) -> Project:
        """Проект по id; `ProjectNotFoundError` → 404 (то же тело, что у гварда)."""
        project = await self._project_repo.get_by_id(project_id)
        if project is None:
            raise ProjectNotFoundError(f"проект не найден: {project_id}")
        return project

    def _org_head_covers(self, project: Project, actor: User) -> bool:
        """`ORG_HEAD` в проекте **своей** организации (решение D1, план §2.6).

        Организации реализованы схемой (`projects.organization_id`,
        `users.organization_id`). Сравнение — то же, что у политики доступа
        (`project_access.same_organization`, G-B07: NULL с любой стороны —
        не совпадение). С G-B07 `enforce_ownership` пускает `ORG_HEAD` в
        проекты своей организации и без членства, поэтому правило действует
        и через API, и на прямом вызове сервиса.
        """
        return (
            actor.role == UserRole.ORG_HEAD
            and same_organization(project, actor.organization_id)
        )

    async def _ensure_can_read(self, project: Project, actor: User) -> None:
        """Читать состав может участник проекта и администратор.

        Через HTTP изоляция уже отдала 404 не-участнику; проверка держит
        правило для прямых вызовов сервиса (одна точка правды, П-2).
        """
        if actor.is_administrator():
            return
        membership = await self._member_repo.get_by_project_and_user(
            project.id, actor.id
        )
        if membership is not None or self._org_head_covers(project, actor):
            return
        raise ProjectMemberDeniedError(
            f"пользователь {actor.id} не участник проекта {project.id}"
        )

    async def _ensure_can_manage(self, project: Project, actor: User) -> None:
        """Право менять состав: `ADMIN`, `gip` проекта, `ORG_HEAD` своей орг.

        `GROUP_LEAD` и `OBSERVER` не проходят сознательно, хотя матрица даёт
        `GROUP_LEAD` запись проектных данных: выдача роли в проекте — это
        повышение в правах, и сужать `MEMBERS` до «состав без роли `gip`» —
        следующий шаг (`can()` с областью, R3.2). Владелец проходит как `gip`
        проекта: правило П-1 пишет ему это членство.

        `ProjectOwnerChangeDeniedError`-аналог для состава: отказ 403, а не
        404, потому что к этому моменту актор уже доказал доступ к проекту
        (гвард пропустил его как участника) — скрывать нечего.
        """
        if actor.is_administrator():
            return
        membership = await self._member_repo.get_by_project_and_user(
            project.id, actor.id
        )
        if (
            membership is not None
            and membership.role_in_project is ProjectMemberRole.GIP
        ):
            return
        if self._org_head_covers(project, actor):
            return
        raise ProjectMemberDeniedError(
            f"пользователь {actor.id} не может менять состав проекта "
            f"{project.id}: нужен ADMIN, роль gip проекта или ORG_HEAD "
            "своей организации"
        )

    async def _ensure_role_allowed(
        self,
        project: Project,
        user_id: UUID,
        role_in_project: ProjectMemberRole,
    ) -> None:
        """Проверить роль до записи: один `gip`, владелец остаётся `gip`.

        Проверка доменная и **до** записи: `uq_project_members_one_gip` иначе
        дал бы `IntegrityError` (500) вместо 409, а понижение владельца
        оставило бы проект без ГИПа и нарушило бы П-1 (`owner_user_id` без
        `gip`-членства).

        Raises:
            ProjectMemberConflictError: роль нарушает инвариант состава.
        """
        if role_in_project is ProjectMemberRole.GIP:
            members = await self._member_repo.get_by_project(project.id)
            current_gip = next(
                (
                    member
                    for member in members
                    if member.role_in_project is ProjectMemberRole.GIP
                ),
                None,
            )
            if current_gip is not None and current_gip.user_id != user_id:
                raise ProjectMemberConflictError(
                    f"у проекта {project.id} уже есть ГИП "
                    f"{current_gip.user_id}: передайте владение "
                    "(PATCH /api/projects/{id}/owner), а не меняйте роль"
                )
            return

        if user_id == project.owner_user_id:
            raise ProjectMemberConflictError(
                f"пользователь {user_id} — владелец проекта {project.id}: "
                "он обязан оставаться gip, смена роли — только через "
                "передачу владения"
            )
        member = await self._member_repo.get_by_project_and_user(
            project.id, user_id
        )
        if (
            member is not None
            and member.role_in_project is ProjectMemberRole.GIP
        ):
            raise ProjectMemberConflictError(
                f"пользователь {user_id} — ГИП проекта {project.id}: "
                "понизить его можно только сменой владельца"
            )
