"""ProjectService — создание проекта и смена владельца (правило П-1).

Проблема, которую закрывает сервис (аудит R1.1–R1.3, находка M-1 «двойная
запись владельца»): `projects.owner_user_id` и членство в `project_members`
живут раздельно. Backfill M2 (`b8c9d0e1f2a3`) был разовым, поэтому проект,
созданный после него, получал только колонку. После R3.1, где изоляция
переедет с владельца на членство (правило П-3 «нет членства — нет доступа»),
такой проект стал бы недоступен даже собственному владельцу.

Правило П-1 пакета («двойная запись»): **пока `owner_user_id` не удалён,
любой путь создания или смены владельца пишет и колонку, и строку
`project_members(role_in_project='gip')`**. Оба запроса идут в одной
транзакции сессии запроса: `commit` делает `get_db_session` в
`adapters/api/dependencies.py`, а не сервис (правило репозитория). Поэтому
«членство не создалось» = «проект не создан»: исключение откатит и INSERT
проекта, и вставку членства.

Инвариант вместо разового backfill: у любого проекта с непустым
`owner_user_id` есть членство **этого же** пользователя с
`role_in_project='gip'`. Проверка — `tests/test_project_members.py`
(`test_owner_membership_invariant_holds`).

Смена владельца и частичный `uq_project_members_one_gip` («один ГИП на
проект»): прежнее членство `gip` **понижается до `observer`**, а не удаляется.
Обоснование — в `docs/context/ARCHITECTURE.md` §*Правила домена*: членство —
это факт участия в проекте; удаление строки молча выкинуло бы человека из
проекта после R3.1 (fail-closed), тогда как понижение сохраняет чтение и
оставляет след того, что человек в проекте был. Понижение выполняется
**до** выдачи `gip` новому владельцу, иначе частичный UNIQUE отвергнет вставку.

Домен без I/O: всё через порты `ProjectRepository` и `ProjectMemberRepository`.
"""

from __future__ import annotations

from uuid import UUID

from backend.src.domain.entities.project import Project, ProjectNotFoundError
from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.ports.repositories import (
    ProjectMemberRepository,
    ProjectRepository,
)
from backend.src.domain.value_objects.enums import (
    DataSecurityLevel,
    ProjectMemberRole,
    StageType,
)


class ProjectService:
    """Создание проекта и смена владельца с двойной записью владельца (П-1)."""

    def __init__(
        self,
        project_repo: ProjectRepository,
        member_repo: ProjectMemberRepository,
    ) -> None:
        self._project_repo = project_repo
        self._member_repo = member_repo

    # ---------- Создание ----------

    async def create_project(
        self,
        *,
        name: str,
        code: str,
        stage: StageType = StageType.PD,
        client: str | None = None,
        contract_number: str | None = None,
        data_security_level: DataSecurityLevel = DataSecurityLevel.GREEN,
        owner_user_id: UUID | None = None,
        organization_id: UUID | None = None,
    ) -> Project:
        """Создать проект и членство владельца `gip` в одной транзакции.

        Args:
            name: Название проекта (непустое).
            code: Код проекта (непустой).
            stage: Стадия проекта (влияет на пресет разделов, R1.5).
            client: Заказчик.
            contract_number: Номер договора.
            data_security_level: Уровень защиты данных.
            owner_user_id: Владелец; `None` — легаси-путь без владельца
                (у таких проектов членства нет — это нормально, П-1 их не
                касается).
            organization_id: Организация-заказчик (R1.2).

        Raises:
            ValueError: пустые `name` или `code`.

        Returns:
            Сохранённый проект. Членство владельца уже создано (или владельца
            нет), дубля при повторной обработке не будет (`upsert`).
        """
        cleaned_name = (name or "").strip()
        cleaned_code = (code or "").strip()
        if not cleaned_name:
            raise ValueError("название проекта не может быть пустым")
        if not cleaned_code:
            raise ValueError("код проекта не может быть пустым")

        project = Project(
            name=cleaned_name,
            code=cleaned_code,
            stage=stage,
            client=client,
            contract_number=contract_number,
            data_security_level=data_security_level,
            owner_user_id=owner_user_id,
            organization_id=organization_id,
        )
        saved = await self._project_repo.save(project)
        await self._write_owner_membership(saved)
        return saved

    # ---------- Смена владельца ----------

    async def change_owner(
        self,
        project_id: UUID,
        new_owner_id: UUID | None,
    ) -> Project:
        """Сменить владельца проекта, сохранив инвариант П-1.

        Порядок операций продиктован частичным `uq_project_members_one_gip`
        («один `gip` на проект»): сначала понижается прежнее `gip`-членство,
        затем пишется `owner_user_id`, затем выдаётся `gip` новому владельцу.
        Повторный вызов с тем же владельцем идемпотентен.

        Args:
            project_id: Проект.
            new_owner_id: Новый владелец; `None` — снять владельца (членство
                прежнего понижается до `observer`).

        Raises:
            ProjectNotFoundError: проекта нет.

        Returns:
            Сохранённый проект с новым `owner_user_id`.
        """
        project = await self._project_repo.get_by_id(project_id)
        if project is None:
            raise ProjectNotFoundError(f"проект не найден: {project_id}")

        previous_owner_id = project.owner_user_id
        if previous_owner_id == new_owner_id:
            # Идемпотентный повтор: состояние уже целевое, но инвариант
            # восстанавливаем (бэкфилл на данных, где членство потерялось).
            await self._write_owner_membership(project)
            return project

        if previous_owner_id is not None:
            await self._demote_gip(project_id, previous_owner_id)

        project.owner_user_id = new_owner_id
        saved = await self._project_repo.save(project)
        await self._write_owner_membership(saved)
        return saved

    # ---------- Внутренние операции ----------

    async def _write_owner_membership(self, project: Project) -> None:
        """Идемпотентно записать членство владельца `gip` (правило П-1)."""
        if project.owner_user_id is None:
            return
        await self._member_repo.upsert(
            ProjectMember(
                project_id=project.id,
                user_id=project.owner_user_id,
                role_in_project=ProjectMemberRole.GIP,
            )
        )

    async def _demote_gip(self, project_id: UUID, user_id: UUID) -> None:
        """Понизить прежнее `gip`-членство до `observer` (перед сменой владельца).

        Понижается только `gip`: роль `group_lead`/`observer` прежнего
        владельца — не следствие владения проектом, её не трогаем.
        """
        member = await self._member_repo.get_by_project_and_user(
            project_id, user_id
        )
        if member is None or member.role_in_project is not ProjectMemberRole.GIP:
            return
        member.role_in_project = ProjectMemberRole.OBSERVER
        await self._member_repo.save(member)
