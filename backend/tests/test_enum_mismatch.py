"""Долг №2: тип колонки ↔ перечисление (`tasks.status`, `projects.stage`,
`cross_tasks.status`, `import_logs.status`).

Что проверяется и почему именно так:

1. **Схема (ось «тип поля»).** Колонки четырёх таблиц объявлены
   `Enum(EnumClass, name="...", create_type=False)`, а не `String` — правило
   `AGENTS.md`. Проверка идёт по метаданным модели: живая БД для неё не нужна,
   а рассинхрон ловится на любом прогоне. Дополнительно фиксируется набор
   меток: перечень в БД теперь совпадает с доменным перечислением.
2. **Чтение (ось «неизвестное значение»).** Значение из БД, которого домен не
   знает, даёт внятный отказ домена (`UnknownEnumValueError` /
   `UnknownStageError` → `409` с машинной причиной), а не `500` из валидатора
   схемы ответа (`TaskRead.status: TaskStatus` и т.п.). Это ровно тот дефект,
   который закрывает долг: раньше строка читалась как `str` и падала уже в
   Pydantic, после правки — на границе маппинга.
3. **Запись (ось «граница запроса»).** Неизвестное значение в теле запроса
   отвергается валидацией DTO до слоя БД — `422`, а не `500`. Для
   `import_logs.status` такой границы нет (значение считает сервис импорта,
   клиент его не присылает), поэтому его отказ проверяется по п. 2.

Тесты не подменяют друг друга: п. 1 ловит рассинхрон типа, п. 2 — дефект
данных, п. 3 — отказ на входе.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
import sqlalchemy as sa
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.src.adapters.api.errors import register_domain_exception_handlers
from backend.src.adapters.db.models.cross_task import CrossTask as CrossTaskModel
from backend.src.adapters.db.models.import_log import ImportLog as ImportLogModel
from backend.src.adapters.db.models.project import Project as ProjectModel
from backend.src.adapters.db.models.task import Task as TaskModel
from backend.src.adapters.db.repositories.cross_task_repo import (
    SqlAlchemyCrossTaskRepository,
)
from backend.src.adapters.db.repositories.import_log_repo import (
    SqlAlchemyImportLogRepository,
)
from backend.src.adapters.db.repositories.project_repo import (
    SqlAlchemyProjectRepository,
)
from backend.src.adapters.db.repositories.task_mapping import to_domain as task_to_domain
from backend.src.adapters.db.repositories.task_repo import (
    SqlAlchemyTaskRepository,
)
from backend.src.application.dto.cross_task import CrossTaskUpdate
from backend.src.application.dto.project import ProjectUpdate
from backend.src.application.dto.task import TaskUpdate
from backend.src.domain.entities.cross_task import CrossTask
from backend.src.domain.entities.import_log import ImportLog
from backend.src.domain.entities.task import Task
from backend.src.domain.value_objects.enums import (
    UNKNOWN_ENUM_VALUE_REASON,
    UNKNOWN_STAGE_REASON,
    CrossTaskStatus,
    ImportStatus,
    StageType,
    TaskStatus,
    UnknownEnumValueError,
    UnknownStageError,
)

#: (модель, имя атрибута, перечисление, имя PG-типа) — четыре колонки долга №2.
FIELDS = (
    (TaskModel, "status", TaskStatus, "task_status"),
    (ProjectModel, "stage", StageType, "stage_type"),
    (CrossTaskModel, "status", CrossTaskStatus, "cross_task_status"),
    (ImportLogModel, "status", ImportStatus, "import_status"),
)

FIELD_IDS = ("tasks.status", "projects.stage", "cross_tasks.status", "import_logs.status")


# ---------------------------------------------------------------- схема (тип поля)


@pytest.mark.parametrize(("model", "attr", "enum_class", "type_name"), FIELDS, ids=FIELD_IDS)
def test_column_is_pg_enum_not_string(model, attr, enum_class, type_name) -> None:
    """Колонка — `sa.Enum` с именем PG-типа и `create_type=False`."""
    column = model.__table__.columns[attr]

    assert isinstance(column.type, sa.Enum), f"{model.__tablename__}.{attr} — не Enum"
    assert column.type.name == type_name
    assert column.type.create_type is False, "тип создаёт миграция, не ORM"
    # `sa.Enum` — подкласс `sa.String`, поэтому проверяется точный тип:
    # иначе `String(20)` прошёл бы проверку `isinstance(..., sa.String)`.
    assert type(column.type) is sa.Enum


@pytest.mark.parametrize(("model", "attr", "enum_class", "type_name"), FIELDS, ids=FIELD_IDS)
def test_column_labels_match_domain_enum(model, attr, enum_class, type_name) -> None:
    """Метки колонки — значения перечисления, порядок — порядок объявления."""
    column = model.__table__.columns[attr]

    assert column.type.enums == [member.value for member in enum_class]
    # nullable=True — решение владельца M-3: миграция 848492512bdf сводит
    # нераспознанное значение к NULL (шаг 0 миграции), а запись пустого
    # статуса закрывает код (`enums.status_for_write` → 409).
    assert column.table.c[attr].nullable is True


@pytest.mark.parametrize(("model", "attr", "enum_class", "type_name"), FIELDS, ids=FIELD_IDS)
def test_column_default_is_enum_member(model, attr, enum_class, type_name) -> None:
    """Python-default — член перечисления (а не «сырая» строка)."""
    column = model.__table__.columns[attr]
    default = column.default.arg if column.default is not None else None

    assert isinstance(default, enum_class), default
    assert default in enum_class


# ------------------------------------- привязка «миграция ↔ перечисление» (M-2)


def _load_enum_migration():
    """Загрузить модуль миграции по пути (имя модуля начинается с цифры)."""
    import importlib.util
    from pathlib import Path

    path = (
        Path(__file__).resolve().parents[1]
        / "alembic"
        / "versions"
        / "848492512dbf_enum_types_for_task_status_stage_cross_.py"
    )
    spec = importlib.util.spec_from_file_location(
        "gip_enum_migration_848492512dbf", path
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _migration_columns() -> dict[tuple[str, str], tuple[str, tuple[str, ...]]]:
    """`(таблица, колонка) → (имя PG-типа, метки)` из миграции."""
    module = _load_enum_migration()
    return {
        (table, column): (type_name, labels)
        for table, column, type_name, labels, _length in module._COLUMNS
    }


def test_migration_covers_exactly_the_four_debt_columns() -> None:
    """Перечень колонок миграции совпадает с перечнем долга №2 (полнота).

    Тест-привязка от рецидива долга №2: миграция и модели рассинхрониваются
    молча, если перечень меток живёт только в миграции. Расширение или
    сужение `_COLUMNS` без правки `FIELDS` здесь падает.
    """
    migration = _migration_columns()
    expected = {(model.__tablename__, attr) for model, attr, _, _ in FIELDS}

    assert set(migration) == expected, (
        "перечень колонок миграции 848492512dbf разошёлся с перечнем полей "
        f"долга №2: только в миграции — {set(migration) - expected}, "
        f"только в тесте — {expected - set(migration)}"
    )


@pytest.mark.parametrize(("model", "attr", "enum_class", "type_name"), FIELDS, ids=FIELD_IDS)
def test_migration_columns_match_domain_enums(
    model, attr, enum_class, type_name
) -> None:
    """Метки PG-типа в миграции = значения доменного перечисления, по порядку.

    `ALTER TYPE`/`CREATE TYPE` собирается из кортежа `_COLUMNS` миграции,
    поэтому рассинхрон «перечисление ↔ тип в БД» ловится этим тестом, а не
    `LookupError` на первой вставке в рантайме (аудит «долг №2», M-2).
    """
    migration_type, labels = _migration_columns()[
        (model.__tablename__, attr)
    ]

    assert migration_type == type_name
    assert labels == tuple(member.value for member in enum_class)
    # Имя типа одинаково у миграции и у колонки модели.
    assert model.__table__.columns[attr].type.name == migration_type


# ------------------------------------------------------- чтение (неизвестное значение)


def test_unknown_task_status_is_read_tolerantly() -> None:
    """`tasks.status` вне перечня: `status=None` + сырой код, без исключения.

    Решение владельца M-3: политика единая — терпимое чтение (как у
    `projects.stage`), поэтому строка не роняет ни карточку, ни список.
    """
    model = TaskModel(
        id=uuid4(),
        project_id=uuid4(),
        title="Задача",
        status="BLOCKED",
    )

    task = task_to_domain(model)

    assert task.status is None
    assert task.status_raw == "BLOCKED"


def test_unknown_cross_task_status_is_read_tolerantly() -> None:
    """`cross_tasks.status` вне перечня — `status=None` + сырой код."""
    model = CrossTaskModel(
        id=uuid4(),
        project_id=uuid4(),
        from_section_code="AR",
        to_section_code="KR",
        status="SENT",
    )

    cross_task = SqlAlchemyCrossTaskRepository._to_domain(model)

    assert cross_task.status is None
    assert cross_task.status_raw == "SENT"


def test_unknown_import_status_is_read_tolerantly() -> None:
    """`import_logs.status` вне перечня — `status=None` + сырой код."""
    model = ImportLogModel(
        id=uuid4(),
        project_id=uuid4(),
        rows_imported=1,
        rows_failed=0,
        status="OK",
    )

    log = SqlAlchemyImportLogRepository._to_domain(model)

    assert log.status is None
    assert log.status_raw == "OK"


@pytest.mark.parametrize(
    ("entity_factory", "to_model", "field", "raw"),
    [
        (
            lambda: Task(id=uuid4(), project_id=uuid4(), title="T",
                         status=None, status_raw="BLOCKED"),
            SqlAlchemyTaskRepository._to_model,
            "tasks.status",
            "BLOCKED",
        ),
        (
            lambda: CrossTask(project_id=uuid4(), from_section_code="AR",
                              to_section_code="KR", status=None,
                              status_raw="SENT"),
            SqlAlchemyCrossTaskRepository._to_model,
            "cross_tasks.status",
            "SENT",
        ),
        (
            lambda: ImportLog(project_id=uuid4(), status=None, status_raw="OK"),
            SqlAlchemyImportLogRepository._to_model,
            "import_logs.status",
            "OK",
        ),
    ],
    ids=(FIELD_IDS[0], FIELD_IDS[2], FIELD_IDS[3]),
)
def test_write_of_unknown_status_is_domain_refusal(
    entity_factory, to_model, field, raw
) -> None:
    """Изменение строки с нераспознанным статусом — внятный отказ (M-3).

    Отказ несёт строку (объект с id) и фактическое значение — по ним дефект
    данных находится; запись `NULL` вместо значения не происходит.
    """
    entity = entity_factory()

    with pytest.raises(UnknownEnumValueError) as err:
        to_model(entity)

    assert err.value.field == field
    assert err.value.value == raw
    assert str(entity.id) in err.value.object_label
    assert err.value.reason == UNKNOWN_ENUM_VALUE_REASON


def test_unknown_project_stage_is_domain_refusal() -> None:
    """`projects.stage` вне перечня — отказ `UnknownStageError` (решение Д2)."""
    model = ProjectModel(
        id=uuid4(),
        name="Проект",
        code="PR-1",
        stage="EP",
        data_security_level="green",
    )

    with pytest.raises(UnknownStageError) as err:
        SqlAlchemyProjectRepository._to_domain(model)

    assert err.value.value == "EP"
    assert err.value.reason == UNKNOWN_STAGE_REASON


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("NOT_STARTED", TaskStatus.NOT_STARTED),
        (TaskStatus.DONE, TaskStatus.DONE),
        (" IN_PROGRESS ", TaskStatus.IN_PROGRESS),
    ],
)
def test_valid_status_reads_as_enum_member(value, expected) -> None:
    """Валидное значение (строка или член перечисления) → член перечисления."""
    model = TaskModel(id=uuid4(), project_id=uuid4(), title="Задача", status=value)

    assert task_to_domain(model).status is expected


# --------------------------------------------------- HTTP-граница: 409 вместо 500


def _error_app(error: Exception) -> FastAPI:
    """Приложение с одним роутом, который бросает `error`."""
    app = FastAPI()
    register_domain_exception_handlers(app)

    @app.get("/boom")
    async def boom() -> dict:  # pragma: no cover - тело не исполняется
        raise error

    return app


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (
            UnknownEnumValueError(
                "BLOCKED",
                field="tasks.status",
                enum_class=TaskStatus,
                object_label="задача 1",
            ),
            UNKNOWN_ENUM_VALUE_REASON,
        ),
        (
            UnknownEnumValueError(
                "SENT",
                field="cross_tasks.status",
                enum_class=CrossTaskStatus,
                object_label="задание смежнику 1",
            ),
            UNKNOWN_ENUM_VALUE_REASON,
        ),
        (
            UnknownEnumValueError(
                "OK",
                field="import_logs.status",
                enum_class=ImportStatus,
                object_label="лог импорта 1",
            ),
            UNKNOWN_ENUM_VALUE_REASON,
        ),
        (
            UnknownStageError("EP", object_label="проект 1"),
            UNKNOWN_STAGE_REASON,
        ),
    ],
    ids=FIELD_IDS,
)
async def test_unknown_value_answers_409_with_reason(error, reason) -> None:
    """Неизвестное значение — `409` с машинной причиной, а не `500`."""
    app = _error_app(error)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get("/boom")

    assert response.status_code == 409
    body = response.json()
    assert body["reason"] == reason
    # Текст безопасный и непустой: значение + объект, без `str(exc)` целиком.
    assert body["detail"]
    assert body["detail"] != str(error)


# ------------------------------------------- граница запроса: 422 (валидация DTO)


def _dto_app() -> FastAPI:
    """Мини-приложение: три писабельных поля долга №2 принимают DTO."""
    app = FastAPI()

    @app.patch("/tasks")
    async def patch_task(payload: TaskUpdate) -> dict:
        return {"status": payload.status}

    @app.patch("/cross-tasks")
    async def patch_cross_task(payload: CrossTaskUpdate) -> dict:
        return {"status": payload.status}

    @app.patch("/projects")
    async def patch_project(payload: ProjectUpdate) -> dict:
        return {"stage": payload.stage}

    return app


@pytest.mark.parametrize(
    ("path", "payload"),
    [
        ("/tasks", {"status": "BLOCKED"}),
        ("/cross-tasks", {"status": "SENT"}),
        ("/projects", {"stage": "EP"}),
    ],
    ids=("tasks.status", "cross_tasks.status", "projects.stage"),
)
async def test_unknown_value_in_request_is_422(path, payload) -> None:
    """Неизвестное значение в теле запроса отвергается валидацией — `422`."""
    app = _dto_app()
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.patch(path, json=payload)

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"][-1] in {"status", "stage"}
