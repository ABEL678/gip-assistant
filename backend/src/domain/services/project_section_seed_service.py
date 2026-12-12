"""Сид разделов проекта (подзадача R1.5).

Отвечает на вопрос «как в проекте появляются разделы» (план
`_analysis/plan_roles_v3.md`, §4.3 и §5 R1.5):

- **новый проект** получает пресет по паре «стадия + тип объекта» сразу при
  создании (`routes/projects.py` → `ensure_project_sections`, пресет —
  `preset_for`); пресет — зеркало СОД (контракт §8 Г1/Г2), состав по умолчанию
  выбирается стадией, пока тип объекта не пришёл из СОД pull'ом К0-a.
  В `project_sections` пишутся только строки **верхнего уровня**: строки
  подразделов ИОС (`parent_code='ИОС'`) появятся здесь вместе с колонкой
  `parent_code` (шаг Г5), до этого они живут в зеркале пресета и приходят в
  проект снимком К0-a;
- **существующий проект** добирает пресет и все коды, которые уже
  использованы фактами (`list_fact_codes`), — иначе код «вне пресета»
  остался бы без раздела и стал бы «сиротой» после составных FK ревизии M4;
- **повторный запуск идемпотентен**: создаются только отсутствующие коды,
  а ручные правки разделов (`name`, `order`) **не затираются** — сид не
  обновляет существующие строки, только добавляет недостающие. Это и есть
  выбранное поведение идемпотентности (проверено тестом
  `test_rerun_keeps_manual_rename_and_order`);
- **`apply=False`** — режим `--dry-run` скрипта: план считается, БД не
  трогается.

Домен без I/O: всё через порт `ProjectSectionRepository`.

Расширение справочника внешним вводом (импорт Excel, приём К1) — отдельное
осознанное исключение из правила П-4 и реализуется там, где приходят данные;
сид — механизм стартового набора, а не импорт.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from uuid import UUID

from backend.src.domain.entities.project_section import ProjectSection
from backend.src.domain.ports.repositories import ProjectSectionRepository
from backend.src.domain.value_objects.section_presets import (
    DEFAULT_SECTION_PRESET,
    SectionPreset,
    preset_top_level,
)


@dataclass(frozen=True)
class SectionSeedResult:
    """Итог сида разделов (счётчики для лога и отчёта).

    Attributes:
        created: Сколько разделов реально создано (`0` при `apply=False`).
        planned: Сколько разделов нужно создать (совпадает с `created` при
            применении; в режиме плана показывает объём работы).
        existing: Сколько разделов уже было в проекте (не тронуты).
        created_outside_preset: Сколько создаваемых кодов пришло из фактов,
            а не из пресета (для строки отчёта «создано разделов вне пресета»).
        codes_created: Коды созданных (или запланированных) разделов.
        applied: `False` — режим плана (`--dry-run`), БД не менялась.
    """

    created: int
    planned: int
    existing: int
    created_outside_preset: int
    codes_created: tuple[str, ...]
    applied: bool


@dataclass(frozen=True)
class _PendingSection:
    """Раздел к созданию: код, название и порядок."""

    code: str
    name: str
    order: int


async def ensure_project_sections(
    section_repo: ProjectSectionRepository,
    project_id: UUID,
    preset: Iterable[SectionPreset] = DEFAULT_SECTION_PRESET,
    *,
    include_fact_codes: bool = True,
    apply: bool = True,
) -> SectionSeedResult:
    """Довести справочник разделов проекта до пресета и фактических кодов.

    Args:
        section_repo: Порт репозитория разделов.
        project_id: Проект-владелец.
        preset: Стартовый набор (по умолчанию — ПД-пресет нелинейного
            объекта: 19 строк зеркала СОД, из них 13 разделов верхнего
            уровня). В `project_sections` пишутся только строки верхнего
            уровня (`preset_top_level`): колонки `parent_code` в таблице нет
            до шага Г5, поэтому строки подразделов ИОС приходят в проект
            снимком К0-a из СОД, а не сидом.
        include_fact_codes: Добавлять коды, уже использованные фактами
            (`False` — только пресет; используется при проверках и в тестах).
        apply: `False` — только посчитать план, ничего не писать.

    Returns:
        `SectionSeedResult` со счётчиками. Существующие разделы не
        изменяются: повторный запуск после переименования или смены порядка
        не откатывает правки и не создаёт дублей.
    """
    # Плоская `project_sections` до Г5: только строки верхнего уровня, `order`
    # перенумерован в 1…n (в снимке К0-b за разделом `ИОС` идут подразделы).
    preset_rows = preset_top_level(preset)
    existing_sections = await section_repo.list_by_project(project_id)
    existing_codes = {section.code for section in existing_sections}

    fact_codes: list[str] = []
    if include_fact_codes:
        fact_codes = [
            code
            for code in await section_repo.list_fact_codes(project_id)
            if code
        ]

    pending: list[_PendingSection] = [
        _PendingSection(code=row.code, name=row.name, order=row.order)
        for row in preset_rows
        if row.code not in existing_codes
    ]

    # Коды фактов, которых нет ни в пресете, ни в проекте: `name = code` и
    # порядок в конец состава (правило внешнего ввода, §2.3 плана).
    known_codes = existing_codes | {row.code for row in preset_rows}
    next_order = max(
        [section.order for section in existing_sections]
        + [row.order for row in preset_rows]
        + [0]
    )
    outside_preset: list[_PendingSection] = []
    for code in fact_codes:
        if code in known_codes:
            continue
        known_codes.add(code)
        next_order += 1
        outside_preset.append(_PendingSection(code=code, name=code, order=next_order))
    pending.extend(outside_preset)

    created_codes: tuple[str, ...] = tuple(item.code for item in pending)
    if apply:
        for item in pending:
            await section_repo.save(
                ProjectSection(
                    project_id=project_id,
                    code=item.code,
                    name=item.name,
                    order=item.order,
                )
            )

    return SectionSeedResult(
        created=len(created_codes) if apply else 0,
        planned=len(created_codes),
        existing=len(existing_sections),
        created_outside_preset=len(outside_preset),
        codes_created=created_codes,
        applied=apply,
    )
