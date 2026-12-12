"""Коды разделов `project_sections` приводятся к кодам СОД (шаг Г3; отчёт В10)

Контракт спайна `SPINE_CONTRACTS_K1_K5.md` ред. 2.5: §3.4 («СОД побеждает»),
§3.6 п. 2 (алиасы кодов не вводятся), §8 Г3 и решение владельца **В10**
(§14.1: «миграция разрешена, с обязательным отчётом: сколько строк затронуто,
что стало с `ВК`»).

**Что делает `upgrade`.** Строки `project_sections` стадий, словарь которых —
ПД-справочник СОД (`PD` и `PP`, §3.3.1: у ПП собственного справочника нет),
переводятся на коды СОД **по явной карте**; ничего не переименовывается
«стихийно» — коды разделов остаются ключом стыковки со спайном (П-4):

| Было (локальный пресет ГИП) | Стало (код СОД) | Почему |
|---|---|---|
| `СХ` | `ПЗУ` | «Схема планировочной организации земельного участка» — §3.6 п. 2 |
| `ИО` | `ИОС` | «Сведения об инженерном оборудовании, сетях и системах» |
| `ТК` | `ТХ` | «Технологические решения» |
| `ВК` | `ИОС2` + `ИОС3` | `ВК` сливал два подраздела ПП № 87 (5.2 водоснабжение и 5.3 водоотведение): §8 Г3 требует разделить строку на две |

**`ВК` → две строки `ИОС2` и `ИОС3`, а не `ВС`/`ВО`.** §8 Г3 называет целевые
коды `ВС`/`ВО`, но с ред. 2.5 эти обозначения **кодами подразделов не
являются**: §0 (журнал изменений 2.5) прямо отменяет «старые обозначения
подразделов ИОС марками таблицы В.1 (`ЭС`, `ВС`, `ВО`, `ОВ`, `СС`, `ГС`)», а
§3.3/§3.2 задают коды подразделов как `ИОС1`…`ИОС6` (`parent_code='ИОС'`,
единственный источник схемы — `subsection_code()`). `ВС`/`ВО` — это `mark`
подразделов 5.2/5.3 в справочнике СОД, а `code` подраздела — `ИОС2`/`ИОС3`.
Переименование `ВК` → `ВС`/`ВО` создало бы ровно то нарушение П1, которое
миграция и устраняет, поэтому целевые коды — `ИОС2`/`ИОС3` (их же отдаёт К0-a
и К0-b, §3.2/§3.3). Отчёт по `ВК` — в логе `upgrade` (В10).

**Стадии РД миграция не касается:** `ВК`, `ЭОМ`, `ОВ`, `СС`, `ТХ` — законные
марки `RD_SECTION_CODES`, и переименовывать их у РД-проектов нельзя (это была
бы потеря смысла, а не приведение к словарю). Строки РД с кодами вне
справочника РД не трогаются и попадают в отчёт как диагностика.

**Отложено решением владельца (не реализовано сознательно).** Для `ЭОМ` и
`ПОД` контракт (§8 Г3) допускает «архивировать или маппить по решению» — выбор
не сделан, поэтому строки не меняются; в лог попадает их количество и адрес
вопроса. К ним же добавлены обнаруженные в данных коды `ЭС`, `ОВ`, `СС`, `ГС`
(старые `mark` подразделов ИОС, вне словаря кодов разделов): формально они в
списке §8 Г3 не названы, а по смыслу это тот же вопрос — «архивировать или
маппить на `ИОС1`/`ИОС4`/`ИОС5`/`ИОС6`». Самостоятельно такое решение не
принимается (`PENDING_DECISION` ниже — только перечень, не карта).

**Обратимость.** `upgrade` ведёт журнал `alembic_section_code_map` (таблица
самого Alembic: префикс `alembic_` исключён из autogenerate в `env.py`), где
для каждой затронутой строки записаны `old_code`, `old_name`, `new_code` и —
для разделённой строки — `created_section_id`. `downgrade` откатывает **ровно
эти** строки: возвращает код и наименование по журналу и удаляет созданную
копию. Строки, которые до миграции уже имели целевой код, откат не трогает
(их нет в журнале), поэтому цикл `upgrade → downgrade → upgrade` не теряет
данные. Копия `ИОС3` при откате удаляется только если на неё не ссылаются
факты ГИП и дисциплины участников — иначе она остаётся, а потеря считается и
пишется в лог до удаления (та же политика, что в `d0e1f2a3b4c5`).

**Идемпотентность.** Повторный `upgrade` (после `stamp`/ручного отката
ревизии) ничего не находит: исходных кодов в данных уже нет. Строка, у которой
целевой код в проекте уже существует, **не переименовывается** (иначе
нарушился бы `uq_project_sections_project_code`) — она остаётся как есть и
попадает в отчёт как пропущенная.

Revision ID: c4e6a8b0d2f4
Revises: f2c3d4e5f6a7
Create Date: 2026-12-15
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert as pg_insert

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c4e6a8b0d2f4"
down_revision: str | None = "f2c3d4e5f6a7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

logger = logging.getLogger("alembic.runtime.migration")

#: Стадии, чей словарь — ПД-справочник СОД (§3.3.1: у ПП своего справочника
#: нет, пресет ПП — подмножество ПД). Только для них применяется карта.
_PD_DICTIONARY_STAGES: frozenset[str] = frozenset({"PD", "PP"})

#: Одинарные переименования: исходный код ГИП → код СОД (§8 Г3, §3.6 п. 2).
RENAME_MAP: dict[str, str] = {
    "СХ": "ПЗУ",
    "ИО": "ИОС",
    "ТК": "ТХ",
}

#: Разделение одной строки на две: `ВК` → `ИОС2` (5.2 водоснабжение) и
#: `ИОС3` (5.3 водоотведение). Наименования — по справочнику подразделов СОД
#: (`PD_SECTIONS[4]['subsections']`, §3.2).
SPLIT_MAP: dict[str, tuple[tuple[str, str], ...]] = {
    "ВК": (
        ("ИОС2", "Подраздел 5.2. Система водоснабжения"),
        ("ИОС3", "Подраздел 5.3. Система водоотведения"),
    ),
}

#: Коды вне словаря СОД, судьба которых **не решена** (стоп-точка пакета):
#: контракт §8 Г3 допускает «архивировать или маппить по решению» для `ЭОМ` и
#: `ПОД`; `ЭС`/`ОВ`/`СС`/`ГС` — старые `mark` подразделов ИОС (`ВС`/`ВО` из той
#: же таблицы В.1), обнаруженные в данных живой БД. Здесь только перечень для
#: отчёта: **миграция их не трогает**.
PENDING_DECISION: tuple[str, ...] = ("ЭОМ", "ПОД", "ЭС", "ОВ", "СС", "ГС")

#: Справочники кодов СОД, вмороженные на дату ревизии (копия
#: `project_templates.PD_SECTION_CODES` / `RD_SECTION_CODES`, ред. 2.5):
#: нужны, чтобы отчёт показал, какие коды остались вне словаря **после**
#: миграции. Миграция не должна зависеть от будущих правок констант СОД.
_PD_CODES = frozenset(
    {
        "ПЗ",
        "ПЗУ",
        "АР",
        "КР",
        "ИОС",
        "ТХ",
        "ПОС",
        "ООС",
        "ПБ",
        "ТБЭ",
        "ОДИ",
        "СМ",
        "ИД",
        "ПО",
        "ТКР",
        "ЗС",
    }
)
_RD_CODES = frozenset(
    {
        "АР",
        "КР",
        "КЖ",
        "КМ",
        "ОВ",
        "ВК",
        "ЭОМ",
        "СПА",
        "СС",
        "АК",
        "ТХ",
        "АД",
        "ПЖ",
        "ЭВ",
        "ЭК",
        "НВ",
        "НК",
        "ГСН",
        "ГСВ",
        "ТС",
        "ЭН",
    }
)

# ---------- SQL ----------

_SECTIONS_SQL = sa.text(
    'SELECT ps.id, ps.project_id, ps.code, ps.name, ps."order", p.stage '
    "FROM project_sections ps "
    "JOIN projects p ON p.id = ps.project_id "
    'ORDER BY ps.project_id, ps."order", ps.code'
)

_SECTIONS_OF_PROJECTS_SQL = sa.text(
    'SELECT ps.id, ps.project_id, ps.code, ps.name, ps."order", p.stage '
    "FROM project_sections ps "
    "JOIN projects p ON p.id = ps.project_id "
    "WHERE ps.project_id = ANY(:project_ids) "
    'ORDER BY ps.project_id, ps."order", ps.code'
)

_UPDATE_CODE_SQL = sa.text(
    'UPDATE project_sections SET code = :code, name = :name, updated_at = now() '
    "WHERE id = :section_id"
)

_DELETE_SECTION_SQL = sa.text(
    "DELETE FROM project_sections WHERE id = :section_id"
)

#: Ссылки на код раздела и на саму строку: те же шесть мест, что в
#: `adapters/db/repositories/project_section_repo.py` (`REFERENCE_SOURCES`),
#: плюс дисциплины участника, которые снимаются каскадом при удалении строки.
_REFERENCES_SQL = sa.text(
    "SELECT "
    "(SELECT count(*) FROM backlog_items b "
    "   WHERE b.project_id = :project_id AND b.section_code = :code) "
    "+ (SELECT count(*) FROM tasks t "
    "   WHERE t.project_id = :project_id "
    "     AND (t.section_code = :code OR t.to_section_code = :code)) "
    "+ (SELECT count(*) FROM cross_tasks c "
    "   WHERE c.project_id = :project_id "
    "     AND (c.from_section_code = :code OR c.to_section_code = :code)) "
    "+ (SELECT count(*) FROM documents d "
    "   WHERE d.project_id = :project_id AND d.section_code = :code) "
    "+ (SELECT count(*) FROM release_stages r "
    "   WHERE r.project_id = :project_id "
    "     AND jsonb_exists(r.section_codes, :code)) "
    "+ (SELECT count(*) FROM project_member_sections ms "
    "   WHERE ms.project_section_id = :section_id)"
)

#: Журнал миграции: по строке на затронутый раздел. Таблица ведётся Alembic,
#: а не приложением, и исключена из autogenerate префиксом `alembic_`
#: (`alembic/env.py::include_object`), поэтому `alembic check` остаётся чистым.
_JOURNAL_TABLE = "alembic_section_code_map"

_CREATE_JOURNAL_SQL = sa.text(
    "CREATE TABLE IF NOT EXISTS alembic_section_code_map ("
    "  revision VARCHAR(32) NOT NULL,"
    "  section_id UUID NOT NULL,"
    "  project_id UUID NOT NULL,"
    "  old_code VARCHAR(50) NOT NULL,"
    "  old_name VARCHAR(255) NOT NULL,"
    '  old_order INTEGER NOT NULL,'
    "  new_code VARCHAR(50) NOT NULL,"
    "  created_section_id UUID NULL,"
    "  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),"
    "  PRIMARY KEY (revision, section_id)"
    ")"
)

_JOURNAL_EXISTS_SQL = sa.text(
    "SELECT to_regclass('alembic_section_code_map') IS NOT NULL"
)

_JOURNAL_ROWS_SQL = sa.text(
    "SELECT section_id, project_id, old_code, old_name, old_order, new_code,"
    " created_section_id FROM alembic_section_code_map"
    " WHERE revision = :revision ORDER BY project_id, old_code"
)

_journal = sa.table(
    _JOURNAL_TABLE,
    sa.column("revision", sa.String(32)),
    sa.column("section_id", sa.UUID(as_uuid=True)),
    sa.column("project_id", sa.UUID(as_uuid=True)),
    sa.column("old_code", sa.String(50)),
    sa.column("old_name", sa.String(255)),
    sa.column("old_order", sa.Integer()),
    sa.column("new_code", sa.String(50)),
    sa.column("created_section_id", sa.UUID(as_uuid=True)),
)

_project_sections = sa.table(
    "project_sections",
    sa.column("id", sa.UUID(as_uuid=True)),
    sa.column("project_id", sa.UUID(as_uuid=True)),
    sa.column("code", sa.String(50)),
    sa.column("name", sa.String(255)),
    sa.column("order", sa.Integer()),
)


def _dictionary_for_stage(stage: str | None) -> frozenset[str]:
    """Словарь кодов СОД для стадии проекта (RD — марки, иначе ПД)."""
    return _RD_CODES if (stage or "").strip().upper() == "RD" else _PD_CODES


def _is_subsection_code(code: str) -> bool:
    """Код подраздела ИОС (`ИОС1`…`ИОС6`), а не код словаря разделов.

    Коды подразделов — производные от кода раздела и номера подраздела
    (§3.3.1), в `PD_SECTION_CODES` их нет и быть не должно. `project_sections`
    плоская, поэтому строки подразделов в ней живут, и в отчёт «вне словаря»
    они попадать не должны: это не нарушение, а законные строки снимка К0-a.
    """
    return code.startswith("ИОС") and code[3:].isdigit()


def _journal_rows(bind: sa.Connection) -> list[dict[str, Any]]:
    """Записи журнала текущей ревизии."""
    return [
        {
            "section_id": row[0],
            "project_id": row[1],
            "old_code": row[2],
            "old_name": row[3],
            "old_order": row[4],
            "new_code": row[5],
            "created_section_id": row[6],
        }
        for row in bind.execute(_JOURNAL_ROWS_SQL, {"revision": revision}).all()
    ]


def _record_journal(bind: sa.Connection, row: dict[str, Any]) -> None:
    """Записать в журнал одну затронутую строку (для обратимого отката)."""
    bind.execute(
        pg_insert(_journal),
        [
            {
                "revision": revision,
                "section_id": row["section_id"],
                "project_id": row["project_id"],
                "old_code": row["old_code"],
                "old_name": row["old_name"],
                "old_order": row["old_order"],
                "new_code": row["new_code"],
                "created_section_id": row.get("created_section_id"),
            }
        ],
    )


def _new_section_id() -> Any:
    """Новый UUID строки-копии (без ORM: миграция работает на SQL)."""
    return uuid.uuid4()


def _apply_code_map(
    bind: sa.Connection,
    project_ids: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """Применить карту кодов; вернуть счётчики отчёта (В10).

    Правила:

    - карта применяется только к проектам стадий `PD`/`PP` (ПД-справочник);
    - строка с исходным кодом переименовывается, если целевого кода в проекте
      ещё нет; иначе пропускается (уникальность `(project_id, code)`);
    - `ВК` разделяется на `ИОС2` + `ИОС3`: существующая строка получает
      `ИОС2`, рядом вставляется `ИОС3` с тем же `order` (сортировка идёт по
      `order, code`, поэтому пара стоит подряд), имена — из справочника
      подразделов СОД;
    - строки с уже целевыми кодами не трогаются вообще.

    Args:
        bind: Соединение миграции.
        project_ids: Ограничить обработку этими проектами (`None` — все
            проекты БД; сужение используется тестом, чтобы прогон был
            локальным и не зависел от живых данных).

    Returns:
        Счётчики: `renamed` (по коду), `split` (по коду), `skipped`,
        `already_target`, `pending` (по коду), `outside_dictionary`.
    """
    report: dict[str, Any] = {
        "renamed": {},
        "split": {},
        "skipped": {},
        "already_target": 0,
        "pending": {},
        "outside_dictionary": {},
        "subsections": 0,
        "projects": set(),
    }

    rows = _section_rows(bind, project_ids)
    by_project: dict[Any, list[Any]] = {}
    for row in rows:
        by_project.setdefault(row[1], []).append(row)

    for project_id, project_rows in by_project.items():
        stage = (project_rows[0][5] or "").strip().upper()
        codes = {row[2] for row in project_rows}
        if stage not in _PD_DICTIONARY_STAGES:
            continue
        report["projects"].add(project_id)
        report["already_target"] += len(codes & _PD_CODES)

        for source, target in RENAME_MAP.items():
            if source not in codes:
                continue
            if target in codes:
                report["skipped"][source] = (
                    report["skipped"].get(source, 0) + 1
                )
                logger.warning(
                    "Коды разделов: %s не переименован в %s (проект %s): "
                    "целевой код уже есть в проекте — строка оставлена как есть",
                    source,
                    target,
                    project_id,
                )
                continue
            section = next(row for row in project_rows if row[2] == source)
            bind.execute(
                _UPDATE_CODE_SQL,
                {"code": target, "name": section[3], "section_id": section[0]},
            )
            _record_journal(
                bind,
                {
                    "section_id": section[0],
                    "project_id": project_id,
                    "old_code": source,
                    "old_name": section[3],
                    "old_order": section[4],
                    "new_code": target,
                },
            )
            codes.discard(source)
            codes.add(target)
            report["renamed"][source] = report["renamed"].get(source, 0) + 1

        for source, targets in SPLIT_MAP.items():
            if source not in codes:
                continue
            target_codes = {code for code, _ in targets}
            if target_codes & codes:
                report["skipped"][source] = (
                    report["skipped"].get(source, 0) + 1
                )
                logger.warning(
                    "Коды разделов: %s не разделён (проект %s): целевой код "
                    "%s уже есть в проекте — строка оставлена как есть",
                    source,
                    project_id,
                    sorted(target_codes & codes),
                )
                continue
            section = next(row for row in project_rows if row[2] == source)
            first_code, first_name = targets[0]
            bind.execute(
                _UPDATE_CODE_SQL,
                {
                    "code": first_code,
                    "name": first_name,
                    "section_id": section[0],
                },
            )
            created_id = _new_section_id()
            bind.execute(
                pg_insert(_project_sections),
                [
                    {
                        "id": created_id,
                        "project_id": project_id,
                        "code": targets[1][0],
                        "name": targets[1][1],
                        "order": section[4],
                    }
                ],
            )
            _record_journal(
                bind,
                {
                    "section_id": section[0],
                    "project_id": project_id,
                    "old_code": source,
                    "old_name": section[3],
                    "old_order": section[4],
                    "new_code": first_code,
                    "created_section_id": created_id,
                },
            )
            codes.discard(source)
            codes.update(target_codes)
            report["split"][source] = report["split"].get(source, 0) + 1

    # Отчёт «что осталось вне словаря СОД»: по всем обработанным проектам,
    # после миграции. Строки подразделов (`ИОС1`…`ИОС6`) — не «вне словаря»:
    # их коды выводятся из справочника подразделов, а не из словаря разделов.
    for row in _section_rows(bind, project_ids):
        stage = (row[5] or "").strip().upper()
        if row[2] in _dictionary_for_stage(stage):
            continue
        if _is_subsection_code(row[2]):
            report["subsections"] += 1
            continue
        key = f"{stage or '?'}:{row[2]}"
        report["outside_dictionary"][key] = (
            report["outside_dictionary"].get(key, 0) + 1
        )
        if row[2] in PENDING_DECISION:
            report["pending"][row[2]] = report["pending"].get(row[2], 0) + 1
    report["projects"] = len(report["projects"])
    return report


def _section_rows(
    bind: sa.Connection,
    project_ids: Sequence[Any] | None,
) -> list[Any]:
    """Строки разделов со стадией проекта; `None` — вся таблица."""
    if project_ids is None:
        return list(bind.execute(_SECTIONS_SQL).all())
    if not project_ids:
        return []
    return list(
        bind.execute(
            _SECTIONS_OF_PROJECTS_SQL, {"project_ids": list(project_ids)}
        ).all()
    )


def _revert_code_map(
    bind: sa.Connection,
    project_ids: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """Откатить карту по журналу; вернуть счётчики отчёта.

    Возвращаются код и наименование из журнала. Созданная разделением копия
    (`created_section_id`) удаляется, только если на неё не ссылаются факты ГИП
    и дисциплины участников; иначе она остаётся (данные важнее симметрии), а
    потеря считается и пишется в лог до удаления.

    Args:
        bind: Соединение миграции.
        project_ids: Ограничить откат этими проектами (`None` — вся БД).

    Returns:
        Счётчики: `restored`, `deleted`, `kept_referenced`, `skipped`.
    """
    report: dict[str, Any] = {
        "restored": 0,
        "deleted": 0,
        "kept_referenced": 0,
        "skipped": 0,
    }
    for row in _journal_rows(bind):
        if project_ids is not None and row["project_id"] not in set(project_ids):
            continue
        created_id = row["created_section_id"]
        created_code = SPLIT_MAP[row["old_code"]][1][0] if created_id else None
        if created_id is not None:
            references = int(
                bind.execute(
                    _REFERENCES_SQL,
                    {
                        "project_id": row["project_id"],
                        "code": created_code,
                        "section_id": created_id,
                    },
                ).scalar()
                or 0
            )
            if references:
                report["kept_referenced"] += 1
                logger.warning(
                    "Откат кодов разделов: строка %s (из %s) используется "
                    "фактами ГИП или дисциплинами участников (%d ссылок) — "
                    "оставлена, раздел не слит",
                    created_code,
                    row["old_code"],
                    references,
                )
            else:
                bind.execute(_DELETE_SECTION_SQL, {"section_id": created_id})
                report["deleted"] += 1

        existing = bind.execute(
            sa.text(
                "SELECT 1 FROM project_sections WHERE project_id = :project_id "
                "AND code = :code AND id <> :section_id LIMIT 1"
            ),
            {
                "project_id": row["project_id"],
                "code": row["old_code"],
                "section_id": row["section_id"],
            },
        ).first()
        if existing is not None:
            report["skipped"] += 1
            logger.warning(
                "Откат кодов разделов: %s (проект %s) не восстановлен — "
                "исходный код уже занят другой строкой",
                row["old_code"],
                row["project_id"],
            )
            continue
        bind.execute(
            _UPDATE_CODE_SQL,
            {
                "code": row["old_code"],
                "name": row["old_name"],
                "section_id": row["section_id"],
            },
        )
        bind.execute(
            sa.text(
                'UPDATE project_sections SET "order" = :order '
                "WHERE id = :section_id"
            ),
            {"order": row["old_order"], "section_id": row["section_id"]},
        )
        report["restored"] += 1
    return report


def _log_report(report: dict[str, Any], *, rollback: bool = False) -> None:
    """Напечатать отчёт В10 одной пачкой строк в лог миграции."""
    if rollback:
        logger.info(
            "Откат кодов разделов: восстановлено %d, удалено копий %d, "
            "оставлено из-за ссылок %d, пропущено %d",
            report["restored"],
            report["deleted"],
            report["kept_referenced"],
            report["skipped"],
        )
        return
    logger.info(
        "Коды разделов приведены к СОД (Г3, В10): проектов обработано %d, "
        "переименовано %d, разделено %d, пропущено %d, уже целевых строк %d",
        report["projects"],
        sum(report["renamed"].values()),
        sum(report["split"].values()),
        sum(report["skipped"].values()),
        report["already_target"],
    )
    for source, count in sorted(report["renamed"].items()):
        logger.info("  %s -> %s: %d строк", source, RENAME_MAP[source], count)
    for source, count in sorted(report["split"].items()):
        targets = " + ".join(code for code, _ in SPLIT_MAP[source])
        logger.info("  %s -> %s: %d строк (создано копий %d)",
                    source, targets, count, count)
    for source, count in sorted(report["skipped"].items()):
        logger.warning("  %s: %d строк пропущено (целевой код занят)", source, count)
    remaining = report["outside_dictionary"]
    logger.info(
        "  строки подразделов ИОС (%s…): %d — вне словаря разделов по "
        "построению (§3.3.1), нарушением не считаются",
        "ИОС1",
        report["subsections"],
    )
    if remaining:
        logger.warning(
            "Вне словаря СОД осталось %d строк: %s",
            sum(remaining.values()),
            ", ".join(f"{code}={count}" for code, count in sorted(remaining.items())),
        )
        pending = report["pending"]
        if pending:
            logger.warning(
                "Ожидают решения владельца (§8 Г3, В10): %s — архивировать "
                "или маппить; миграция их не меняла",
                ", ".join(f"{code}={count}" for code, count in sorted(pending.items())),
            )
    else:
        logger.info("Вне словаря СОД строк не осталось")


def upgrade() -> None:
    """Привести коды `project_sections` к СОД по явной карте (§8 Г3)."""
    bind = op.get_bind()
    bind.execute(_CREATE_JOURNAL_SQL)
    report = _apply_code_map(bind)
    _log_report(report)


def downgrade() -> None:
    """Вернуть коды по журналу миграции (точный обратный ход).

    Если журнала нет (ревизия накатывалась до появления журнала), откат ничего
    не меняет и предупреждает в логе: «не тронуть» предпочтительнее «испортить».
    """
    bind = op.get_bind()
    if not bind.execute(_JOURNAL_EXISTS_SQL).scalar():
        logger.warning(
            "Откат кодов разделов: журнал %s не найден — данные не меняются",
            _JOURNAL_TABLE,
        )
        return
    report = _revert_code_map(bind)
    _log_report(report, rollback=True)
    bind.execute(sa.text(f"DROP TABLE IF EXISTS {_JOURNAL_TABLE}"))
