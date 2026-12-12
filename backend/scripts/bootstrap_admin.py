"""Bootstrap администратора на чистом деплое (шаг 6.1, пакет R1.1).

Назначает существующему пользователю роль `ADMIN`; при `--role GIP` —
доменную роль ГИПа вместо администратора; при `--assign-legacy-projects` —
владельцем безвладельных проектов (`owner_user_id IS NULL`) **ограниченной
пачкой** (`--limit`).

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

**Почему `--limit` обязателен (аудит `audit_gip_membership_isolation.md`,
F-4).** Раньше `--assign-legacy-projects` молча делал **все** безхозные
проекты собственностью одного человека: в dev-БД это 25 проектов, на боевой
базе могло быть больше. Такое массовое назначение необратимо меняет
`owner_user_id` и даёт одному человеку `gip`-членство во всех этих проектах,
причём без единого подтверждения объёма операции.

Выбран вариант «обязательная граница пачки + отчёт об остатке», а не
«обязательная пара `--project`/`--email`»:
* пара «проект + email» тоже безопасна, но починка N проектов превращается в
  N запусков, и суммарный эффект («один человек — все проекты») просто
  уходит из поля зрения оператора: каждая команда выглядит локальной;
* `--limit` заставляет оператора **явно назвать объём** операции, скрипт
  печатает, сколько проектов осталось (`remaining`), поэтому полная раздача
  одному человеку требует осознанного повторения команды и всегда видна в
  выводе. Штатный путь раздачи — маршруты состава проекта
  (`POST/PATCH/DELETE /api/projects/{project_id}/members`, шаг R2.5): скрипт
  остался легаси-ремонтом безвладельных проектов.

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
        --assign-legacy-projects --limit 1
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

#: Максимум проектов за один запуск `--assign-legacy-projects`. Больше не
#: нужно: безвладельных проектов десятки, а крупная пачка — признак того, что
#: раздачу делают скриптом вместо маршрутов состава (R2.5).
MAX_ASSIGN_BATCH = 100


@dataclass(frozen=True)
class BootstrapResult:
    """Итог bootstrap для тестов и CLI-вывода."""

    user_id: str
    promoted: bool
    role: str
    assigned_projects: int
    #: Сколько безвладельных проектов осталось после этой пачки (F-4).
    remaining_projects: int = 0


async def bootstrap_admin(
    user_repo: UserRepository,
    project_repo: ProjectRepository,
    email: str,
    *,
    member_repo: ProjectMemberRepository | None = None,
    role_gip: bool = False,
    assign_legacy_projects: bool = False,
    limit: int | None = None,
) -> BootstrapResult:
    """Идемпотентно выдать роль администратора и назначить legacy-проекты.

    Args:
        member_repo: Репозиторий членства; обязателен при
            `assign_legacy_projects=True` (правило П-1: владелец пишется
            вместе с членством `gip`).
        limit: Сколько безвладельных проектов назначить за запуск. При
            `assign_legacy_projects=True` **обязателен** (F-4): молчаливая
            раздача всех проектов одному пользователю запрещена.

    Raises:
        ValueError: пользователь не найден; не передан `member_repo`; при
            назначении legacy-проектов не передан `limit` или он вне
            диапазона `1..MAX_ASSIGN_BATCH`.
    """
    if assign_legacy_projects and member_repo is None:
        raise ValueError(
            "--assign-legacy-projects требует ProjectMemberRepository: "
            "владелец без членства 'gip' нарушает правило П-1"
        )
    if assign_legacy_projects:
        if limit is None:
            raise ValueError(
                "--assign-legacy-projects требует --limit N: скрипт не отдаёт "
                "все безвладельные проекты одному пользователю молча (F-4)"
            )
        if not 1 <= limit <= MAX_ASSIGN_BATCH:
            raise ValueError(
                f"--limit должен быть в диапазоне 1..{MAX_ASSIGN_BATCH}, "
                f"передано {limit}"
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
    remaining = 0
    if assign_legacy_projects:
        assert member_repo is not None  # проверено выше
        assert limit is not None  # проверено выше
        project_service = ProjectService(
            project_repo, member_repo, user_repo=user_repo
        )
        projects = await project_repo.get_all(limit=10_000, offset=0)
        legacy = [p for p in projects if p.owner_user_id is None]
        for project in legacy[:limit]:
            # change_owner пишет и owner_user_id, и членство gip (П-1) и
            # проверяет право актора (F-1): CLI действует от имени
            # промоутируемого пользователя. Для безвладельного проекта
            # правило сервиса — глобальная роль GIP/ORG_HEAD/ADMIN; с
            # --role GIP это GIP, без него — ADMIN (привилегия по роли).
            await project_service.change_owner(
                project.id, saved.id, actor=saved
            )
            assigned += 1
        remaining = len(legacy) - assigned

    logger.info(
        "bootstrap_admin: email=%s promoted=%s role=%s projects=%d remaining=%d",
        email,
        promoted,
        target_role.value,
        assigned,
        remaining,
    )
    return BootstrapResult(
        user_id=str(saved.id),
        promoted=promoted,
        role=target_role.value,
        assigned_projects=assigned,
        remaining_projects=remaining,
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
            limit=args.limit,
        )
        await session.commit()
    print(
        f"admin={result.user_id} promoted={result.promoted} "
        f"role={result.role} projects={result.assigned_projects} "
        f"remaining={result.remaining_projects}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Bootstrap администратора")
    parser.add_argument("--email", required=True)
    parser.add_argument("--role", choices=["GIP"], default=None)
    parser.add_argument(
        "--assign-legacy-projects",
        action="store_true",
        help=(
            "назначить владельцем до --limit проектов с owner_user_id IS NULL "
            "(без --limit команда не выполняется)"
        ),
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help=(
            "сколько безвладельных проектов назначить за запуск "
            f"(1..{MAX_ASSIGN_BATCH}); обязателен с --assign-legacy-projects"
        ),
    )
    args = parser.parse_args()
    if args.assign_legacy_projects and args.limit is None:
        parser.error(
            "--assign-legacy-projects требует --limit N: раздача всех "
            "безвладельных проектов одному человеку молча запрещена (F-4)"
        )
    asyncio.run(_run(args))


if __name__ == "__main__":
    # Без этого guard'а документированный запуск
    # `python -m backend.scripts.bootstrap_admin --email ... --role GIP`
    # исполнял только тело модуля (определения функций): argparse не
    # вызывался, роль не менялась, код возврата — 0, то есть «тихий no-op»
    # (дефект D1 живого прогона К3). Остальные скрипты каталога guard имеют.
    main()
