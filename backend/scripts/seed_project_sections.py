"""Идемпотентный сид разделов проекта (подзадача R1.5).

Стартовый набор разделов — **зеркало пресетов СОД** (контракт спайна ред. 2.5,
§3.3/§3.3.1, шаг Г1): набор выбирается парой «стадия + тип объекта» проекта,
как К0-b. Размеры: ПП — 5 кодов, ПД — 13 (линейный объект — 10), РД — 10
(жилой) / 11 (общественный, производственный) / 2 (линейный). Тип объекта у
проекта приходит из СОД pull'ом К0-a; пока он `NULL`, берётся пресет стадии по
умолчанию (ПД — 13, РД — 11, ПП — 5). Пресет можно задать принудительно.

Запуск из корня репозитория::

    .venv\\Scripts\\python.exe -m backend.scripts.seed_project_sections --project <id|code>
    .venv\\Scripts\\python.exe -m backend.scripts.seed_project_sections --all --dry-run

Повторный запуск дублей не создаёт и **не затирает** ручные правки разделов
(`name`, `order`): создаются только отсутствующие коды, а коды, уже
использованные фактами проекта (элементы состава, задачи, задания смежникам,
документы, релиз-этапы), добавляются разделом `name = code` в конец состава.

Вывод — через `logging` (без `print`).
"""

from __future__ import annotations

import argparse
import asyncio
import logging
from uuid import UUID

from backend.src.adapters.db.repositories.project_repo import (
    SqlAlchemyProjectRepository,
)
from backend.src.adapters.db.repositories.project_section_repo import (
    SqlAlchemyProjectSectionRepository,
)
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.domain.entities.project import Project
from backend.src.domain.services.project_section_seed_service import (
    SectionSeedResult,
    ensure_project_sections,
)
from backend.src.domain.value_objects.enums import UnknownStageError
from backend.src.domain.value_objects.section_presets import (
    PD_PRESET_NONLINEAR_19,
    PP_PRESET_11,
    RD_PRESET_11,
    SectionPreset,
    preset_for,
)

logger = logging.getLogger(__name__)

# Доступные значения `--preset`.
PRESET_CHOICES: dict[str, str] = {
    "auto": (
        "как К0-b — по паре «стадия + тип объекта» проекта "
        "(PP — ПП, PD — ПД, RD — РД)"
    ),
    "pp": "ПП-пресет (5 разделов верхнего уровня), независимо от стадии",
    "pd": (
        "ПД-пресет нелинейного объекта (13 разделов верхнего уровня), "
        "независимо от стадии"
    ),
    "rd": "РД-пресет (11 марок), независимо от стадии",
}


def _resolve_preset(name: str, project: Project) -> tuple[SectionPreset, ...]:
    """Пресет по ключу `--preset`: `auto` — пара «стадия + тип объекта».

    Возвращается полное зеркало пресета (у ПД-нелинейного и ПП — со строками
    подразделов К0-b); в `project_sections` из него попадут только строки
    верхнего уровня — фильтрацию делает `ensure_project_sections`
    (`preset_top_level`), потому что колонки `parent_code` в таблице нет до Г5.
    """
    if name == "pp":
        return PP_PRESET_11
    if name == "pd":
        return PD_PRESET_NONLINEAR_19
    if name == "rd":
        return RD_PRESET_11
    return preset_for(project.stage, project.object_type)


async def _find_project(session, ref: str) -> Project | None:
    """Проект по UUID или по коду (`projects.code`).

    Дефект стадии строки не рвёт прогон: проект пропускается с предупреждением
    (`--all` обрабатывает остальные), потому что починка строки — ручная
    операция в БД (аудит Г12, S-1).
    """
    project_repo = SqlAlchemyProjectRepository(session)
    try:
        project_id = UUID(ref)
    except ValueError:
        projects = await project_repo.get_all(limit=10_000)
        return next((p for p in projects if p.code == ref), None)
    try:
        return await project_repo.get_by_id(project_id)
    except UnknownStageError as err:
        logger.warning(
            "проект %s: стадия не читается (%r) — пропущен; "
            "укажите --preset явно или почините строку в БД",
            ref,
            err.value,
        )
        return None


def _log_result(label: str, result: SectionSeedResult) -> None:
    """Строка отчёта по одному проекту (без `print`)."""
    logger.info(
        "%s: существовало=%d, создано=%d%s, вне пресета=%d, режим=%s",
        label,
        result.existing,
        result.created,
        f" (план {result.planned})" if not result.applied else "",
        result.created_outside_preset,
        "план (--dry-run)" if not result.applied else "применено",
    )
    if result.codes_created:
        logger.info("%s: коды — %s", label, ", ".join(result.codes_created))


async def seed(
    *,
    project_refs: list[str],
    all_projects: bool,
    preset_name: str,
    dry_run: bool,
) -> int:
    """Наполнить разделы указанных проектов; вернуть число обработанных."""
    processed = 0
    async with AsyncSessionLocal() as session:
        async with session.begin():
            section_repo = SqlAlchemyProjectSectionRepository(session)
            if all_projects:
                projects = await SqlAlchemyProjectRepository(session).get_all(
                    limit=10_000
                )
            else:
                projects = []
                for ref in project_refs:
                    project = await _find_project(session, ref)
                    if project is None:
                        logger.warning("Проект не найден: %s", ref)
                        continue
                    projects.append(project)

            for project in projects:
                # Строка с нечитаемой стадией (дефект данных, аудит Г12 S-1):
                # `--preset auto` не должен молча подставлять ПД-пресет —
                # это была бы подмена значения стадии. Проект пропускается с
                # предупреждением, остальные обрабатываются (`--all` не рвётся).
                if preset_name == "auto" and project.stage is None:
                    logger.warning(
                        "%s: стадия не читается (%r) — пропущен; "
                        "укажите --preset явно или почините строку в БД",
                        project.code,
                        project.stage_raw,
                    )
                    continue
                result = await ensure_project_sections(
                    section_repo,
                    project.id,
                    _resolve_preset(preset_name, project),
                    apply=not dry_run,
                )
                _log_result(f"{project.code}", result)
                processed += 1
    return processed


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Идемпотентный сид разделов проекта "
            f"(пресет по стадии: {', '.join(sorted(PRESET_CHOICES))})"
        )
    )
    parser.add_argument(
        "--project",
        action="append",
        default=[],
        metavar="ID|CODE",
        help="Проект по UUID или коду; можно повторять",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Обработать все проекты (существующие получают пресет и фактические коды)",
    )
    parser.add_argument(
        "--preset",
        choices=sorted(PRESET_CHOICES),
        default="auto",
        help="Какой пресет применять (по умолчанию auto — по стадии проекта)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Только показать план, ничего не менять",
    )
    args = parser.parse_args(argv)
    if not args.all and not args.project:
        parser.error("укажите --project <ID|CODE> (можно повторять) или --all")
    return args


async def main(argv: list[str] | None = None) -> int:
    """Точка входа: один проход по целям в одной транзакции."""
    args = _parse_args(argv)
    processed = await seed(
        project_refs=args.project,
        all_projects=args.all,
        preset_name=args.preset,
        dry_run=args.dry_run,
    )
    logger.info("Сид разделов завершён: проектов обработано=%d", processed)
    return processed


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    asyncio.run(main())
