"""seed project sections (M3-данные, пакет R1.5): пресет по стадии + фактические коды

Подзадача R1.5 пакета «модель ролей» (план `_analysis/plan_roles_v3.md`,
§4.1 → M3 и §4.3 «Правила переноса»). Ревизия — **данные**, DDL обеих таблиц
уже в `c9d0e1f2a3b4`; отделена от него, потому что M3 была чисто DDL, а сид
требует идемпотентности по данным владельца (25 существующих проектов).

Что делает upgrade:

1. каждому существующему проекту добавляет недостающие разделы **пресета по
   стадии** (решение владельца): `EP`/`PP`/`PD` — 13 кодов ПД по словарю СОД
   (ПП № 87 п. 3(1)), `RD` — 11 базовых марок РД (как `RD_SECTIONS` в СОД);
   состав пресета **вморожен в файл** сознательно: миграция не должна зависеть
   от будущих правок `domain/value_objects/section_presets.py`.
   Пресет вморожен **на дату 15.12.2026** и матрицу
   `PRESETS[(stage, object_type)]` не повторяет: он стадийный (знает только
   стадию, не тип объекта) и не содержит строк подразделов ИОС. На базах,
   развёрнутых после решения 14.12.2026, ревизия — no-op (проектов ещё нет), а
   актуальный пресет даёт `section_presets.preset_for`; на старой базе с
   проектами стадии `PP` проект получил бы 13 ПД-кодов вместо 5, а жилой
   РД-проект — 11 марок с `ТХ` вместо 10 (аудит пакета, m7 — осознанный
   вмороженный дефолт, а не текущая матрица).
   На **новой** базе (решение владельца 14.12.2026: старые данные не переносятся,
   база пересоздаётся) проектов ещё нет, поэтому эта ревизия — no-op: она не
   создаёт ни одной строки и legacy-кодов в чистый старт не приносит;
2. добавляет коды, которые уже использованы фактами проекта
   (`backlog_items.section_code`, `tasks.section_code`/`to_section_code`,
   `cross_tasks.from_section_code`/`to_section_code`, `documents.section_code`,
   `release_stages.section_codes` JSONB) — разделом `name = code` и порядком в
   конец состава. Без этого код «вне пресета» (`СП`, `АИ`) остался бы без
   раздела и стал бы «сиротой» после составных FK ревизии M4 (R1.6);
3. **ничего не перезаписывает**: `INSERT … ON CONFLICT (project_id, code) DO
   NOTHING`; существующие строки (включая ручные `name`/`order`) не трогаются.
   Повторный запуск ревизии идемпотентен.

`downgrade` безопасен и больше **не удаляет по предикату** (аудит пакета,
P-1). Откат по паре `(project_id, code)` сносил разделы, которых миграция не
создавала: разделы, созданные приложением при `POST /api/projects`
(`ensure_project_sections`), ручные разделы с кодом из пресета, и каскадом
(`fk_project_member_sections_section_id_project … ON DELETE CASCADE`) — все
дисциплины участников. Теперь `upgrade` ведёт журнал реально вставленных строк
(`alembic_seed_sections`: revision, section_id, project_id, code), а
`downgrade` удаляет **только** строки журнала; всё, что появилось после
миграции (приложением, вручную, сидом CLI), остаётся. Журнал удаляется вместе с
откатом; при повторном накате он создаётся заново. Если журнала нет (миграция
накатывалась до этой правки), откат **ничего не удаляет** и только
предупреждает в логе — «не удалить» предпочтительнее «удалить чужое».
Потеря дисциплин участников, если она случится, считается и логируется до
удаления (а не обнаруживается после). Ручные правки `name`/`order` откатом не
восстанавливаются (зафиксировано в `TASKS.md` и `DATABASE.md`).

Согласование длины кода с фактами (аудит P-3) выполнено отдельной ревизией
`e1f2a3b4c5d6` (`project_sections.code` → `VARCHAR(50)`), поэтому эта ревизия
тип колонки не меняет: `sa.String(50)` здесь — только объявление для вставки.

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

#: ПД-пресет — **13 кодов ПП № 87 п. 3(1) по словарю СОД** (вмороженная копия
#: `section_presets.PD_PRESET_13` на дату правки от 15.12.2026): (код, название,
#: порядок).
#:
#: Прежняя редакция этой константы (19 кодов: `СХ`, `ИО`, `ЭС`, `ЭОМ`, `ОВ`,
#: `ВК`, `СС`, `ГС`, `ТК`, `ПОД`) держала обозначения локального справочника ГИП,
#: которых в словаре СОД нет. По решению владельца от 14.12.2026 старые данные не
#: переносятся, база разворачивается с нуля, СОД — единственный источник истины,
#: поэтому пресет сида приведён к словарю СОД: `ПОД` отдельным разделом **нет**
#: (по ПП № 87 он входит в `ПОС`), подразделы ИОС в пресет не входят (§3.3).
PD_PRESET: tuple[tuple[str, str, int], ...] = (
    ("ПЗ", "Пояснительная записка", 1),
    ("ПЗУ", "Схема планировочной организации земельного участка", 2),
    ("АР", "Архитектурные решения", 3),
    ("КР", "Конструктивные решения", 4),
    ("ИОС", "Инженерное оборудование, сети, системы", 5),
    ("ТХ", "Технологические решения", 6),
    ("ПОС", "Проект организации строительства", 7),
    ("ООС", "Мероприятия по охране окружающей среды", 8),
    ("ПБ", "Мероприятия по обеспечению пожарной безопасности", 9),
    (
        "ТБЭ",
        "Требования к обеспечению безопасной эксплуатации объектов "
        "капитального строительства",
        10,
    ),
    ("ОДИ", "Мероприятия по обеспечению доступа инвалидов", 11),
    (
        "СМ",
        "Смета на строительство, реконструкцию, капитальный ремонт, снос "
        "объекта капитального строительства",
        12,
    ),
    ("ИД", "Иная документация", 13),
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
    # `btrim`: код с пробелами (`' АР '`) не должен создавать недостижимый
    # раздел — сравнения в фактах и валидаторе идут по точной строке.
    "SELECT DISTINCT btrim(tf.code) AS code FROM ("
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
    # Длина согласована с фактами (аудит P-3; ревизия `e1f2a3b4c5d6` расширяет
    # колонку до 50) — на момент наката этой ревизии фактический тип ещё 20.
    sa.column("code", sa.String(50)),
    sa.column("name", sa.String(255)),
    sa.column("order", sa.Integer()),
)

#: Журнал реально созданных миграцией строк (аудит P-1). Ведёт его Alembic, а
#: не приложение, поэтому таблица не входит в `Base.metadata` и исключена из
#: autogenerate в `alembic/env.py::include_object` (иначе `alembic check`
#: сообщал бы о «лишней» таблице).
_JOURNAL_TABLE = "alembic_seed_sections"

_CREATE_JOURNAL_SQL = sa.text(
    "CREATE TABLE IF NOT EXISTS alembic_seed_sections ("
    "  revision VARCHAR(32) NOT NULL,"
    "  section_id UUID NOT NULL,"
    "  project_id UUID NOT NULL,"
    "  code VARCHAR(50) NOT NULL,"
    "  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),"
    "  PRIMARY KEY (revision, section_id),"
    "  CONSTRAINT fk_alembic_seed_sections_section_id"
    "    FOREIGN KEY (section_id) REFERENCES project_sections (id)"
    "    ON DELETE CASCADE"
    ")"
)

_JOURNAL_EXISTS_SQL = sa.text(
    "SELECT to_regclass('alembic_seed_sections') IS NOT NULL"
)

#: Что откат потеряет каскадом: дисциплины участников на созданных миграцией
#: разделах (`fk_project_member_sections_section_id_project … ON DELETE CASCADE`).
_JOURNAL_CASCADE_LOSS_SQL = sa.text(
    "SELECT count(*) FROM project_member_sections ms "
    "JOIN alembic_seed_sections js ON js.section_id = ms.project_section_id "
    "WHERE js.revision = :revision"
)

_JOURNAL_DELETE_SQL = sa.text(
    "DELETE FROM project_sections ps USING alembic_seed_sections js "
    "WHERE ps.id = js.section_id AND js.revision = :revision"
)

_journal = sa.table(
    _JOURNAL_TABLE,
    sa.column("revision", sa.String(32)),
    sa.column("section_id", sa.UUID(as_uuid=True)),
    sa.column("project_id", sa.UUID(as_uuid=True)),
    sa.column("code", sa.String(50)),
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


def _insert_rows(
    bind: sa.Connection,
    rows: list[dict[str, object]],
) -> list[uuid.UUID]:
    """Вставить недостающие разделы; вернуть id **реально вставленных**.

    `ON CONFLICT (project_id, code) DO NOTHING` + `RETURNING id`: конфликтующие
    строки (уже были) в результат не попадают, поэтому журнал отката получает
    ровно то, что создала миграция (аудит P-1).
    """
    if not rows:
        return []
    stmt = (
        pg_insert(_project_sections)
        .values(rows)
        .on_conflict_do_nothing(index_elements=["project_id", "code"])
        .returning(_project_sections.c.id)
    )
    return [row[0] for row in bind.execute(stmt).all()]


def _record_journal(
    bind: sa.Connection,
    rows: list[dict[str, object]],
    inserted_ids: list[uuid.UUID],
) -> None:
    """Записать в журнал пары «раздел + проект + код», созданные миграцией."""
    if not inserted_ids:
        return
    by_id = {row["id"]: row for row in rows}
    bind.execute(
        pg_insert(_journal),
        [
            {
                "revision": revision,
                "section_id": section_id,
                "project_id": by_id[section_id]["project_id"],
                "code": by_id[section_id]["code"],
            }
            for section_id in inserted_ids
        ],
    )


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(_CREATE_JOURNAL_SQL)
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
        inserted = _insert_rows(bind, rows)
        _record_journal(bind, rows, inserted)
        total_created += len(inserted)

    logger.info(
        "Сида разделов: создано %d, проектов без разделов было %d, "
        "пресет по стадии (RD → %d марок, иначе %d)",
        total_created,
        projects_without_sections,
        len(RD_PRESET),
        len(PD_PRESET),
    )


def downgrade() -> None:
    """Удалить **только** разделы, записанные в журнал этой ревизией (P-1).

    Не удаляет ничего, кроме строк журнала: разделы, созданные приложением
    (`POST /api/projects`), вручную или сидом CLI, остаются. Если журнала нет
    (ревизия накатывалась до правки), откат тоже ничего не удаляет.
    """
    bind = op.get_bind()
    if not bind.execute(_JOURNAL_EXISTS_SQL).scalar():
        logger.warning(
            "Откат сида разделов: журнал %s не найден (ревизия накатывалась "
            "до правки P-1) — разделы НЕ удаляются, данные целы",
            _JOURNAL_TABLE,
        )
        return

    cascade_loss = int(
        bind.execute(_JOURNAL_CASCADE_LOSS_SQL, {"revision": revision}).scalar()
        or 0
    )
    if cascade_loss:
        logger.warning(
            "Откат сида разделов: удаление разделов каскадно снимет %d "
            "дисциплин участников (project_member_sections)",
            cascade_loss,
        )

    result = bind.execute(_JOURNAL_DELETE_SQL, {"revision": revision})
    deleted = int(result.rowcount or 0)
    bind.execute(sa.text("DROP TABLE IF EXISTS alembic_seed_sections"))
    logger.info(
        "Откат сида разделов: удалено %d строк, созданных миграцией; "
        "потеряно дисциплин участников %d; всего разделов осталось %s",
        deleted,
        cascade_loss,
        bind.execute(sa.text("SELECT count(*) FROM project_sections")).scalar(),
    )
