"""Bootstrap администратора на чистом деплое (шаг 6.1, пакет R1.1).

Назначает существующему пользователю роль `ADMIN`; при `--role GIP` —
доменную роль ГИПа вместо администратора; при `--assign-legacy-projects` —
владельцем всех проектов с `owner_user_id IS NULL`.

Привилегия администратора — роль `ADMIN` (решение D3, пакет R1.1). Шаг R2.x
снял с флага `users.is_admin` последние чтения в рантайме
(`adapters/api/access.py`, `routes/projects.py`, `routes/spine.py`,
`routes/release_stages.py`, `domain/services/project_access.py`), поэтому
скрипт выставляет **только роль**: флаг и раньше не должен был расширять
права сверх роли, а теперь он и не читается ни одной проверкой. Повторный
запуск идемпотентен: роль приводится к целевому значению, проекты — только
с `owner_user_id IS NULL`.

`--role GIP` выдаёт роль ГИПа вместо администратора; админских прав такой
пользователь не получает, потому что админ-привилегия — это роль `ADMIN`, а
не отдельное поле.

**Правило П-1 (двойная запись владельца).** Назначение владельца идёт через
доменный `ProjectService.change_owner`, а не прямой записью колонки: там же в
той же транзакции создаётся членство `project_members(role_in_project='gip')`.
Без этого проекты, назначенные скриптом бэкфилла, остались бы без ГИПа и после
R3.1 («нет членства — нет доступа») стали бы недоступны самому владельцу.
Поэтому `member_repo` для `--assign-legacy-projects` обязателен — молча
пропустить членство нельзя.

Использование (из корня, с активированным .venv):
    python -m backend.scripts.bootstrap_admin --email owner@example.com
    python -m backend.scripts.bootstrap_admin --email gip@example.com --role GIP \
        --assign-legacy-projects
"""

import argparse
import asyncio
import logging
from dataclasses import dataclass

from backend.src.adapters.db.repositories import (
    SqlAlchemyProjectMemberRepository,
    SqlAlchemyProjectRepository,
    SqlAlchemyUserRepository,
)
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.domain.ports.repositories import (
    ProjectMemberRepository,
    ProjectRepository,
    UserRepository,
)
from backend.src.domain.services.project_service import ProjectService
from backend.src.domain.value_objects.enums import UserRole

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class BootstrapResult:
    """Итог bootstrap для тестов и CLI-вывода."""

    user_id: str
    promoted: bool
    role: str
    assigned_projects: int


async def bootstrap_admin(
    user_repo: UserRepository,
    project_repo: ProjectRepository,
    email: str,
    *,
    member_repo: ProjectMemberRepository | None = None,
    role_gip: bool = False,
    assign_legacy_projects: bool = False,
) -> BootstrapResult:
    """Идемпотентно выдать роль администратора и назначить legacy-проекты.

    Args:
        member_repo: Репозиторий членства; обязателен при
            `assign_legacy_projects=True` (правило П-1: владелец пишется
            вместе с членством `gip`).

    Raises:
        ValueError: пользователь не найден или не передан `member_repo` при
            назначении legacy-проектов.
    """
    if assign_legacy_projects and member_repo is None:
        raise ValueError(
            "--assign-legacy-projects требует ProjectMemberRepository: "
            "владелец без членства 'gip' нарушает правило П-1"
        )
    user = await user_repo.get_by_email(email)
    if user is None:
        raise ValueError(f"Пользователь {email} не найден")

    # Решение D3 (R1.1): привилегия администратора — это роль ADMIN;
    # --role GIP выдаёт роль ГИПа вместо администратора. Легаси-флаг
    # `users.is_admin` не выставляется: после R2.x его не читает ни одна
    # проверка прав, а роль `ADMIN` даёт полный доступ сама по себе.
    target_role = UserRole.GIP if role_gip else UserRole.ADMIN
    promoted = user.role != target_role
    user.role = target_role
    saved = await user_repo.save(user)

    assigned = 0
    if assign_legacy_projects:
        assert member_repo is not None  # проверено выше
        project_service = ProjectService(
            project_repo, member_repo, user_repo=user_repo
        )
        projects = await project_repo.get_all(limit=10_000, offset=0)
        for project in projects:
            if project.owner_user_id is None:
                # change_owner пишет и owner_user_id, и членство gip (П-1) и
                # проверяет право актора (F-1): CLI действует от имени
                # промоутируемого пользователя. Для безвладельного проекта
                # правило сервиса — глобальная роль GIP/ORG_HEAD/ADMIN; с
                # --role GIP это GIP, без него — ADMIN (привилегия по роли).
                await project_service.change_owner(
                    project.id, saved.id, actor=saved
                )
                assigned += 1

    logger.info(
        "bootstrap_admin: email=%s promoted=%s role=%s projects=%d",
        email,
        promoted,
        target_role.value,
        assigned,
    )
    return BootstrapResult(
        user_id=str(saved.id),
        promoted=promoted,
        role=target_role.value,
        assigned_projects=assigned,
    )


async def _run(args: argparse.Namespace) -> None:
    async with AsyncSessionLocal() as session:
        result = await bootstrap_admin(
            SqlAlchemyUserRepository(session),
            SqlAlchemyProjectRepository(session),
            args.email,
            member_repo=SqlAlchemyProjectMemberRepository(session),
            role_gip=args.role == "GIP",
            assign_legacy_projects=args.assign_legacy_projects,
        )
        await session.commit()
    print(
        f"admin={result.user_id} promoted={result.promoted} "
        f"role={result.role} projects={result.assigned_projects}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Bootstrap администратора")
    parser.add_argument("--email", required=True)
    parser.add_argument("--role", choices=["GIP"], default=None)
    parser.add_argument(
        "--assign-legacy-projects",
        action="store_true",
        help="назначить владельцем все проекты с owner_user_id IS NULL",
    )
    args = parser.parse_args()
    asyncio.run(_run(args))


if __name__ == "__main__":
    main()
