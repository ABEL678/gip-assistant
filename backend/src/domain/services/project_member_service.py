"""ProjectMemberService — дисциплины участника проекта (подзадача R1.4).

Владелец требует привязку `GROUP_LEAD` к разделам проекта (план
`_analysis/plan_roles_v3.md`, §1.2 и §2.2): связь хранится join-таблицей
`project_member_sections`, потому что массив кодов в `project_members` не даёт
ни FK, ни гарантии «раздел и участник — из одного проекта».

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

Домен без I/O: всё через порты `ProjectMemberRepository`,
`ProjectSectionRepository`, `ProjectMemberSectionRepository`.
"""

from __future__ import annotations

from uuid import UUID

from backend.src.domain.entities.project_member import (
    ProjectMember,
    ProjectMemberNotFoundError,
    ProjectMemberSectionConflictError,
)
from backend.src.domain.entities.project_section import (
    ProjectSection,
    ProjectSectionNotFoundError,
)
from backend.src.domain.ports.repositories import (
    ProjectMemberRepository,
    ProjectMemberSectionRepository,
    ProjectSectionRepository,
)
from backend.src.domain.value_objects.enums import ProjectMemberRole

#: Предупреждение: руководитель группы не закреплён ни за одним разделом.
GROUP_LEAD_WITHOUT_SECTIONS_WARNING: str = (
    "руководитель группы не закреплён ни за одним разделом проекта: "
    "доступ к работам по дисциплинам не выдан"
)


class ProjectMemberService:
    """Сервис дисциплин участника проекта (привязка «участник ↔ раздел»)."""

    def __init__(
        self,
        member_repo: ProjectMemberRepository,
        section_repo: ProjectSectionRepository,
        member_section_repo: ProjectMemberSectionRepository,
    ) -> None:
        self._member_repo = member_repo
        self._section_repo = section_repo
        self._member_section_repo = member_section_repo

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
