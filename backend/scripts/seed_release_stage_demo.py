"""Идемпотентный seed демо-данных релиз-этапа (шаг 5.3).

Эндпоинтов создания этапа/вех/элементов нет (решение владельца №6), поэтому
демо-данные для страницы `ReleaseStagePage` готовятся скриптом.

Запуск из корня репозитория::

    .venv\\Scripts\\python.exe -m backend.scripts.seed_release_stage_demo

Повторный запуск не создаёт дубликатов: проект ищется по фиксированному
`code`, этап — по `spine_external_id`, вехи и элементы — по формулировке.
Вывод — через `logging` (без `print`).
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date
from decimal import Decimal

from backend.src.adapters.db.repositories.backlog_item_repo import (
    SqlAlchemyBacklogItemRepository,
)
from backend.src.adapters.db.repositories.project_repo import (
    SqlAlchemyProjectRepository,
)
from backend.src.adapters.db.repositories.release_stage_milestone_repo import (
    SqlAlchemyReleaseStageMilestoneRepository,
)
from backend.src.adapters.db.repositories.release_stage_repo import (
    SqlAlchemyReleaseStageRepository,
)
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.domain.entities.backlog_item import BacklogItem
from backend.src.domain.entities.project import Project
from backend.src.domain.entities.release_stage import ReleaseStage
from backend.src.domain.entities.release_stage_milestone import (
    ReleaseStageMilestone,
)
from backend.src.domain.value_objects.enums import (
    BacklogItemState,
    MilestoneType,
    ReleaseStageStatus,
    StageType,
)

logger = logging.getLogger(__name__)

DEMO_PROJECT_CODE = "GIP-DEMO-530"
DEMO_PROJECT_NAME = "Демо-проект (шаг 5.3)"
DEMO_STAGE_NAME = "Демо-этап ПД (шаг 5.3)"
DEMO_STAGE_EXTERNAL_ID = "gip-demo-stage-530"

DEMO_MILESTONES: tuple[tuple[str, MilestoneType, date], ...] = (
    ("Приёмка раздела АР", MilestoneType.ACCEPTANCE, date(2026, 5, 20)),
    ("Приёмка раздела КР", MilestoneType.ACCEPTANCE, date(2026, 6, 10)),
    ("Экспертиза ПД", MilestoneType.EXPERTISE, date(2026, 6, 30)),
)

DEMO_ITEMS: tuple[tuple[str, str, str, int], ...] = (
    ("Разработка архитектурных решений (АР)", "АР", "320.00", 1),
    ("Разработка конструктивных решений (КР)", "КР", "480.00", 1),
    ("Разработка раздела ОВ", "ОВ", "160.00", 2),
    ("Сводный план сетей", "СП", "80.00", 3),
)


async def seed(session) -> dict[str, int]:
    """Создать недостающие демо-объекты; вернуть счётчики созданного."""
    created = {"project": 0, "stage": 0, "milestones": 0, "items": 0}

    project_repo = SqlAlchemyProjectRepository(session)
    stage_repo = SqlAlchemyReleaseStageRepository(session)
    milestone_repo = SqlAlchemyReleaseStageMilestoneRepository(session)
    backlog_repo = SqlAlchemyBacklogItemRepository(session)

    projects = await project_repo.get_all(limit=1000)
    project = next(
        (p for p in projects if p.code == DEMO_PROJECT_CODE), None
    )
    if project is None:
        project = await project_repo.save(
            Project(
                name=DEMO_PROJECT_NAME,
                code=DEMO_PROJECT_CODE,
                stage=StageType.PD,
            )
        )
        created["project"] = 1
        logger.info("Создан проект %s", DEMO_PROJECT_CODE)

    stage = await stage_repo.get_by_spine_external_id(
        DEMO_STAGE_EXTERNAL_ID
    )
    if stage is None:
        stage = next(
            (
                s
                for s in await stage_repo.list_by_project(project.id)
                if s.name == DEMO_STAGE_NAME
            ),
            None,
        )
    if stage is None:
        stage = await stage_repo.save(
            ReleaseStage(
                project_id=project.id,
                name=DEMO_STAGE_NAME,
                stage=StageType.PD,
                status=ReleaseStageStatus.IN_PROGRESS,
                planned_start_date=date(2026, 1, 15),
                planned_end_date=date(2026, 6, 30),
                section_codes=["АР", "КР", "ОВ", "СП"],
                spine_external_id=DEMO_STAGE_EXTERNAL_ID,
            )
        )
        created["stage"] = 1
        logger.info("Создан релиз-этап %s", stage.id)
    elif stage.spine_external_id != DEMO_STAGE_EXTERNAL_ID:
        # Идентификатор обмена не переписываем у существующего этапа.
        logger.info(
            "Этап уже существует со своим spine_external_id=%s",
            stage.spine_external_id,
        )

    existing_milestones = {
        m.formulation for m in await milestone_repo.list_by_stage(stage.id)
    }
    for formulation, milestone_type, planned_date in DEMO_MILESTONES:
        if formulation in existing_milestones:
            continue
        await milestone_repo.save(
            ReleaseStageMilestone(
                release_stage_id=stage.id,
                formulation=formulation,
                milestone_type=milestone_type,
                planned_date=planned_date,
            )
        )
        created["milestones"] += 1

    existing_items = {
        item.formulation
        for item in await backlog_repo.list_by_stage(stage.id)
    }
    for order_index, (formulation, section, hours, priority) in enumerate(
        DEMO_ITEMS, start=1
    ):
        if formulation in existing_items:
            continue
        await backlog_repo.save(
            BacklogItem(
                project_id=project.id,
                release_stage_id=stage.id,
                formulation=formulation,
                estimate_norm_hours=Decimal(hours),
                priority=priority,
                order_index=order_index,
                state=BacklogItemState.READY,
                section_code=section,
            )
        )
        created["items"] += 1

    return created


async def main() -> None:
    """Точка входа: seed в одной транзакции."""
    async with AsyncSessionLocal() as session:
        async with session.begin():
            created = await seed(session)
    logger.info(
        "Seed демо-этапа завершён: проект=%d, этап=%d, вехи=%d, элементы=%d",
        created["project"],
        created["stage"],
        created["milestones"],
        created["items"],
    )


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    asyncio.run(main())
