"""Миграция кодов разделов к СОД (шаг Г3, отчёт В10).

Проверяется не «файл существует», а поведение самой data-миграции
`backend/alembic/versions/c4e6a8b0d2f4_migrate_section_codes_to_sod.py`:

- (б) перевод по карте `СХ→ПЗУ`, `ИО→ИОС`, `ТК→ТХ` и **обратимость**:
  `downgrade` возвращает коды, наименования и порядок по журналу;
- (в) `ВК` даёт **две** строки (`ИОС2` и `ИОС3`), коллизий уникальности
  `(project_id, code)` не возникает;
- (г) строки, у которых код уже целевой, не меняются;
- повторный запуск миграции безопасен (идемпотентность);
- отложенные решением владельца коды (`ЭОМ`, `ПОД`, `ЭС`, `ОВ`, `СС`, `ГС`)
  не меняются, но попадают в отчёт;
- проекты стадии РД не трогаются: `ВК`/`ЭОМ` — законные марки РД.

Модуль миграции подгружается по пути (Alembic не публикует ревизии как
пакет), функции применяются на реальном соединении PostgreSQL — тесты
работают на живой БД `gip_assistant`, как остальные live-тесты репозитория.
Прогон ограничен проектами теста (`project_ids`), чтобы не касаться живых
данных.
"""

from __future__ import annotations

import importlib.util
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session

from backend.src.adapters.db.models.project import Project as ProjectModel
from backend.src.adapters.db.models.project_section import (
    ProjectSection as ProjectSectionModel,
)
from backend.src.adapters.db.models.release_stage import ReleaseStageModel
from backend.src.config import settings

_MIGRATION_PATH = (
    Path(__file__).resolve().parents[1]
    / "alembic"
    / "versions"
    / "c4e6a8b0d2f4_migrate_section_codes_to_sod.py"
)


def _load_migration() -> Any:
    """Загрузить модуль ревизии по пути (без пакета `alembic.versions`)."""
    spec = importlib.util.spec_from_file_location(
        "gip_section_code_migration", _MIGRATION_PATH
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


migration = _load_migration()


@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    """Синхронный движок для миграции (psycopg2; Alembic работает так же)."""
    sync_engine = create_engine(settings.sync_database_url, future=True)
    yield sync_engine
    sync_engine.dispose()


def _create_project(
    engine: Engine,
    rows: list[tuple[str, str]],
    *,
    stage: str = "PD",
    mirrors: list[tuple[str, str]] | None = None,
) -> uuid.UUID:
    """Проект с разделами; `rows` — пары (код, наименование) по порядку.

    `mirrors` — разделы, которые создаются после основного состава (нужны,
    чтобы проверить «целевой код уже занят»).
    """
    with Session(engine) as session:
        project = ProjectModel(
            name="Проект Г3",
            code=f"G3-{uuid.uuid4().hex[:12]}",
            stage=stage,
        )
        session.add(project)
        session.flush()
        project_id = project.id
        for order, (code, name) in enumerate(rows, start=1):
            session.add(
                ProjectSectionModel(
                    project_id=project_id,
                    code=code,
                    name=name,
                    order=order,
                )
            )
        for extra_order, (code, name) in enumerate(mirrors or [], start=1):
            session.add(
                ProjectSectionModel(
                    project_id=project_id,
                    code=code,
                    name=name,
                    order=100 + extra_order,
                )
            )
        session.commit()
    return project_id


def _drop_project(engine: Engine, project_id: uuid.UUID) -> None:
    """Убрать проект, его разделы и следы журнала миграции."""
    with engine.begin() as conn:
        conn.execute(
            text("DELETE FROM project_sections WHERE project_id = :project_id"),
            {"project_id": project_id},
        )
        conn.execute(
            text(
                "DELETE FROM alembic_section_code_map "
                "WHERE project_id = :project_id"
            ),
            {"project_id": project_id},
        )
        conn.execute(
            text("DELETE FROM projects WHERE id = :project_id"),
            {"project_id": project_id},
        )


def _codes(engine: Engine, project_id: uuid.UUID) -> list[str]:
    """Коды проекта в порядке выдачи репозитория (`order`, затем `code`)."""
    with Session(engine) as session:
        rows = (
            session.query(ProjectSectionModel.code)
            .filter(ProjectSectionModel.project_id == project_id)
            .order_by(ProjectSectionModel.order, ProjectSectionModel.code)
            .all()
        )
    return [row[0] for row in rows]


def _rows(engine: Engine, project_id: uuid.UUID) -> list[tuple[str, str, int]]:
    """Строки проекта: (код, наименование, порядок)."""
    with Session(engine) as session:
        rows = (
            session.query(
                ProjectSectionModel.code,
                ProjectSectionModel.name,
                ProjectSectionModel.order,
            )
            .filter(ProjectSectionModel.project_id == project_id)
            .order_by(ProjectSectionModel.order, ProjectSectionModel.code)
            .all()
        )
    return [(row[0], row[1], row[2]) for row in rows]


def _migrate(engine: Engine, project_id: uuid.UUID) -> dict[str, Any]:
    """Применить карту кодов к одному проекту (и завести журнал)."""
    with engine.begin() as conn:
        conn.execute(migration._CREATE_JOURNAL_SQL)
        return migration._apply_code_map(conn, [project_id])


def _rollback(engine: Engine, project_id: uuid.UUID) -> dict[str, Any]:
    """Откатить карту кодов по журналу для одного проекта."""
    with engine.begin() as conn:
        return migration._revert_code_map(conn, [project_id])


#: Legacy-коды ГИП, которые миграция обязана перевести (§8 Г3).
_LEGACY_ROWS: list[tuple[str, str]] = [
    ("ПЗ", "Пояснительная записка"),
    ("СХ", "Схема планировочной организации земельного участка"),
    ("АР", "Архитектурные решения"),
    ("ИО", "Инженерное оборудование, сети, системы"),
    ("ТК", "Технологические решения"),
    ("ВК", "Водоснабжение и водоотведение"),
    ("ЭОМ", "Электрооборудование и электроосвещение"),
    ("ПОД", "Проект организации работ по сносу"),
]


@pytest.fixture
def project(engine: Engine) -> Iterator[tuple[Engine, uuid.UUID]]:
    """Проект ПД с legacy-кодами ГИП; уборка — в teardown."""
    project_id = _create_project(engine, _LEGACY_ROWS)
    yield engine, project_id
    _drop_project(engine, project_id)


def test_codes_follow_the_map(project) -> None:
    """Строки переводятся по карте СОД, коды вне карты не трогаются (В10)."""
    engine, project_id = project
    report = _migrate(engine, project_id)

    codes = _codes(engine, project_id)
    rows = {code: (name, order) for code, name, order in _rows(engine, project_id)}

    assert not {"СХ", "ИО", "ТК", "ВК"} & set(codes)
    assert {"ПЗУ", "ИОС", "ТХ", "ИОС2", "ИОС3"} <= set(codes)
    # `ВК` разделён на подразделы 5.2/5.3 — по именам справочника СОД.
    assert rows["ИОС2"][0] == "Подраздел 5.2. Система водоснабжения"
    assert rows["ИОС3"][0] == "Подраздел 5.3. Система водоотведения"
    # Пара подразделов идёт подряд (порядок `ВК` не сдвинул соседей).
    assert codes.index("ИОС2") + 1 == codes.index("ИОС3")
    # Отложенные решением владельца коды не менялись.
    assert {"ЭОМ", "ПОД"} <= set(codes)
    # Уже целевые строки не тронуты: `ПЗ`/`АР` остались как были.
    assert rows["ПЗ"][0] == "Пояснительная записка"
    assert rows["АР"][0] == "Архитектурные решения"

    assert report["renamed"] == {"СХ": 1, "ИО": 1, "ТК": 1}
    assert report["split"] == {"ВК": 1}
    assert report["pending"] == {"ЭОМ": 1, "ПОД": 1}
    assert report["skipped"] == {}


def test_preexisting_target_code_blocks_rename(engine: Engine) -> None:
    """Целевой код уже занят другой строкой: `СХ` не переименован, не удалён."""
    project_id = _create_project(
        engine,
        [("СХ", "Схема планировочной организации"), ("АР", "Архитектурные решения")],
        mirrors=[("ПЗУ", "Схема планировочной организации (ручная правка)")],
    )
    try:
        report = _migrate(engine, project_id)
        codes = _codes(engine, project_id)
        rows = {code: name for code, name, _ in _rows(engine, project_id)}
        assert codes.count("ПЗУ") == 1
        assert "СХ" in codes
        assert rows["ПЗУ"] == "Схема планировочной организации (ручная правка)"
        assert report["skipped"] == {"СХ": 1}
    finally:
        _drop_project(engine, project_id)


def test_second_run_changes_nothing(project) -> None:
    """Повторный запуск миграции безопасен: исходных кодов уже нет."""
    engine, project_id = project
    _migrate(engine, project_id)
    before = _rows(engine, project_id)
    report = _migrate(engine, project_id)
    after = _rows(engine, project_id)

    assert before == after
    assert report["renamed"] == {}
    assert report["split"] == {}
    assert report["skipped"] == {}


def test_downgrade_restores_original_rows(project) -> None:
    """Обратимость: `downgrade` возвращает коды, наименования и порядок."""
    engine, project_id = project
    original = _rows(engine, project_id)

    _migrate(engine, project_id)
    report = _rollback(engine, project_id)

    assert _rows(engine, project_id) == original
    assert report["restored"] == 4  # СХ, ИО, ТК, ВК
    assert report["deleted"] == 1  # копия ИОС3 удалена
    assert report["skipped"] == 0
    assert report["kept_referenced"] == 0


def test_split_then_rollback_keeps_codes_unique(project) -> None:
    """`ВК` → две строки без коллизий; откат сливает их обратно в одну."""
    engine, project_id = project
    _migrate(engine, project_id)
    codes = _codes(engine, project_id)
    assert len(codes) == len(set(codes))

    _rollback(engine, project_id)
    codes = _codes(engine, project_id)
    assert len(codes) == len(set(codes))
    assert "ВК" in codes
    assert "ИОС2" not in codes and "ИОС3" not in codes


def test_rollback_keeps_referenced_copy(engine: Engine) -> None:
    """Копия `ИОС3`, на которую ссылаются факты, при откате не удаляется."""
    with Session(engine) as session:
        project = ProjectModel(
            name="Проект Г3 со ссылкой",
            code=f"G3-{uuid.uuid4().hex[:12]}",
            stage="PD",
        )
        session.add(project)
        session.flush()
        project_id = project.id
        session.add(
            ProjectSectionModel(
                project_id=project_id,
                code="ВК",
                name="Водоснабжение и водоотведение",
                order=1,
            )
        )
        session.commit()
    try:
        _migrate(engine, project_id)
        with Session(engine) as session:
            session.add(
                ReleaseStageModel(
                    project_id=project_id,
                    name="Этап по водоотведению",
                    stage="PD",
                    section_codes=["ИОС3"],
                )
            )
            session.commit()

        report = _rollback(engine, project_id)
        codes = _codes(engine, project_id)
        assert "ВК" in codes  # строка восстановлена
        assert "ИОС3" in codes  # а копия осталась: на неё ссылается факт
        assert report["kept_referenced"] == 1
        assert report["deleted"] == 0
    finally:
        with engine.begin() as conn:
            conn.execute(
                text("DELETE FROM release_stages WHERE project_id = :project_id"),
                {"project_id": project_id},
            )
        _drop_project(engine, project_id)


def test_rd_projects_are_not_touched(engine: Engine) -> None:
    """Стадия РД: `ВК`/`ЭОМ`/`ОВ` — законные марки, карта не применяется."""
    project_id = _create_project(
        engine,
        [
            ("АР", "Архитектурные решения"),
            ("ВК", "Внутренние системы водоснабжения и канализации"),
            ("ЭОМ", "Силовое электрооборудование"),
        ],
        stage="RD",
    )
    try:
        before = _rows(engine, project_id)
        report = _migrate(engine, project_id)
        assert _rows(engine, project_id) == before
        assert report["projects"] == 0
        assert report["renamed"] == {}
        assert report["split"] == {}
    finally:
        _drop_project(engine, project_id)


def test_pending_codes_are_reported_not_changed(engine: Engine) -> None:
    """`ЭС`/`ОВ`/`СС`/`ГС` не меняются, но видны в отчёте «вне словаря СОД»."""
    project_id = _create_project(
        engine,
        [
            ("ЭС", "Электроснабжение"),
            ("ОВ", "Отопление и вентиляция"),
            ("СС", "Связь и сигнализация"),
            ("ГС", "Газоснабжение"),
        ],
    )
    try:
        report = _migrate(engine, project_id)
        assert set(_codes(engine, project_id)) == {"ЭС", "ОВ", "СС", "ГС"}
        assert report["pending"] == {"ЭС": 1, "ОВ": 1, "СС": 1, "ГС": 1}
        assert report["outside_dictionary"] == {
            "PD:ЭС": 1,
            "PD:ОВ": 1,
            "PD:СС": 1,
            "PD:ГС": 1,
        }
    finally:
        _drop_project(engine, project_id)


def test_migration_constants_match_sod() -> None:
    """Карта — ровно четыре правила §8 Г3; отложенные коды — отдельным списком."""
    assert migration.RENAME_MAP == {"СХ": "ПЗУ", "ИО": "ИОС", "ТК": "ТХ"}
    assert migration.SPLIT_MAP == {
        "ВК": (
            ("ИОС2", "Подраздел 5.2. Система водоснабжения"),
            ("ИОС3", "Подраздел 5.3. Система водоотведения"),
        )
    }
    # `ВС`/`ВО` — не коды СОД (ред. 2.5, §0): целевые коды подразделов — ИОС2/ИОС3.
    assert not {"ВС", "ВО"} & {
        code for targets in migration.SPLIT_MAP.values() for code, _ in targets
    }
    assert migration.PENDING_DECISION == ("ЭОМ", "ПОД", "ЭС", "ОВ", "СС", "ГС")
    # Коды карты в словаре СОД не значатся — потому и переименованы.
    for source in (*migration.RENAME_MAP, *migration.SPLIT_MAP):
        assert source not in migration._PD_CODES
    for target in migration.RENAME_MAP.values():
        assert target in migration._PD_CODES
    # `ИОС2`/`ИОС3` — коды подразделов, а не словаря разделов (§3.3.1):
    # отчёт «вне словаря» их не считает нарушением, а учитывает отдельно.
    assert migration._is_subsection_code("ИОС2")
    assert migration._is_subsection_code("ИОС6")
    assert not migration._is_subsection_code("ИОС")
    assert not migration._is_subsection_code("ИОСX")
    assert {"ИОС2", "ИОС3"} & migration._PD_CODES == set()
