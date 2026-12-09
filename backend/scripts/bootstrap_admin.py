"""Bootstrap администратора на чистом деплое (шаг 6.1, пакет R1.1).

Назначает существующему пользователю роль `ADMIN`; при `--role GIP` —
доменную роль ГИПа вместо администратора; при `--assign-legacy-projects` —
владельцем всех проектов с `owner_user_id IS NULL`.

Пакет R1.1: флаг `users.is_admin` вытеснен ролью `ADMIN` и скриптом больше
не меняется (колонка остаётся в схеме как deprecated). Повторный запуск
идемпотентен: роль выставляется в целевое значение, проекты — только с
`owner_user_id IS NULL`.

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
    role: str
    assigned_projects: int


async def bootstrap_admin(
    user_repo: UserRepository,
    project_repo: ProjectRepository,
    email: str,
    *,
    role_gip: bool = False,
    assign_legacy_projects: bool = False,
) -> BootstrapResult:
    """Идемпотентно выдать роль администратора и назначить legacy-проекты."""
    user = await user_repo.get_by_email(email)
    if user is None:
        raise ValueError(f"Пользователь {email} не найден")

    # Решение D3 (R1.1): привилегия администратора — это роль ADMIN;
    # --role GIP выдаёт роль ГИПа вместо администратора.
    target_role = UserRole.GIP if role_gip else UserRole.ADMIN
    promoted = user.role != target_role
    user.role = target_role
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
