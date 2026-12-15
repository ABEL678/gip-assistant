"""RaciService — назначение и автопредложение RACI-ролей (шаг 1.2 плана методик).

RACI — линза над существующими данными (DOMAIN §2: «система предлагает — ГИП
утверждает»):

* **R** (responsible) — существующий ответственный задачи
  (`tasks.assignee_id`), в `raci_assignments` не пишется (решение Д1);
* **A / C / I** — строки `raci_assignments`; набор ролей объекта заменяется
  целиком (`PUT`), инварианты проверяются доменом
  (`validate_raci_invariants`) до записи;
* автопредложение считается по разделам ПП № 87 × участникам проекта
  (`project_members` + `project_member_sections`) и **не сохраняется**:
  сохранить его может только утверждение ГИПа (тот же PUT).

Сервис не знает о HTTP: `RaciTaskNotFoundError` и `RaciInvariantError` — для
границы API (404 / 422).
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from backend.src.domain.entities.raci_assignment import (
    RACI_SECTION_CODE_MAX_LENGTH,
    RaciAssignment,
    RaciInvariantError,
    validate_raci_invariants,
)
from backend.src.domain.entities.task import Task
from backend.src.domain.ports.repositories import (
    ProjectMemberRepository,
    ProjectMemberSectionRepository,
    ProjectSectionRepository,
    RaciAssignmentRepository,
    TaskRepository,
    UserRepository,
)
from backend.src.domain.value_objects.enums import (
    ProjectMemberRole,
    RaciObjectType,
    RaciRole,
)

#: Тип объекта RACI-ролей этого сервиса (задача).
TASK_OBJECT_TYPE: RaciObjectType = RaciObjectType.TASK


class RaciTaskNotFoundError(LookupError):
    """Задача, для которой запрошены роли, не найдена (ответ API — 404)."""


@dataclass(frozen=True)
class RaciRoleSpec:
    """Вход сервиса: одна роль для назначения на задачу.

    Ровно один субъект — `user_id` (человек) или `section_code` (раздел).
    """

    role: RaciRole
    user_id: UUID | None = None
    section_code: str | None = None


@dataclass(frozen=True)
class RaciRoleProposal:
    """Автопредложение роли (не сохранено; утверждает ГИП)."""

    role: RaciRole
    user_id: UUID | None
    section_code: str | None
    reason: str


@dataclass(frozen=True)
class TaskRolesView:
    """Роли задачи: R (assignee), A/C/I и автопредложение."""

    task: Task
    assignments: list[RaciAssignment]
    suggestions: list[RaciRoleProposal]


class RaciService:
    """Назначение RACI-ролей на задачу и автопредложение по разделам."""

    def __init__(
        self,
        raci_repo: RaciAssignmentRepository,
        task_repo: TaskRepository,
        member_repo: ProjectMemberRepository,
        member_section_repo: ProjectMemberSectionRepository,
        section_repo: ProjectSectionRepository,
        user_repo: UserRepository,
    ) -> None:
        self._raci_repo = raci_repo
        self._task_repo = task_repo
        self._member_repo = member_repo
        self._member_section_repo = member_section_repo
        self._section_repo = section_repo
        self._user_repo = user_repo

    # ---------- Чтение ----------

    async def get_task_roles(self, task_id: UUID) -> TaskRolesView:
        """Роли задачи: сохранённые A/C/I + автопредложение (без записи)."""
        task = await self._get_task(task_id)
        assignments = await self._raci_repo.list_for_object(
            TASK_OBJECT_TYPE, task.id
        )
        suggestions = await self._suggest(task)
        return TaskRolesView(
            task=task, assignments=assignments, suggestions=suggestions
        )

    # ---------- Запись ----------

    async def replace_task_roles(
        self,
        task_id: UUID,
        roles: list[RaciRoleSpec],
    ) -> TaskRolesView:
        """Заменить набор ролей задачи целиком (утверждение ГИПа).

        Инварианты (`validate_raci_invariants`): ровно один `accountable` на
        задачу, у роли ровно один субъект (`user_id` xor `section_code`),
        роли не дублируются. Дополнительно проверяется существование
        субъекта: пользователь — в `users`, код раздела — в разделах проекта.
        Замена атомарна: старые роли задачи удаляются в той же транзакции.

        Raises:
            RaciTaskNotFoundError: задача не найдена.
            RaciInvariantError: нарушен инвариант или субъект роли неизвестен.
        """
        task = await self._get_task(task_id)
        assignments = [
            RaciAssignment(
                project_id=task.project_id,
                object_type=TASK_OBJECT_TYPE,
                object_id=task.id,
                role=spec.role,
                user_id=spec.user_id,
                section_code=self._normalize_section(spec.section_code),
            )
            for spec in roles
        ]
        validate_raci_invariants(assignments)
        await self._ensure_subjects(task.project_id, assignments)

        saved = await self._raci_repo.replace_for_object(
            TASK_OBJECT_TYPE, task.id, assignments
        )
        suggestions = await self._suggest(task)
        return TaskRolesView(
            task=task, assignments=saved, suggestions=suggestions
        )

    # ---------- Внутренние проверки ----------

    @staticmethod
    def _normalize_section(section_code: str | None) -> str | None:
        if section_code is None:
            return None
        code = section_code.strip()
        if len(code) > RACI_SECTION_CODE_MAX_LENGTH:
            raise RaciInvariantError(
                f"код раздела длиннее {RACI_SECTION_CODE_MAX_LENGTH} символов"
            )
        return code or None

    async def _ensure_subjects(
        self,
        project_id: UUID,
        assignments: list[RaciAssignment],
    ) -> None:
        """Субъект роли существует: пользователь — в users, раздел — в проекте."""
        allowed_codes: list[str] | None = None
        for item in assignments:
            if item.user_id is not None:
                user = await self._user_repo.get_by_id(item.user_id)
                if user is None:
                    raise RaciInvariantError(
                        f"пользователь не найден: {item.user_id}"
                    )
            elif item.section_code is not None:
                if allowed_codes is None:
                    allowed_codes = await self._section_repo.list_codes(
                        project_id
                    )
                if item.section_code not in allowed_codes:
                    raise RaciInvariantError(
                        f"неизвестный код раздела проекта: {item.section_code!r}"
                    )

    async def _get_task(self, task_id: UUID) -> Task:
        task = await self._task_repo.get_by_id(task_id)
        if task is None:
            raise RaciTaskNotFoundError(f"задача не найдена: {task_id}")
        return task

    # ---------- Автопредложение ----------

    async def _suggest(self, task: Task) -> list[RaciRoleProposal]:
        """Автопредложение ролей: разделы ПП № 87 × участники проекта.

        Правила (только по данным проекта, без домыслов DOMAIN §4.4.1):

        * **A** — участник проекта с разделом-получателем
          (`task.to_section_code`); если такого нет — ГИП проекта;
        * **C** — участники проекта с разделом-источником
          (`task.section_code`), кроме уже назначенного A;
        * **I** — ГИП проекта, если он ещё не A и не C.

        Предложение **не сохраняется**: его утверждает ГИП через PUT ролей.
        """
        members = await self._member_repo.get_by_project(task.project_id)
        if not members:
            return []

        member_codes: dict[UUID, set[str]] = {}
        for member in members:
            sections = await self._member_section_repo.list_sections(member.id)
            member_codes[member.id] = {section.code for section in sections}

        ordered = sorted(members, key=lambda m: (str(m.user_id), str(m.id)))
        target = (task.to_section_code or "").strip()
        source = (task.section_code or "").strip()

        proposals: list[RaciRoleProposal] = []
        accountable_user: UUID | None = None

        if target:
            for member in ordered:
                if target in member_codes[member.id]:
                    accountable_user = member.user_id
                    proposals.append(
                        RaciRoleProposal(
                            role=RaciRole.ACCOUNTABLE,
                            user_id=member.user_id,
                            section_code=target,
                            reason=(
                                f"участник проекта ведёт раздел-получатель {target}"
                            ),
                        )
                    )
                    break

        if accountable_user is None:
            gip = self._find_gip(ordered)
            if gip is not None:
                accountable_user = gip.user_id
                proposals.append(
                    RaciRoleProposal(
                        role=RaciRole.ACCOUNTABLE,
                        user_id=gip.user_id,
                        section_code=None,
                        reason="ГИП проекта — ответственный по умолчанию",
                    )
                )

        consulted: set[UUID] = set()
        if source:
            for member in ordered:
                if member.user_id == accountable_user:
                    continue
                if source in member_codes[member.id]:
                    consulted.add(member.user_id)
                    proposals.append(
                        RaciRoleProposal(
                            role=RaciRole.CONSULTED,
                            user_id=member.user_id,
                            section_code=source,
                            reason=f"участник проекта ведёт раздел-источник {source}",
                        )
                    )

        gip = self._find_gip(ordered)
        if (
            gip is not None
            and gip.user_id != accountable_user
            and gip.user_id not in consulted
        ):
            proposals.append(
                RaciRoleProposal(
                    role=RaciRole.INFORMED,
                    user_id=gip.user_id,
                    section_code=None,
                    reason="ГИП проекта информируется о ходе задачи",
                )
            )

        return proposals

    @staticmethod
    def _find_gip(members):
        for member in members:
            if member.role_in_project == ProjectMemberRole.GIP:
                return member
        return None
