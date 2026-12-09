"""Bootstrap администратора на чистом деплое (шаг 6.1).

Назначает существующего пользователя администратором, при --role GIP —
доменную роль ГИПа, при --assign-legacy-projects — владельцем всех
проектов с owner_user_id IS NULL.

Использование (из корня, с активированным .venv):
    python -m backend.scripts.bootstrap_admin --email owner@example.com --role GIP \
        --assign-legacy-projects
"""

import argparse
import asyncio
import logging
from dataclasses import dataclass

from backend.src.adapters.db.repositories import (
    SqlAlchemyProjectRepository,
    SqlAlchemyUserRepository,
)
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.domain.ports.repositories import (
    ProjectRepository,
    UserRepository,
)
from backend.src.domain.value_objects.enums import UserRole

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class BootstrapResult:
    """Итог bootstrap для тестов и CLI-вывода."""

    user_id: str
    promoted: bool
    role_gip: bool
    assigned_projects: int


async def bootstrap_admin(
    user_repo: UserRepository,
    project_repo: ProjectRepository,
    email: str,
    *,
    role_gip: bool = False,
    assign_legacy_projects: bool = False,
) -> BootstrapResult:
    """Идемпотентно повысить пользователя и назначить legacy-проекты."""
    user = await user_repo.get_by_email(email)
    if user is None:
        raise ValueError(f"Пользователь {email} не найден")

    promoted = not user.is_admin
    user.is_admin = True
    if role_gip:
        user.role = UserRole.GIP
    saved = await user_repo.save(user)

    assigned = 0
    if assign_legacy_projects:
        projects = await project_repo.get_all(limit=10_000, offset=0)
        for project in projects:
            if project.owner_user_id is None:
                project.owner_user_id = saved.id
                await project_repo.save(project)
                assigned += 1

    logger.info(
        "bootstrap_admin: email=%s promoted=%s role_gip=%s projects=%d",
        email,
        promoted,
        role_gip,
        assigned,
    )
    return BootstrapResult(
        user_id=str(saved.id),
        promoted=promoted,
        role_gip=role_gip,
        assigned_projects=assigned,
    )


async def _run(args: argparse.Namespace) -> None:
    async with AsyncSessionLocal() as session:
        result = await bootstrap_admin(
            SqlAlchemyUserRepository(session),
            SqlAlchemyProjectRepository(session),
            args.email,
            role_gip=args.role == "GIP",
            assign_legacy_projects=args.assign_legacy_projects,
        )
        await session.commit()
    print(
        f"admin={result.user_id} promoted={result.promoted} "
        f"role_gip={result.role_gip} projects={result.assigned_projects}"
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
