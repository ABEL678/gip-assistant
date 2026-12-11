"""Дисциплины участника проекта (R1.4): сервис, идемпотентность, ограничения.

Тесты работают на живой БД (`gip_assistant`, данные тестовые), как
`test_project_sections.py`: каждая строка создаётся с уникальным `uuid` и
удаляется в teardown.

Вторая половина файла — гейт F-2 (аудит безопасности): сервис обязан
адресовать членство парой «id + проект». Членство **другого** проекта и чужой
раздел отвечают 404, и ни одна мутация не должна пройти.
"""

from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, func, select

from backend.src.adapters.db.models.project import Project as ProjectModel
from backend.src.adapters.db.models.project_member import (
    ProjectMember as ProjectMemberModel,
)
from backend.src.adapters.db.models.project_member_section import (
    ProjectMemberSection as ProjectMemberSectionModel,
)
from backend.src.adapters.db.models.project_section import (
    ProjectSection as ProjectSectionModel,
)
from backend.src.adapters.db.models.user import User as UserModel
from backend.src.adapters.db.repositories.project_member_repo import (
    SqlAlchemyProjectMemberRepository,
)
from backend.src.adapters.db.repositories.project_member_section_repo import (
    SqlAlchemyProjectMemberSectionRepository,
)
from backend.src.adapters.db.repositories.project_repo import (
    SqlAlchemyProjectRepository,
)
from backend.src.adapters.db.repositories.project_section_repo import (
    SqlAlchemyProjectSectionRepository,
)
from backend.src.adapters.db.repositories.user_repo import (
    SqlAlchemyUserRepository,
)
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.domain.entities.project_member import (
    ProjectMemberNotFoundError,
    ProjectMemberSectionConflictError,
)
from backend.src.domain.entities.project_section import ProjectSectionNotFoundError
from backend.src.domain.services.project_member_service import (
    GROUP_LEAD_WITHOUT_SECTIONS_WARNING,
    ProjectMemberService,
)
from backend.src.domain.services.project_section_service import ProjectSectionService


def _user() -> UserModel:
    return UserModel(
        name="Участник R1.4",
        email=f"r14-member-section-{uuid4()}@example.com",
        role="GROUP_LEAD",
    )


def _project() -> ProjectModel:
    return ProjectModel(name="Проект R1.4", code=f"R14-{uuid4()}")


@pytest.fixture
async def member_ctx() -> dict[str, UUID]:
    """Проект, чужой проект, участник `group_lead` и два раздела проекта.

    Дополнительно — членство того же пользователя в **другом** проекте
    (`foreign_member_id`): оно нужно гейту F-2, где мутация адресуется
    `member_id` из чужого проекта.
    """
    async with AsyncSessionLocal() as session:
        project, other_project, user = _project(), _project(), _user()
        session.add_all([project, other_project, user])
        await session.flush()

        member = ProjectMemberModel(
            project_id=project.id,
            user_id=user.id,
            role_in_project="group_lead",
        )
        foreign_member = ProjectMemberModel(
            project_id=other_project.id,
            user_id=user.id,
            role_in_project="group_lead",
        )
        own_section = ProjectSectionModel(
            project_id=project.id,
            code="АР",
            name="Архитектурные решения",
            order=1,
        )
        second_section = ProjectSectionModel(
            project_id=project.id,
            code="КР",
            name="Конструктивные решения",
            order=2,
        )
        foreign_section = ProjectSectionModel(
            project_id=other_project.id,
            code="АР",
            name="Чужой раздел",
            order=1,
        )
        session.add_all(
            [member, foreign_member, own_section, second_section, foreign_section]
        )
        await session.flush()
        ids = {
            "project_id": project.id,
            "other_project_id": other_project.id,
            "user_id": user.id,
            "member_id": member.id,
            "foreign_member_id": foreign_member.id,
            "section_id": own_section.id,
            "second_section_id": second_section.id,
            "foreign_section_id": foreign_section.id,
        }
        await session.commit()

    yield ids

    async with AsyncSessionLocal() as session:
        project_ids = [ids["project_id"], ids["other_project_id"]]
        await session.execute(
            delete(ProjectMemberSectionModel).where(
                ProjectMemberSectionModel.project_id.in_(project_ids)
            )
        )
        await session.execute(
            delete(ProjectSectionModel).where(
                ProjectSectionModel.project_id.in_(project_ids)
            )
        )
        await session.execute(
            delete(ProjectMemberModel).where(
                ProjectMemberModel.project_id.in_(project_ids)
            )
        )
        await session.execute(
            delete(ProjectModel).where(ProjectModel.id.in_(project_ids))
        )
        await session.execute(delete(UserModel).where(UserModel.id == ids["user_id"]))
        await session.commit()


def _service(session) -> ProjectMemberService:
    return ProjectMemberService(
        member_repo=SqlAlchemyProjectMemberRepository(session),
        section_repo=SqlAlchemyProjectSectionRepository(session),
        member_section_repo=SqlAlchemyProjectMemberSectionRepository(session),
        # Состав проекта (R2.5) живёт в том же сервисе: порты проектов и
        # пользователей нужны его методам, дисциплинам они не мешают.
        project_repo=SqlAlchemyProjectRepository(session),
        user_repo=SqlAlchemyUserRepository(session),
    )


async def _link_count(member_id: UUID) -> int:
    async with AsyncSessionLocal() as session:
        return int(
            await session.scalar(
                select(func.count())
                .select_from(ProjectMemberSectionModel)
                .where(
                    ProjectMemberSectionModel.project_member_id == member_id
                )
            )
            or 0
        )


# ---------- Выдача дисциплин ----------


async def test_assign_sections_is_idempotent(
    member_ctx: dict[str, UUID],
) -> None:
    """Повторная выдача той же дисциплины не создаёт дубль и не падает."""
    async with AsyncSessionLocal() as session:
        service = _service(session)
        first = await service.assign_sections(
            member_ctx["project_id"],
            member_ctx["member_id"],
            [member_ctx["section_id"]],
        )
        second = await service.assign_sections(
            member_ctx["project_id"],
            member_ctx["member_id"],
            [member_ctx["section_id"]],
        )
        await session.commit()

        assert [s.code for s in first] == ["АР"]
        assert [s.code for s in second] == ["АР"]

    assert await _link_count(member_ctx["member_id"]) == 1


async def test_assign_returns_sections_in_order(
    member_ctx: dict[str, UUID],
) -> None:
    """Список дисциплин участника отсортирован по `order`, затем по коду."""
    async with AsyncSessionLocal() as session:
        service = _service(session)
        sections = await service.assign_sections(
            member_ctx["project_id"],
            member_ctx["member_id"],
            [member_ctx["second_section_id"], member_ctx["section_id"]],
        )
        await session.commit()
        assert [s.code for s in sections] == ["АР", "КР"]


async def test_assign_rejects_section_of_foreign_project(
    member_ctx: dict[str, UUID],
) -> None:
    """Раздел чужого проекта — доменный конфликт (409), а не `IntegrityError`."""
    async with AsyncSessionLocal() as session:
        service = _service(session)
        with pytest.raises(ProjectMemberSectionConflictError, match="другому проекту"):
            await service.assign_sections(
                member_ctx["project_id"],
                member_ctx["member_id"],
                [member_ctx["foreign_section_id"]],
            )
        await session.rollback()


async def test_assign_rejects_unknown_member_and_section(
    member_ctx: dict[str, UUID],
) -> None:
    """Нет членства — 404; нет раздела — 404 (никакой частичной выдачи)."""
    async with AsyncSessionLocal() as session:
        service = _service(session)
        with pytest.raises(ProjectMemberNotFoundError):
            await service.assign_sections(
                member_ctx["project_id"], uuid4(), [member_ctx["section_id"]]
            )
        with pytest.raises(ProjectSectionNotFoundError):
            await service.assign_sections(
                member_ctx["project_id"], member_ctx["member_id"], [uuid4()]
            )
        await session.rollback()


async def test_assign_checks_whole_set_before_write(
    member_ctx: dict[str, UUID],
) -> None:
    """Если в наборе есть чужой раздел, не выдаётся ни один (без частичности)."""
    async with AsyncSessionLocal() as session:
        service = _service(session)
        with pytest.raises(ProjectMemberSectionConflictError):
            await service.assign_sections(
                member_ctx["project_id"],
                member_ctx["member_id"],
                [member_ctx["section_id"], member_ctx["foreign_section_id"]],
            )
        await session.rollback()
        assert (
            await service.list_sections(
                member_ctx["project_id"], member_ctx["member_id"]
            )
            == []
        )


# ---------- F-2: членство адресуется парой «id + проект» ----------


async def test_assign_rejects_member_of_foreign_project(
    member_ctx: dict[str, UUID],
) -> None:
    """Членство другого проекта для выдачи дисциплины — 404, без записи.

    Это и есть повтор B1 «через второй идентификатор»: гвард проверяет
    `project_id` из пути, а мутация адресуется `member_id`. Ожидание — 404
    (существование чужого членства не раскрывается) и ни одной связи.
    """
    async with AsyncSessionLocal() as session:
        service = _service(session)
        with pytest.raises(ProjectMemberNotFoundError):
            await service.assign_sections(
                member_ctx["project_id"],
                member_ctx["foreign_member_id"],
                [member_ctx["section_id"]],
            )
        await session.rollback()

    assert await _link_count(member_ctx["foreign_member_id"]) == 0


async def test_replace_rejects_member_of_foreign_project(
    member_ctx: dict[str, UUID],
) -> None:
    """`replace_sections` по чужому членству — 404, набор не меняется."""
    async with AsyncSessionLocal() as session:
        service = _service(session)
        await service.assign_sections(
            member_ctx["other_project_id"],
            member_ctx["foreign_member_id"],
            [member_ctx["foreign_section_id"]],
        )
        await session.commit()

    async with AsyncSessionLocal() as session:
        service = _service(session)
        with pytest.raises(ProjectMemberNotFoundError):
            await service.replace_sections(
                member_ctx["project_id"],
                member_ctx["foreign_member_id"],
                [],
            )
        await session.rollback()

    assert await _link_count(member_ctx["foreign_member_id"]) == 1


async def test_revoke_rejects_member_of_foreign_project(
    member_ctx: dict[str, UUID],
) -> None:
    """`revoke_section` по чужому членству — 404, связь остаётся."""
    async with AsyncSessionLocal() as session:
        service = _service(session)
        await service.assign_sections(
            member_ctx["other_project_id"],
            member_ctx["foreign_member_id"],
            [member_ctx["foreign_section_id"]],
        )
        await session.commit()

    async with AsyncSessionLocal() as session:
        service = _service(session)
        with pytest.raises(ProjectMemberNotFoundError):
            await service.revoke_section(
                member_ctx["project_id"],
                member_ctx["foreign_member_id"],
                member_ctx["foreign_section_id"],
            )
        await session.rollback()

    assert await _link_count(member_ctx["foreign_member_id"]) == 1


async def test_reads_reject_member_of_foreign_project(
    member_ctx: dict[str, UUID],
) -> None:
    """Чтение дисциплин/предупреждений чужого членства — тоже 404."""
    async with AsyncSessionLocal() as session:
        service = _service(session)
        with pytest.raises(ProjectMemberNotFoundError):
            await service.list_sections(
                member_ctx["project_id"], member_ctx["foreign_member_id"]
            )
        with pytest.raises(ProjectMemberNotFoundError):
            await service.warnings(
                member_ctx["project_id"], member_ctx["foreign_member_id"]
            )


async def test_list_member_ids_rejects_foreign_section(
    member_ctx: dict[str, UUID],
) -> None:
    """«Кто отвечает за раздел» по чужому разделу — 404, а не список людей."""
    async with AsyncSessionLocal() as session:
        service = _service(session)
        with pytest.raises(ProjectSectionNotFoundError):
            await service.list_member_ids(
                member_ctx["project_id"], member_ctx["foreign_section_id"]
            )


async def test_unlink_is_project_scoped(
    member_ctx: dict[str, UUID],
) -> None:
    """Снятие связи с чужим `project_id` не удаляет её (F-9, тот же класс)."""
    async with AsyncSessionLocal() as session:
        service = _service(session)
        await service.assign_sections(
            member_ctx["project_id"],
            member_ctx["member_id"],
            [member_ctx["section_id"]],
        )
        await session.commit()

    async with AsyncSessionLocal() as session:
        repo = SqlAlchemyProjectMemberSectionRepository(session)
        removed = await repo.unlink(
            member_ctx["other_project_id"],
            member_ctx["member_id"],
            member_ctx["section_id"],
        )
        await session.commit()

    assert removed is False
    assert await _link_count(member_ctx["member_id"]) == 1


# ---------- Снятие и замена ----------


async def test_revoke_section_is_idempotent(member_ctx: dict[str, UUID]) -> None:
    """Снятие дисциплины повторяемо: второй вызов не падает."""
    async with AsyncSessionLocal() as session:
        service = _service(session)
        await service.assign_sections(
            member_ctx["project_id"],
            member_ctx["member_id"],
            [member_ctx["section_id"]],
        )
        await service.revoke_section(
            member_ctx["project_id"],
            member_ctx["member_id"],
            member_ctx["section_id"],
        )
        await service.revoke_section(
            member_ctx["project_id"],
            member_ctx["member_id"],
            member_ctx["section_id"],
        )
        await session.commit()
        assert (
            await service.list_sections(
                member_ctx["project_id"], member_ctx["member_id"]
            )
            == []
        )


async def test_replace_sections_sets_exact_set(
    member_ctx: dict[str, UUID],
) -> None:
    """`replace_sections` приводит набор ровно к переданному (лишнее снимается)."""
    async with AsyncSessionLocal() as session:
        service = _service(session)
        await service.assign_sections(
            member_ctx["project_id"],
            member_ctx["member_id"],
            [member_ctx["section_id"], member_ctx["second_section_id"]],
        )
        replaced = await service.replace_sections(
            member_ctx["project_id"],
            member_ctx["member_id"],
            [member_ctx["second_section_id"]],
        )
        await session.commit()
        assert [s.code for s in replaced] == ["КР"]


async def test_replace_sections_empty_list_clears(
    member_ctx: dict[str, UUID],
) -> None:
    """Пустой список — законное «нет дисциплин» (роль `group_lead` допустима)."""
    async with AsyncSessionLocal() as session:
        service = _service(session)
        await service.assign_sections(
            member_ctx["project_id"],
            member_ctx["member_id"],
            [member_ctx["section_id"]],
        )
        replaced = await service.replace_sections(
            member_ctx["project_id"], member_ctx["member_id"], []
        )
        await session.commit()
        assert replaced == []


# ---------- Каскады БД через сервис ----------


async def test_member_delete_cascades_links(member_ctx: dict[str, UUID]) -> None:
    """Удаление участника убирает его дисциплины (`ON DELETE CASCADE`)."""
    async with AsyncSessionLocal() as session:
        service = _service(session)
        await service.assign_sections(
            member_ctx["project_id"],
            member_ctx["member_id"],
            [member_ctx["section_id"]],
        )
        await session.commit()

    async with AsyncSessionLocal() as session:
        await SqlAlchemyProjectMemberRepository(session).delete(member_ctx["member_id"])
        await session.commit()

    assert await _link_count(member_ctx["member_id"]) == 0


async def test_section_delete_cascades_links(member_ctx: dict[str, UUID]) -> None:
    """Удаление свободного раздела через сервис чистит дисциплины участников.

    Зафиксировано выбранное поведение: раздел, на который **не ссылаются
    факты**, удаляется, а связи `project_member_sections` уходят каскадом;
    используемый фактами раздел сервис не удаляет (правило П-5 → 409,
    `test_project_sections.py::test_service_refuses_to_delete_used_section`).
    """
    async with AsyncSessionLocal() as session:
        service = _service(session)
        await service.assign_sections(
            member_ctx["project_id"],
            member_ctx["member_id"],
            [member_ctx["section_id"]],
        )
        await session.commit()

        section_service = ProjectSectionService(
            SqlAlchemyProjectSectionRepository(session)
        )
        await section_service.delete_section(member_ctx["section_id"])
        await session.commit()
        assert (
            await service.list_sections(
                member_ctx["project_id"], member_ctx["member_id"]
            )
            == []
        )

    async with AsyncSessionLocal() as session:
        left = await session.scalar(
            select(func.count())
            .select_from(ProjectMemberSectionModel)
            .where(
                ProjectMemberSectionModel.project_section_id
                == member_ctx["section_id"]
            )
        )
    assert left == 0


# ---------- Предупреждения ----------


async def test_group_lead_without_sections_warns(
    member_ctx: dict[str, UUID],
) -> None:
    """`group_lead` без дисциплин допустим, но отдаёт предупреждение."""
    async with AsyncSessionLocal() as session:
        service = _service(session)
        assert await service.warnings(
            member_ctx["project_id"], member_ctx["member_id"]
        ) == [GROUP_LEAD_WITHOUT_SECTIONS_WARNING]

        await service.assign_sections(
            member_ctx["project_id"],
            member_ctx["member_id"],
            [member_ctx["section_id"]],
        )
        await session.commit()
        assert (
            await service.warnings(
                member_ctx["project_id"], member_ctx["member_id"]
            )
            == []
        )


async def test_observer_without_sections_has_no_warning(
    member_ctx: dict[str, UUID],
) -> None:
    """Наблюдателю дисциплины не нужны — предупреждения нет."""
    observer_user = _user()
    async with AsyncSessionLocal() as session:
        session.add(observer_user)
        await session.flush()
        member = ProjectMemberModel(
            project_id=member_ctx["project_id"],
            user_id=observer_user.id,
            role_in_project="observer",
        )
        session.add(member)
        await session.flush()
        service = _service(session)
        assert (
            await service.warnings(member_ctx["project_id"], member.id) == []
        )
        await session.commit()

    async with AsyncSessionLocal() as session:
        await session.execute(
            delete(ProjectMemberModel).where(
                ProjectMemberModel.project_id == member_ctx["project_id"]
            )
        )
        await session.execute(
            delete(UserModel).where(UserModel.id == observer_user.id)
        )
        await session.commit()


async def test_warnings_require_existing_member(
    member_ctx: dict[str, UUID],
) -> None:
    """Предупреждения по несуществующему членству — 404, а не пустой список."""
    async with AsyncSessionLocal() as session:
        service = _service(session)
        with pytest.raises(ProjectMemberNotFoundError):
            await service.warnings(member_ctx["project_id"], uuid4())
