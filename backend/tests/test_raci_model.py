"""Тесты модели шага 1.1: `tasks.priority` и таблица `raci_assignments`.

Без БД: проверяется описание метаданных (колонки, ограничения, индексы,
enum-типы) — то, что увидит Alembic при сравнении схемы.
"""

from backend.src.adapters.db.models import RaciAssignmentModel, Task
from backend.src.domain.value_objects.enums import RaciObjectType, RaciRole


def test_raci_assignments_table_shape():
    """Таблица ролей: колонки, FK, уникальность, частичный индекс accountable."""
    table = RaciAssignmentModel.__table__
    assert table.name == "raci_assignments"

    names = set(table.columns.keys())
    assert {
        "id",
        "project_id",
        "object_type",
        "object_id",
        "role",
        "user_id",
        "section_code",
        "created_at",
        "updated_at",
    } <= names

    assert table.c.object_id.nullable is False
    assert table.c.user_id.nullable is True
    assert table.c.section_code.nullable is True
    assert table.c.section_code.type.length == 20

    targets = {fk.target_fullname for fk in table.foreign_keys}
    assert targets == {"projects.id", "users.id"}
    fk_by_col = {fk.parent.name: fk for fk in table.foreign_keys}
    assert fk_by_col["project_id"].ondelete == "CASCADE"
    assert fk_by_col["user_id"].ondelete == "SET NULL"

    constraint_names = {c.name for c in table.constraints}
    assert "uq_raci_assignments_object_role_user" in constraint_names
    assert "uq_raci_assignments_object_role_section" in constraint_names
    assert "ck_raci_assignments_one_subject" in constraint_names

    indexes = {index.name: index for index in table.indexes}
    assert "uq_raci_assignments_accountable" in indexes
    accountable = indexes["uq_raci_assignments_accountable"]
    assert accountable.unique is True
    assert "role = 'accountable'" in str(accountable.dialect_options["postgresql"]["where"])
    assert "ix_raci_assignments_object" in indexes
    assert "ix_raci_assignments_project" in indexes


def test_raci_enum_columns_use_named_pg_enums():
    """enum-колонки — `sa.Enum(..., create_type=False)` с именами типов БД."""
    table = RaciAssignmentModel.__table__
    assert table.c.object_type.type.name == "raci_object_type"
    assert table.c.role.type.name == "raci_role"
    assert table.c.object_type.type.create_type is False
    assert table.c.role.type.create_type is False
    assert set(table.c.object_type.type.enums) == {e.value for e in RaciObjectType}
    assert set(table.c.role.type.enums) == {e.value for e in RaciRole}


def test_tasks_priority_column_and_range():
    """`tasks.priority` — SmallInteger NULL 1–5 с проверкой диапазона."""
    table = Task.__table__
    column = table.c.priority
    assert column.nullable is True
    assert column.type.__class__.__name__ == "SmallInteger"
    checks = {
        c.name: str(c.sqltext)
        for c in table.constraints
        if c.__class__.__name__ == "CheckConstraint"
    }
    assert "ck_tasks_priority_range" in checks
    assert "BETWEEN 1 AND 5" in checks["ck_tasks_priority_range"]
