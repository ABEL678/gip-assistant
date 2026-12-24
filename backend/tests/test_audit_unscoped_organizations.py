"""Аудит легаси-ресурсов без организации (G-B07): отчёт и read-only.

Тесты на реальной БД (savepoint `spine_session`): отчёт перечисляет
пользователей/проекты/членство с NULL-организацией, а транзакция скрипта
действительно READ ONLY (запись отвергается PostgreSQL).
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from backend.scripts import audit_unscoped_organizations as audit
from backend.src.adapters.db.models.organization import Organization
from backend.src.adapters.db.models.project import Project as ProjectModel
from backend.src.adapters.db.models.project_member import (
    ProjectMember as ProjectMemberModel,
)
from backend.src.adapters.db.models.user import User as UserModel
from backend.src.adapters.db.session import AsyncSessionLocal


@pytest.mark.asyncio(loop_scope="function")
async def test_collect_report_lists_null_org_users_projects_memberships(
    spine_session,
):
    session = spine_session
    org = Organization(id=uuid4(), name="Организация аудита")
    session.add(org)
    await session.flush()

    user_null = UserModel(
        id=uuid4(),
        name="Без организации",
        email=f"{uuid4().hex[:8]}@example.test",
        role="GROUP_LEAD",
    )
    admin_null = UserModel(
        id=uuid4(),
        name="Админ без организации",
        email=f"{uuid4().hex[:8]}@example.test",
        role="ADMIN",
    )
    user_org = UserModel(
        id=uuid4(),
        name="С организацией",
        email=f"{uuid4().hex[:8]}@example.test",
        role="GIP",
        organization_id=org.id,
    )
    session.add_all([user_null, admin_null, user_org])
    await session.flush()

    project_null = ProjectModel(
        id=uuid4(),
        name="Проект без организации",
        code=f"AUD-{uuid4().hex[:8]}",
        stage="PD",
    )
    project_org = ProjectModel(
        id=uuid4(),
        name="Проект с организацией",
        code=f"AUD-{uuid4().hex[:8]}",
        stage="PD",
        organization_id=org.id,
    )
    session.add_all([project_null, project_org])
    await session.flush()

    session.add_all(
        [
            # Обе стороны без организации.
            ProjectMemberModel(
                id=uuid4(),
                project_id=project_null.id,
                user_id=user_null.id,
                role_in_project="observer",
            ),
            # Пользователь с организацией, проект — NULL.
            ProjectMemberModel(
                id=uuid4(),
                project_id=project_null.id,
                user_id=user_org.id,
                role_in_project="gip",
            ),
        ]
    )
    await session.flush()

    report = await audit.collect_report(session)

    assert {u["id"] for u in report.users_without_org} == {
        str(user_null.id),
        str(admin_null.id),
    }
    access_by_id = {u["id"]: u["access"] for u in report.users_without_org}
    assert access_by_id[str(user_null.id)].startswith("fail_closed:")
    assert access_by_id[str(admin_null.id)].startswith("admin_global:")

    assert [p["id"] for p in report.projects_without_org] == [
        str(project_null.id)
    ]
    assert report.projects_without_org[0]["access"].startswith("admin_only:")

    null_memberships = {
        (m["project_id"], m["user_id"], m["reason"])
        for m in report.memberships_with_null_side
    }
    assert (str(project_null.id), str(user_null.id), "both") in null_memberships
    assert (
        str(project_null.id),
        str(user_org.id),
        "project_org_null",
    ) in null_memberships
    assert report.memberships_cross_org == []

    assert report.users_total == 3
    assert report.projects_total == 2
    assert report.memberships_total == 2

    verify = audit.verify_policy(report)
    assert verify["ok"] is True
    assert verify["violations"] == []
    assert verify["checked"] > 0


@pytest.mark.asyncio(loop_scope="function")
async def test_script_transaction_is_read_only_and_rejects_writes():
    async with AsyncSessionLocal() as session:
        try:
            await audit._set_read_only(session)
            value = (await session.execute(text("SHOW transaction_read_only"))).scalar_one()
            assert value == "on"
            with pytest.raises(DBAPIError):
                await session.execute(
                    text("UPDATE users SET name = name WHERE id = :id"),
                    {"id": uuid4()},
                )
        finally:
            await session.rollback()


@pytest.mark.asyncio(loop_scope="function")
async def test_main_verify_succeeds_on_current_data(capsys):
    """CLI `--verify` только читает и возвращает 0 на согласованных данных."""
    code = await audit._run(audit._build_parser().parse_args(["--verify"]))
    captured = capsys.readouterr()
    assert code == 0, captured.out
    assert "transaction_read_only=on" in captured.out
    assert "--verify: OK" in captured.out
