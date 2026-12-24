"""Аудит легаси-ресурсов без организации (G-B07): только чтение.

Скрипт ничего не назначает и не меняет: транзакция принудительно
read-only (`SET TRANSACTION READ ONLY`, затем `SHOW transaction_read_only`
как доказательство), в конце — rollback. Он показывает владельцу:

* пользователей с `users.organization_id IS NULL` (роль, активность,
  доступ по политике G-B07);
* проекты с `projects.organization_id IS NULL`;
* строки членства, у которых организация не задана хотя бы с одной
  стороны (проект и/или пользователь), — членство доступ не даёт, пока
  организация не назначена;
* членство с несовпадающими организациями (легаси-несогласованность).

Политика G-B07 (`domain/services/project_access.py`): `ADMIN` — глобальная
роль (видит всё, в т.ч. без организации); для остальных ролей `NULL` у
пользователя или проекта — отказ (fail-closed): проекты с NULL-организацией
доступны только `ADMIN`, а пользователь с NULL-организацией не видит ни
одного проекта (список пуст, маршруты проекта → 404, gateway → отказ).

`--verify` — только чтение: проверяет инварианты fail-closed на текущих
данных (NULL-организация никому, кроме ADMIN, доступа не даёт; членство с
NULL-стороной доступа не даёт). Код выхода 1 — инвариант нарушен.

Запуск из корня репозитория (окружение БД — как у backend):

    .venv\\Scripts\\python.exe backend/scripts/audit_unscoped_organizations.py
    .venv\\Scripts\\python.exe backend/scripts/audit_unscoped_organizations.py --verify
    .venv\\Scripts\\python.exe backend/scripts/audit_unscoped_organizations.py --json

Как владелец исправляет данные — README, раздел «Легаси-данные без
организации (G-B07)». Скрипт сам организацию не назначает.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import UUID

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from sqlalchemy import func, select, text  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession  # noqa: E402

from backend.src.adapters.db.models.organization import (  # noqa: E402
    Organization,
)
from backend.src.adapters.db.models.project import (  # noqa: E402
    Project as ProjectModel,
)
from backend.src.adapters.db.models.project_member import (  # noqa: E402
    ProjectMember as ProjectMemberModel,
)
from backend.src.adapters.db.models.user import User as UserModel  # noqa: E402
from backend.src.adapters.db.session import (  # noqa: E402
    AsyncSessionLocal,
    engine,
)
from backend.src.domain.services.project_access import (  # noqa: E402
    can_access_project,
)
from backend.src.domain.value_objects.enums import UserRole  # noqa: E402


@dataclass(frozen=True)
class _PolicyUser:
    """Минимальный актор для политики `can_access_project` (без I/O)."""

    role: UserRole
    organization_id: UUID | None

    def is_administrator(self) -> bool:
        return self.role == UserRole.ADMIN


@dataclass(frozen=True)
class _PolicyProject:
    """Минимальный проект для политики `can_access_project`."""

    id: UUID
    organization_id: UUID | None


@dataclass
class UnscopedReport:
    organizations: int = 0
    users_total: int = 0
    projects_total: int = 0
    memberships_total: int = 0
    users_without_org: list[dict[str, Any]] = field(default_factory=list)
    projects_without_org: list[dict[str, Any]] = field(default_factory=list)
    memberships_with_null_side: list[dict[str, Any]] = field(
        default_factory=list
    )
    memberships_cross_org: list[dict[str, Any]] = field(default_factory=list)
    read_only: str = "unknown"


def _role(value: str) -> UserRole:
    try:
        return UserRole(value)
    except ValueError:
        # Неизвестная роль трактуется как «не админ» — fail-closed.
        return UserRole.OBSERVER


def _user_access(role: str) -> str:
    """Что пользователю с NULL-организацией оставляет политика G-B07."""
    if _role(role) == UserRole.ADMIN:
        return "admin_global: все проекты (ADMIN — глобальная роль)"
    return (
        "fail_closed: список проектов пуст, маршруты проекта 404, "
        "gateway — отказ, журнал агента 403"
    )


async def collect_report(session: AsyncSession) -> UnscopedReport:
    """Собрать отчёт только чтением; транзакция уже read-only."""
    report = UnscopedReport()
    report.organizations = int(
        await session.scalar(select(func.count()).select_from(Organization))
        or 0
    )

    users = (
        await session.execute(
            select(UserModel).order_by(UserModel.created_at, UserModel.id)
        )
    ).scalars().all()
    projects = (
        await session.execute(
            select(ProjectModel).order_by(ProjectModel.created_at, ProjectModel.id)
        )
    ).scalars().all()
    memberships = (
        await session.execute(
            select(ProjectMemberModel).order_by(
                ProjectMemberModel.created_at, ProjectMemberModel.id
            )
        )
    ).scalars().all()

    users_by_id = {u.id: u for u in users}
    projects_by_id = {p.id: p for p in projects}

    report.users_total = len(users)
    report.projects_total = len(projects)
    report.memberships_total = len(memberships)

    for user in users:
        if user.organization_id is None:
            report.users_without_org.append(
                {
                    "id": str(user.id),
                    "email": user.email,
                    "name": user.name,
                    "role": user.role,
                    "is_active": user.is_active,
                    "access": _user_access(user.role),
                }
            )
    for project in projects:
        if project.organization_id is None:
            report.projects_without_org.append(
                {
                    "id": str(project.id),
                    "code": project.code,
                    "name": project.name,
                    "owner_user_id": (
                        str(project.owner_user_id)
                        if project.owner_user_id
                        else None
                    ),
                    "access": (
                        "admin_only: не-ADMIN (включая ORG_HEAD своей "
                        "организации) доступа не получает — 404/отказ"
                    ),
                }
            )
    for membership in memberships:
        project = projects_by_id.get(membership.project_id)
        user = users_by_id.get(membership.user_id)
        project_org = project.organization_id if project is not None else None
        user_org = user.organization_id if user is not None else None
        row = {
            "id": str(membership.id),
            "project_id": str(membership.project_id),
            "project_code": project.code if project is not None else None,
            "project_organization_id": (
                str(project_org) if project_org is not None else None
            ),
            "user_id": str(membership.user_id),
            "user_email": user.email if user is not None else None,
            "user_role": user.role if user is not None else None,
            "role_in_project": membership.role_in_project,
        }
        if project_org is None or user_org is None:
            kind = (
                "both"
                if project_org is None and user_org is None
                else ("project_org_null" if project_org is None else "user_org_null")
            )
            report.memberships_with_null_side.append(
                {
                    **row,
                    "reason": kind,
                    "access": (
                        "no_access_via_membership: членство не даёт доступа, "
                        "пока организация не назначена (кроме ADMIN)"
                    ),
                }
            )
        elif project_org != user_org:
            report.memberships_cross_org.append(row)

    report.read_only = str(
        (await session.execute(text("SHOW transaction_read_only"))).scalar_one()
    )
    return report


async def _set_read_only(session: AsyncSession) -> None:
    """Перевести текущую транзакцию в READ ONLY до любых SELECT."""
    await session.execute(text("SET TRANSACTION READ ONLY"))


def verify_policy(report: UnscopedReport) -> dict[str, Any]:
    """Проверить инварианты fail-closed G-B07 по собранному отчёту.

    Чистая функция (без БД): использует ту же политику `can_access_project`,
    что и HTTP-гвард/gateway. Для NULL-организации членство доступа не даёт,
    поэтому передаётся `membership=None`; для строк членства с NULL-стороной
    проверяется, что и при наличии строки доступа у не-ADMIN нет.
    """
    violations: list[str] = []
    checked = 0

    users: list[tuple[_PolicyUser, dict[str, Any]]] = []
    for row in report.users_without_org:
        users.append(
            (
                _PolicyUser(
                    role=_role(row["role"]),
                    organization_id=None,
                ),
                row,
            )
        )
    projects_null = [
        _PolicyProject(id=UUID(row["id"]), organization_id=None)
        for row in report.projects_without_org
    ]

    # 1. Пользователь с NULL-организацией: не-ADMIN не видит ни одного
    #    проекта (в т.ч. проект с NULL-организацией или с любой другой).
    for user, row in users:
        if user.is_administrator():
            continue
        for project_row in report.projects_without_org:
            project = _PolicyProject(
                id=UUID(project_row["id"]), organization_id=None
            )
            checked += 1
            if can_access_project(project, user, None):  # type: ignore[arg-type]
                violations.append(
                    f"пользователь {row['id']} (NULL-организация, роль "
                    f"{row['role']}) получает доступ к NULL-проекту "
                    f"{project_row['id']}"
                )

    # 2. NULL-проект: только ADMIN; любой не-ADMIN (из отчёта — с NULL,
    #    но политика симметрична и для заданной организации) не проходит.
    for project in projects_null:
        for user, row in users:
            if user.is_administrator():
                continue
            membership = next(
                (
                    m
                    for m in report.memberships_with_null_side
                    if m["project_id"] == str(project.id)
                    and m["user_id"] == row["id"]
                ),
                None,
            )
            checked += 1
            # membership передаём как «строка есть», чтобы проверить, что
            # она не открывает доступ при NULL-организации.
            if can_access_project(
                project,
                user,  # type: ignore[arg-type]
                object() if membership is not None else None,
            ):
                violations.append(
                    f"NULL-проект {project.id} доступен не-ADMIN "
                    f"{row['id']} (роль {row['role']})"
                )

    # 3. Членство с NULL-стороной не даёт доступа не-ADMIN.
    for membership in report.memberships_with_null_side:
        role = _role(membership.get("user_role") or "OBSERVER")
        if role == UserRole.ADMIN:
            continue
        user = _PolicyUser(role=role, organization_id=None)
        project = _PolicyProject(
            id=UUID(membership["project_id"]), organization_id=None
        )
        checked += 1
        if can_access_project(project, user, membership):  # type: ignore[arg-type]
            violations.append(
                f"членство {membership['id']} с NULL-стороной открывает "
                f"доступ пользователю {membership['user_id']}"
            )

    return {"ok": not violations, "checked": checked, "violations": violations}


def _format_text(report: UnscopedReport, verify: dict[str, Any] | None) -> str:
    lines: list[str] = []
    lines.append("Аудит легаси-данных без организации (G-B07) — только чтение")
    lines.append(f"transaction_read_only={report.read_only}")
    lines.append(
        f"Организаций: {report.organizations} | "
        f"пользователей: {report.users_total} "
        f"(NULL: {len(report.users_without_org)}) | "
        f"проектов: {report.projects_total} "
        f"(NULL: {len(report.projects_without_org)}) | "
        f"членства: {report.memberships_total} "
        f"(NULL-сторона: {len(report.memberships_with_null_side)}, "
        f"чужая организация: {len(report.memberships_cross_org)})"
    )
    lines.append("")
    lines.append(f"Пользователи с organization_id IS NULL: "
                 f"{len(report.users_without_org)}")
    for row in report.users_without_org:
        active = "active" if row["is_active"] else "inactive"
        lines.append(
            f"  - {row['id']} | {row['email'] or '(нет email)'} | "
            f"{row['role']} | {active}"
        )
        lines.append(f"      доступ: {row['access']}")
    lines.append("")
    lines.append("Проекты с organization_id IS NULL: "
                 f"{len(report.projects_without_org)}")
    for row in report.projects_without_org:
        lines.append(
            f"  - {row['id']} | {row['code']} | {row['name']} | "
            f"owner={row['owner_user_id']}"
        )
        lines.append(f"      доступ: {row['access']}")
    lines.append("")
    lines.append("Членство с NULL-организацией (проект и/или пользователь): "
                 f"{len(report.memberships_with_null_side)}")
    for row in report.memberships_with_null_side:
        lines.append(
            f"  - {row['id']} | project={row['project_id']} "
            f"({row['project_code']}) | user={row['user_id']} "
            f"({row['user_email']}, {row['user_role']}) | "
            f"role_in_project={row['role_in_project']} | "
            f"reason={row['reason']}"
        )
    lines.append("")
    lines.append("Членство с несовпадающими организациями (легаси): "
                 f"{len(report.memberships_cross_org)}")
    for row in report.memberships_cross_org:
        lines.append(
            f"  - {row['id']} | project={row['project_id']} "
            f"(org={row['project_organization_id']}) | "
            f"user={row['user_id']} ({row['user_email']}, {row['user_role']}) | "
            f"role_in_project={row['role_in_project']}"
        )
    if verify is not None:
        lines.append("")
        lines.append(
            "--verify: "
            + ("OK (инварианты fail-closed соблюдены)"
               if verify["ok"] else "FAIL (нарушения политики)")
            + f"; проверок: {verify['checked']}"
        )
        for violation in verify["violations"]:
            lines.append(f"  ! {violation}")
    lines.append("")
    lines.append(
        "Скрипт ничего не назначал и не менял. Как исправить данные — "
        "README.md, «Легаси-данные без организации (G-B07)»."
    )
    return "\n".join(lines)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Аудит пользователей/проектов/членства без организации (G-B07): "
            "только чтение, без авто-назначения."
        )
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="вывести отчёт в JSON (только чтение)",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help=(
            "проверить инварианты fail-closed по политике G-B07 на текущих "
            "данных (только чтение; exit 1 при нарушении)"
        ),
    )
    return parser


async def _run(args: argparse.Namespace) -> int:
    # APP_DEBUG=True включает echo SQLAlchemy: для CLI-отчёта шум логов SQL не
    # нужен (только чтение) — выключаем echo движка, отчёт идёт в stdout.
    engine.echo = False
    async with AsyncSessionLocal() as session:
        try:
            await _set_read_only(session)
            report = await collect_report(session)
        finally:
            # Никаких commit(): транзакция read-only и откатывается.
            await session.rollback()
    verify = verify_policy(report) if args.verify else None
    if args.json:
        payload: dict[str, Any] = {
            "read_only": report.read_only,
            "counts": {
                "organizations": report.organizations,
                "users_total": report.users_total,
                "users_null_organization": len(report.users_without_org),
                "projects_total": report.projects_total,
                "projects_null_organization": len(report.projects_without_org),
                "memberships_total": report.memberships_total,
                "memberships_null_side": len(report.memberships_with_null_side),
                "memberships_cross_organization": len(
                    report.memberships_cross_org
                ),
            },
            "users": report.users_without_org,
            "projects": report.projects_without_org,
            "memberships": report.memberships_with_null_side,
            "memberships_cross_organization": report.memberships_cross_org,
            "verify": verify,
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(_format_text(report, verify))
    if verify is not None and not verify["ok"]:
        return 1
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    return asyncio.run(_run(args))


if __name__ == "__main__":
    sys.exit(main())
