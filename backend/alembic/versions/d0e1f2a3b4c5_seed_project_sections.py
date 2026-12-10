"""seed project sections (M3-данные, пакет R1.5): пресет по стадии + фактические коды

Подзадача R1.5 пакета «модель ролей» (план `_analysis/plan_roles_v3.md`,
§4.1 → M3 и §4.3 «Правила переноса»). Ревизия — **данные**, DDL обеих таблиц
уже в `c9d0e1f2a3b4`; отделена от него, потому что M3 была чисто DDL, а сид
требует идемпотентности по данным владельца (25 существующих проектов).

Что делает upgrade:

1. каждому существующему проекту добавляет недостающие разделы **пресета по
   стадии** (решение владельца): `EP`/`PP`/`PD` — 19 кодов ПД (ПП № 87 как в
   СОД), `RD` — 11 базовых марок РД (как `RD_SECTIONS` в СОД); состав пресета
   **вморожен в файл** сознательно: миграция не должна зависеть от будущих
   правок `domain/value_objects/section_presets.py`;
2. добавляет коды, которые уже использованы фактами проекта
   (`backlog_items.section_code`, `tasks.section_code`/`to_section_code`,
   `cross_tasks.from_section_code`/`to_section_code`, `documents.section_code`,
   `release_stages.section_codes` JSONB) — разделом `name = code` и порядком в
   конец состава. Без этого код «вне пресета» (`СП`, `АИ`) остался бы без
   раздела и стал бы «сиротой» после составных FK ревизии M4 (R1.6);
3. **ничего не перезаписывает**: `INSERT … ON CONFLICT (project_id, code) DO
   NOTHING`; существующие строки (включая ручные `name`/`order`) не трогаются.
   Повторный запуск ревизии идемпотентен.

`downgrade` удаляет **ровно те пары `(project_id, code)`**, которые считает
этот же алгоритм (пресет по стадии ∪ коды фактов). Разделы, созданные
вручную с другими кодами, остаются. Откат необратим для ручных правок
`name`/`order` (зафиксировано в `TASKS.md` и `DATABASE.md`).

Revision ID: d0e1f2a3b4c5
Revises: c9d0e1f2a3b4
Create Date: 2026-12-10
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert as pg_insert

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d0e1f2a3b4c5"
down_revision: str | None = "c9d0e1f2a3b4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

logger = logging.getLogger("alembic.runtime.migration")

#: ПД-пресет (19 кодов ПП № 87 в редакции пакета). Вмороженная копия
#: `section_presets.PD_PRESET_19` на дату ревизии: (код, название, порядок).
PD_PRESET: tuple[tuple[str, str, int], ...] = (
    ("ПЗ", "Пояснительная записка", 1),
    ("СХ", "Схема планировочной организации земельного участка", 2),
    ("АР", "Архитектурные решения", 3),
    ("КР", "Конструктивные решения", 4),
    ("ИО", "Инженерное оборудование, сети, системы", 5),
    ("ЭС", "Электроснабжение", 6),
    ("ЭОМ", "Электрооборудование и электроосвещение", 7),
    ("ОВ", "Отопление и вентиляция", 8),
    ("ВК", "Водоснабжение и водоотведение", 9),
    ("СС", "Связь и сигнализация", 10),
    ("ГС", "Газоснабжение", 11),
    ("ТК", "Технологические решения", 12),
    ("ПОС", "Проект организации строительства", 13),
    ("ПОД", "Проект организации работ по сносу", 14),
    ("ООС", "Охрана окружающей среды", 15),
    ("ПБ", "Пожарная безопасность", 16),
    ("ОДИ", "Доступность маломобильных групп", 17),
    ("СМ", "Сметная документация", 18),
    ("ИД", "Иная документация", 19),
)

#: РД-пресет (11 базовых марок, как `RD_SECTIONS` в СОД). Вмороженная копия.
RD_PRESET: tuple[tuple[str, str, int], ...] = (
    ("АР", "Архитектурные решения", 1),
    ("КР", "Конструктивные решения", 2),
    ("КЖ", "Конструкции железобетонные", 3),
    ("КМ", "Конструкции металлические", 4),
    ("ОВ", "Отопление, вентиляция и кондиционирование", 5),
    ("ВК", "Внутренние системы водоснабжения и канализации", 6),
    ("ЭОМ", "Силовое электрооборудование и электрическое освещение (внутреннее)", 7),
    ("СПА", "Системы пожарной автоматики", 8),
    ("СС", "Сети связи", 9),
    ("АК", "Автоматизация комплексная", 10),
    ("ТХ", "Технология производства", 11),
)

_PROJECTS_SQL = sa.text("SELECT id, stage FROM projects")

_FACT_CODES_SQL = sa.text(
    "SELECT DISTINCT tf.code FROM ("
    "  SELECT b.section_code AS code FROM backlog_items b "
    "    WHERE b.project_id = :project_id AND b.section_code IS NOT NULL"
    "  UNION ALL SELECT t.section_code FROM tasks t "
    "    WHERE t.project_id = :project_id AND t.section_code IS NOT NULL"
    "  UNION ALL SELECT t.to_section_code FROM tasks t "
    "    WHERE t.project_id = :project_id AND t.to_section_code IS NOT NULL"
    "  UNION ALL SELECT c.from_section_code FROM cross_tasks c "
    "    WHERE c.project_id = :project_id"
    "  UNION ALL SELECT c.to_section_code FROM cross_tasks c "
    "    WHERE c.project_id = :project_id"
    "  UNION ALL SELECT d.section_code FROM documents d "
    "    WHERE d.project_id = :project_id AND d.section_code IS NOT NULL"
    "  UNION ALL SELECT s.code FROM release_stages r "
    "    CROSS JOIN LATERAL jsonb_array_elements_text(r.section_codes) AS s(code) "
    "    WHERE r.project_id = :project_id"
    ") tf WHERE btrim(tf.code) <> '' ORDER BY 1"
)

_project_sections = sa.table(
    "project_sections",
    sa.column("id", sa.UUID(as_uuid=True)),
    sa.column("project_id", sa.UUID(as_uuid=True)),
    sa.column("code", sa.String(20)),
    sa.column("name", sa.String(255)),
    sa.column("order", sa.Integer()),
)


def _preset_for_stage(stage: str | None) -> tuple[tuple[str, str, int], ...]:
    """Пресет по стадии: `RD` → РД-пресет, всё остальное (включая `NULL`) — ПД."""
    value = (stage or "").strip().upper()
    return RD_PRESET if value == "RD" else PD_PRESET


def _plan_rows(
    bind: sa.Connection,
    project_id: uuid.UUID,
    stage: str | None,
) -> list[dict[str, object]]:
    """Недостающие разделы проекта: пресет по стадии + коды фактов.

    Порядок: сначала пресет (его `order` 1..N), затем коды фактов вне пресета —
    `name = code`, порядок в конец состава. Существующие коды не возвращаются
    (их не трогаем) и в расчёте порядка не участвуют — кроме максимума, после
    которого продолжаются коды фактов.
    """
    existing = {
        row[0]
        for row in bind.execute(
            sa.text(
                "SELECT code FROM project_sections WHERE project_id = :project_id"
            ),
            {"project_id": project_id},
        ).all()
    }
    max_existing_order = bind.execute(
        sa.text(
            "SELECT max(\"order\") FROM project_sections "
            "WHERE project_id = :project_id"
        ),
        {"project_id": project_id},
    ).scalar()

    preset = _preset_for_stage(stage)
    rows: list[dict[str, object]] = []
    known = set(existing)

    for code, name, order in preset:
        if code in known:
            continue
        known.add(code)
        rows.append(
            {
                "id": uuid.uuid4(),
                "project_id": project_id,
                "code": code,
                "name": name,
                "order": order,
            }
        )

    next_order = max(
        [order for _, _, order in preset] + [int(max_existing_order or 0)]
    )
    fact_codes = [
        row[0]
        for row in bind.execute(_FACT_CODES_SQL, {"project_id": project_id}).all()
    ]
    for code in fact_codes:
        if code in known:
            continue
        known.add(code)
        next_order += 1
        rows.append(
            {
                "id": uuid.uuid4(),
                "project_id": project_id,
                "code": code,
                "name": code,
                "order": next_order,
            }
        )
    return rows


def _insert_rows(bind: sa.Connection, rows: list[dict[str, object]]) -> int:
    """Вставить недостающие разделы; `ON CONFLICT DO NOTHING` — идемпотентно."""
    if not rows:
        return 0
    stmt = (
        pg_insert(_project_sections)
        .values(rows)
        .on_conflict_do_nothing(index_elements=["project_id", "code"])
    )
    result = bind.execute(stmt)
    return int(result.rowcount or 0)


def upgrade() -> None:
    bind = op.get_bind()
    projects = bind.execute(_PROJECTS_SQL).all()
    logger.info("Сида разделов: проектов %d", len(projects))

    total_created = 0
    projects_without_sections = 0
    for project_id, stage in projects:
        rows = _plan_rows(bind, project_id, stage)
        if not rows:
            continue
        if not bind.execute(
            sa.text(
                "SELECT 1 FROM project_sections WHERE project_id = :project_id "
                "LIMIT 1"
            ),
            {"project_id": project_id},
        ).first():
            projects_without_sections += 1
        total_created += _insert_rows(bind, rows)

    logger.info(
        "Сида разделов: создано %d, проектов без разделов было %d, "
        "пресет по стадии (RD → %d марок, иначе %d)",
        total_created,
        projects_without_sections,
        len(RD_PRESET),
        len(PD_PRESET),
    )


def downgrade() -> None:
    """Удалить разделы, созданные этим же алгоритмом (пресет ∪ коды фактов)."""
    bind = op.get_bind()
    projects = bind.execute(_PROJECTS_SQL).all()
    total_deleted = 0
    for project_id, stage in projects:
        preset_codes = [code for code, _, _ in _preset_for_stage(stage)]
        fact_codes = [
            row[0]
            for row in bind.execute(
                _FACT_CODES_SQL, {"project_id": project_id}
            ).all()
        ]
        all_codes = sorted({*preset_codes, *fact_codes})
        if not all_codes:
            continue
        result = bind.execute(
            sa.text(
                "DELETE FROM project_sections "
                "WHERE project_id = :project_id AND code = ANY(:codes)"
            ),
            {"project_id": project_id, "codes": all_codes},
        )
        total_deleted += int(result.rowcount or 0)
    logger.info("Откат сида разделов: удалено %d", total_deleted)
