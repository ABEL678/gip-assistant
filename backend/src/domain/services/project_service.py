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

**Смена владельца — привилегированная операция** (аудит безопасности F-1).
`change_owner` принимает актора и проверяет право менять состав проекта
**внутри домена**, а не оставляет это гварду `enforce_ownership`: до R3.1
гвард owner-only, и его достаточно, но в день перевода изоляции на членство
(правило П-3) участник проекта — включая `observer` — иначе сменил бы
владельца на себя. Правило (матрица плана `plan_roles_v3.md` §3.2, операция
`MEMBERS`; ужесточение для передачи владения — см. `_ensure_can_change_owner`):
`ADMIN` (роль или deprecated-флаг), текущий владелец, участник с ролью `gip`,
а для проекта **без владельца** — глобальная роль `GIP`/`ORG_HEAD`
(легаси-путь `bootstrap_admin --assign-legacy-projects`).

Домен без I/O: всё через порты `ProjectRepository`, `ProjectMemberRepository`
и `UserRepository`.
"""

from __future__ import annotations

from uuid import UUID

from backend.src.domain.entities.project import (
    DuplicateProjectCodeError,
    Project,
    ProjectCodeAlreadyExistsError,
    ProjectNotFoundError,
    ProjectOwnerChangeDeniedError,
    ProjectOwnerInactiveError,
    ProjectOwnerNotFoundError,
    ProjectOwnerOrganizationMismatchError,
    ProjectOwnerRequiredError,
)
from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.entities.user import User
from backend.src.domain.ports.repositories import (
    ProjectMemberRepository,
    ProjectRepository,
    UserRepository,
)
from backend.src.domain.services.project_access import same_organization
from backend.src.domain.value_objects.enums import (
    DataSecurityLevel,
    ProjectMemberRole,
    StageType,
    UserRole,
)


def _is_admin(actor: User) -> bool:
    """Администратор платформы — роль `ADMIN` (шаг R2.x).

    Легаси-флаг `users.is_admin` больше не читается: все рантайм-проверки
    переведены на роль (`User.is_administrator`), поэтому флаг без роли
    администраторских прав не даёт.
    """
    return actor.is_administrator()


#: Глобальные роли, которым разрешено назначить владельца **безвладельному**
#: проекту (легаси-проекты `owner_user_id IS NULL`, `bootstrap_admin
#: --assign-legacy-projects`). Согласовано с матрицей плана §3.2: `CREATE` (E1)
#: есть у `GIP`/`ORG_HEAD`/`ADMIN`; `GROUP_LEAD`/`OBSERVER` — нет, иначе любой
#: наблюдатель присвоил бы себе бесхозный проект.
_OWNERLESS_PROJECT_CLAIM_ROLES = frozenset({UserRole.GIP, UserRole.ORG_HEAD})


class ProjectService:
    """Создание проекта и смена владельца с двойной записью владельца (П-1)."""

    def __init__(
        self,
        project_repo: ProjectRepository,
        member_repo: ProjectMemberRepository,
        user_repo: UserRepository,
    ) -> None:
        self._project_repo = project_repo
        self._member_repo = member_repo
        self._user_repo = user_repo

    # ---------- Создание ----------

    async def create_project(
        self,
        *,
        name: str,
        code: str,
        stage: StageType = StageType.PD,
        client: str | None = None,
        contract_number: str | None = None,
        data_security_level: DataSecurityLevel | None = None,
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
            data_security_level: Уровень защиты данных; `None` — не задан
                (светофор LLM откажет, fail-closed).
            owner_user_id: Владелец; `None` — легаси-путь без владельца
                (у таких проектов членства нет — это нормально, П-1 их не
                касается).
            organization_id: Организация-заказчик (R1.2).

        Raises:
            ValueError: пустые `name` или `code`.
            ProjectCodeAlreadyExistsError: код уже занят другим проектом.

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
        await self._ensure_code_free(cleaned_code)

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
        new_owner_id: UUID,
        *,
        actor: User,
    ) -> Project:
        """Сменить владельца проекта, сохранив инвариант П-1.

        Порядок операций продиктован частичным `uq_project_members_one_gip`
        («один `gip` на проект»): сначала понижается прежнее `gip`-членство,
        затем пишется `owner_user_id`, затем выдаётся `gip` новому владельцу.
        Повторный вызов с тем же владельцем идемпотентен.

        Args:
            project_id: Проект.
            new_owner_id: Новый владелец. Обязателен: проект без владельца
                запрещён (`ProjectOwnerRequiredError`) — такой проект не имеет
                `gip`-членства и после R3.1 (П-3) стал бы невидим всем, кроме
                администратора, а прежний владелец сохранил бы чтение.
            actor: Кто выполняет операцию. Право проверяется доменным
                правилом `_ensure_can_change_owner` (аудит F-1), а не роутом.

        Raises:
            ProjectNotFoundError: проекта нет.
            ProjectOwnerChangeDeniedError: у актора нет права менять состав
                проекта (403).
            ProjectOwnerRequiredError: `new_owner_id` не передан (409).
            ProjectOwnerNotFoundError: целевого пользователя нет (404).
            ProjectOwnerInactiveError: целевой пользователь деактивирован (409).
            ProjectOwnerOrganizationMismatchError: целевой пользователь из
                другой организации или без организации (409).

        Returns:
            Сохранённый проект с новым `owner_user_id`.
        """
        project = await self._project_repo.get_by_id(project_id)
        if project is None:
            raise ProjectNotFoundError(f"проект не найден: {project_id}")

        # Право проверяется до любых чтений/записей о цели: чужой актор не
        # должен узнать даже, существует ли переданный `new_owner_id`.
        await self._ensure_can_change_owner(project, actor)

        if new_owner_id is None:
            raise ProjectOwnerRequiredError(
                f"проект {project_id} нельзя оставить без владельца: "
                "проект без `gip`-членства недоступен участникам"
            )
        await self._validate_new_owner(project, new_owner_id)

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

    async def _ensure_code_free(self, code: str) -> None:
        """Код проекта свободен — адрес остаётся однозначным (MAJOR-4).

        Код проекта — адрес спайновских pull-маршрутов
        (`/api/spine/projects/{project_code}/…`), и по нему же гвард
        изоляции разрешает периметр. Два проекта с одним кодом сделали бы
        адрес двусмысленным, поэтому создание проекта с занятым кодом
        отвергается явно (`409`), а не создаёт вторую строку с тем же
        адресом. `DuplicateProjectCodeError` из репозитория (старые данные с
        дублями) — тот же отказ: код уже не годится как адрес.

        Последний рубеж — `uq_projects_code` в БД (миграция `a4d5e6f7b8c9`):
        между этой проверкой и `flush` строку может создать параллельный
        запрос, тогда репозиторий поднимает то же исключение из `IntegrityError`.

        Raises:
            ProjectCodeAlreadyExistsError: код занят.
        """
        try:
            existing = await self._project_repo.get_by_code(code)
        except DuplicateProjectCodeError as err:
            raise ProjectCodeAlreadyExistsError(
                f"код проекта {code!r} не уникален в базе: адрес "
                "/api/spine/projects/{project_code}/… двусмыслен, "
                "разведите дубли перед созданием проекта"
            ) from err
        if existing is not None:
            raise ProjectCodeAlreadyExistsError(
                f"код проекта {code!r} уже занят проектом {existing.id}"
            )

    async def _ensure_can_change_owner(self, project: Project, actor: User) -> None:
        """Проверить право актора менять владельца/состав проекта (F-1).

        Правило (матрица плана §3.2, операция `MEMBERS`; `ADMIN` — все
        проекты). Разрешено:

        1. администратор платформы (`ADMIN` или deprecated-флаг);
        2. текущий владелец проекта — он передаёт своё;
        3. участник проекта с ролью `gip` — ГИП проекта;
        4. для проекта **без владельца** — глобальная роль `GIP`/`ORG_HEAD`
           (легаси-путь `bootstrap_admin --assign-legacy-projects`; `CREATE`
           (E1) по матрице у них есть, у `GROUP_LEAD`/`OBSERVER` — нет).

        `GROUP_LEAD` и `OBSERVER` не проходят сознательно, хотя матрица §3.2
        даёт `GROUP_LEAD` операцию `MEMBERS`: смена владельца выдаёт роль `gip`
        (и колонку `owner_user_id`), то есть это повышение в правах. Разрешить
        её роли ниже `gip` — воспроизвести сценарий 1 из аудита F-1
        («участник делает себя владельцем»); сужение `MEMBERS` до «состав без
        владельца» и полноценный `can()` — R3.2.

        Область `ORG_HEAD` по организации здесь не реализуется: проверки прав
        живут в `access.py` и переписываются в R3.1 (F-5), второй источник
        политики только разошёлся бы с первым.

        Raises:
            ProjectOwnerChangeDeniedError: ни одно условие не выполнено.
        """
        if _is_admin(actor):
            return

        if project.owner_user_id is not None and project.owner_user_id == actor.id:
            return

        membership = await self._member_repo.get_by_project_and_user(
            project_id=project.id, user_id=actor.id
        )
        if (
            membership is not None
            and membership.role_in_project is ProjectMemberRole.GIP
        ):
            return

        if (
            project.owner_user_id is None
            and actor.role in _OWNERLESS_PROJECT_CLAIM_ROLES
        ):
            return

        raise ProjectOwnerChangeDeniedError(
            f"пользователь {actor.id} не может менять владельца проекта "
            f"{project.id}: нужен ADMIN, текущий владелец или роль gip проекта"
        )

    async def _validate_new_owner(
        self,
        project: Project,
        new_owner_id: UUID,
    ) -> None:
        """Проверить целевого владельца до записи (F-1, сценарий 2).

        Несуществующий `new_owner_id` раньше доходил до `upsert` и падал
        `IntegrityError` (500) вместо 404; деактивированный пользователь
        сделал бы проект неуправляемым.

        Raises:
            ProjectOwnerNotFoundError: пользователя нет (404).
            ProjectOwnerInactiveError: пользователь деактивирован (409).
            ProjectOwnerOrganizationMismatchError: пользователь из другой
                организации или без организации (409).
        """
        project_id = project.id
        new_owner = await self._user_repo.get_by_id(new_owner_id)
        if new_owner is None:
            raise ProjectOwnerNotFoundError(
                f"пользователь {new_owner_id} не найден: "
                f"владельцем проекта {project_id} может стать только "
                "существующий пользователь"
            )
        if not new_owner.is_active:
            raise ProjectOwnerInactiveError(
                f"пользователь {new_owner_id} деактивирован: "
                f"передача ему проекта {project_id} сделала бы проект "
                "неуправляемым"
            )
        # G-B07 (MINOR): владение — только пользователю той же организации.
        # NULL у любой стороны — отказ (fail-closed, как в same_organization).
        if not same_organization(project, new_owner.organization_id):
            raise ProjectOwnerOrganizationMismatchError(
                f"пользователь {new_owner_id} не из организации проекта "
                f"{project_id}: владение передаётся только пользователю той же "
                "организации, организация пользователя и проекта должна быть "
                "задана"
            )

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
