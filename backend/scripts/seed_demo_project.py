"""Идемпотентный сид демо-данных для сквозного прогона К3 (ГИП-сторона).

Зачем: живой прогон К3 (`reports/live_k3_e2e.md`, «Сид ГИП») требовал ручной
подготовки — пользователь ГИП, проект `DEMO-2026`, 13 разделов, членство и
**два этапа**. Этапы создавались только доменными сущностями и репозиториями
временным скриптом (`_tmp/k3e2e/seed_stages.py`): маршрута создания этапа в
ГИП нет (решение владельца №6, докстринг `seed_release_stage_demo.py`).
Из-за этого следующий прогон начинался не с нуля, а с ручной набивки данных,
и результат прогона не воспроизводился.

Этот скрипт делает ту же подготовку **командой в репозитории**:

* пользователь-ГИП по `email` (создаётся, если его нет);
* проект по коду (по умолчанию `DEMO-2026`) через доменный
  `ProjectService.create_project` — вместе с членством владельца
  `role_in_project='gip'` (правило П-1: двойная запись владельца);
* стартовый набор разделов — тем же доменным сервисом
  `ensure_project_sections`, что и роут `POST /api/projects` (пресет по паре
  «стадия + тип объекта», как К0-b), с ограничением числа разделов;
* релиз-этапы (по умолчанию два: A — с областью разделов, B — без области),
  как в отчёте живого прогона.

Повторный запуск **идемпотентен**: каждый объект ищется по своему
естественному ключу — пользователь по `email`, проект по `code`, разделы по
паре `(project_id, code)`, членство по паре `(project_id, user_id)`, этап по
`spine_external_id` (резерв — по названию внутри проекта; резерв нужен
потому, что ручной прогон создавал этапы без идентификатора обмена).
Найденные объекты **не перезаписываются**: скрипт ничего не удаляет и не
приводит существующие строки к целевым значениям — правки человека в
dev-базе остаются как есть. Поэтому `--reset`-семантики нет: демо-данные
живут рядом с остальными данными базы.

Использование (из корня, с активированным .venv)::

    .venv\\Scripts\\python.exe -m backend.scripts.seed_demo_project
    .venv\\Scripts\\python.exe -m backend.scripts.seed_demo_project \\
        --project-code DEMO-2026 --sections 5 --stages 1 \\
        --stage-section-scope "АР,КР,ОВ"
    .venv\\Scripts\\python.exe -m backend.scripts.seed_demo_project --stages 0

`--sections` без значения — весь пресет стадии (для ПД это 13 разделов
верхнего уровня). `--stages 0` — проект без этапов. Роль пользователя по
умолчанию **не меняется** (чужую учётку скрипт не трогает); поднять роль до
`GIP` можно явным флагом `--grant-role`.

Вывод — через `logging` (по правилу проекта без `print`): в конце печатается
сводка «создано / уже было» с идентификаторами для следующего шага прогона.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
from dataclasses import dataclass, field
from datetime import date
from uuid import UUID

from backend.src.adapters.db.repositories import (
    SqlAlchemyProjectMemberRepository,
    SqlAlchemyProjectRepository,
    SqlAlchemyProjectSectionRepository,
    SqlAlchemyReleaseStageRepository,
    SqlAlchemyUserRepository,
)
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.entities.release_stage import ReleaseStage
from backend.src.domain.entities.user import User
from backend.src.domain.ports.repositories import (
    ProjectMemberRepository,
    ProjectRepository,
    ProjectSectionRepository,
    ReleaseStageRepository,
    UserRepository,
)
from backend.src.domain.services.project_section_seed_service import (
    ensure_project_sections,
)
from backend.src.domain.services.project_service import ProjectService
from backend.src.domain.value_objects.enums import (
    ProjectMemberRole,
    ReleaseStageStatus,
    StageType,
    UserRole,
)
from backend.src.domain.value_objects.section_presets import (
    preset_for,
    preset_top_level,
)

logger = logging.getLogger(__name__)

#: Код демо-проекта живого прогона К3 (отчёт `reports/live_k3_e2e.md`).
DEFAULT_PROJECT_CODE = "DEMO-2026"
#: Название из того же прогона: проект, созданный ручным `POST /api/projects`.
DEFAULT_PROJECT_NAME = "Демо-проект ЖК Солнечный (ГИП)"
#: Пользователь-ГИП прогона: по нему же писался `bootstrap_admin --role GIP`.
DEFAULT_GIP_EMAIL = "k3-e2e-gip@example.com"
DEFAULT_GIP_NAME = "ГИП (демо К3)"
#: Область разделов этапа A живого прогона.
DEFAULT_STAGE_SCOPE: tuple[str, ...] = ("АР", "КР")

PROJECT_SECTION_SEED_KEYS: tuple[str, ...] = (
    "user",
    "project",
    "membership",
    "sections",
    "stages",
)


@dataclass(frozen=True)
class SeedOptions:
    """Параметры сида (всё, что раньше было константами ручного прогона)."""

    project_code: str = DEFAULT_PROJECT_CODE
    project_name: str = DEFAULT_PROJECT_NAME
    project_stage: StageType = StageType.PD
    #: `None` — весь пресет стадии (ПД — 13 разделов верхнего уровня).
    section_count: int | None = None
    gip_email: str = DEFAULT_GIP_EMAIL
    gip_name: str = DEFAULT_GIP_NAME
    #: Сколько релиз-этапов создать: 0 — ни одного, 1 — только A, 2 — A и B.
    stages: int = 2
    #: Область разделов этапа A; этап B всегда без области (`[]`).
    stage_section_scope: tuple[str, ...] = DEFAULT_STAGE_SCOPE
    #: Поднять роль существующего пользователя до `GIP` (по умолчанию — нет).
    grant_role: bool = False


@dataclass
class SeedReport:
    """Итог сида: что создано, что уже было, идентификаторы для прогона."""

    options: SeedOptions
    project_id: UUID | None = None
    project_code: str = ""
    gip_user_id: UUID | None = None
    gip_email: str = ""
    created: dict[str, int] = field(default_factory=dict)
    existing: dict[str, int] = field(default_factory=dict)
    #: Пары «spine_external_id этапа → id» (для pull К3 нужен именно id).
    stage_ids: list[tuple[str, UUID]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def summary_lines(self) -> list[str]:
        """Строки сводки для лога (что создано, что было, идентификаторы)."""
        created = ", ".join(
            f"{key}={self.created.get(key, 0)}" for key in PROJECT_SECTION_SEED_KEYS
        )
        existing = ", ".join(
            f"{key}={self.existing.get(key, 0)}" for key in PROJECT_SECTION_SEED_KEYS
        )
        lines = [
            f"Сид демо-проекта завершён: создано [{created}]",
            f"уже было [{existing}]",
            f"project_code={self.project_code} project_id={self.project_id}",
            f"gip_email={self.gip_email} gip_user_id={self.gip_user_id}",
        ]
        if self.stage_ids:
            lines.append(
                "этапы: "
                + "; ".join(
                    f"{external_id} → {stage_id}"
                    for external_id, stage_id in self.stage_ids
                )
            )
        else:
            lines.append("этапы: нет (сид без этапов)")
        lines.extend(f"внимание: {warning}" for warning in self.warnings)
        return lines


@dataclass(frozen=True)
class StageSpec:
    """Описание создаваемого релиз-этапа (до записи в БД)."""

    suffix: str
    name: str
    section_codes: tuple[str, ...]
    planned_start_date: date
    planned_end_date: date

    def external_id(self, project_code: str) -> str:
        """Стабильный идентификатор обмена — естественный ключ этапа сида."""
        slug = project_code.strip().lower().replace("_", "-")
        return f"gip-demo-{slug}-stage-{self.suffix}"


def _stage_specs(options: SeedOptions) -> list[StageSpec]:
    """Этапы по числу из параметров: A — с областью, B — без области.

    Даты — из живого прогона К3: рамка A (15.12–21.12) пересекает цикл СОД,
    рамка B (01.12–05.12) — нет; это и было содержанием негативной пробы
    «этап без области».
    """
    specs: list[StageSpec] = []
    if options.stages >= 1:
        specs.append(
            StageSpec(
                suffix="a",
                name="Демо-этап A (область разделов)",
                section_codes=options.stage_section_scope,
                planned_start_date=date(2026, 12, 15),
                planned_end_date=date(2026, 12, 21),
            )
        )
    if options.stages >= 2:
        specs.append(
            StageSpec(
                suffix="b",
                name="Демо-этап B (без области)",
                section_codes=(),
                planned_start_date=date(2026, 12, 1),
                planned_end_date=date(2026, 12, 5),
            )
        )
    return specs


def _section_preset(options: SeedOptions):
    """Стартовый набор разделов с ограничением числа (или весь пресет).

    Пресет берётся тем же правилом, что у роута `POST /api/projects`
    (`preset_for(stage, object_type)`), поэтому состав совпадает с боем.
    """
    rows = preset_top_level(preset_for(options.project_stage, None))
    if options.section_count is None:
        return rows
    if options.section_count < 1:
        raise ValueError("число разделов должно быть положительным")
    return rows[: options.section_count]


async def _ensure_gip_user(
    user_repo: UserRepository,
    options: SeedOptions,
    report: SeedReport,
) -> User:
    """Пользователь-ГИП по `email`; отсутствующий — создаётся.

    Роль существующего пользователя не меняется (чужую учётку скрипт не
    трогает): не-`GIP` роль только отмечается предупреждением, поднять её
    можно явным `--grant-role`.
    """
    existing = await user_repo.get_by_email(options.gip_email)
    if existing is None:
        existing = await user_repo.save(
            User(
                name=options.gip_name,
                email=options.gip_email,
                role=UserRole.GIP,
            )
        )
        report.created["user"] = 1
        logger.info("Создан пользователь %s (%s)", options.gip_email, existing.id)
        return existing

    report.existing["user"] = 1
    if existing.role is not UserRole.GIP:
        if options.grant_role:
            existing.role = UserRole.GIP
            existing = await user_repo.save(existing)
            report.created["user"] = 1
            logger.info(
                "Роль пользователя %s поднята до GIP по --grant-role",
                options.gip_email,
            )
        else:
            report.warnings.append(
                f"у пользователя {options.gip_email} роль {existing.role.value}, "
                "не GIP: роль не менялась (нужно — запустите с --grant-role)"
            )
    return existing


async def _ensure_membership(
    member_repo: ProjectMemberRepository,
    project_id: UUID,
    user_id: UUID,
    project_created: bool,
    report: SeedReport,
) -> None:
    """Членство ГИПа в проекте по паре «проект + пользователь» (идемпотентно).

    Новый проект получает членство владельца в `ProjectService.create_project`
    (правило П-1). Для существующего проекта членство доводится здесь.
    Второе `gip`-членство в проекте запрещено (`uq_project_members_one_gip`),
    поэтому чужой ГИП не перебивается — это предупреждение, а не запись.
    """
    member = await member_repo.get_by_project_and_user(project_id, user_id)
    if member is not None:
        if project_created:
            # Членство записал `create_project` в этой же транзакции (П-1).
            report.created["membership"] = 1
        else:
            report.existing["membership"] = 1
        return

    members = await member_repo.get_by_project(project_id)
    gip_holder = next(
        (
            m
            for m in members
            if m.role_in_project is ProjectMemberRole.GIP
            and m.user_id != user_id
        ),
        None,
    )
    if gip_holder is not None:
        report.warnings.append(
            "в проекте уже есть другой ГИП "
            f"({gip_holder.user_id}): членство {user_id} не создано, "
            "чтобы не нарушить правило «один gip на проект»"
        )
        return

    await member_repo.upsert(
        ProjectMember(
            project_id=project_id,
            user_id=user_id,
            role_in_project=ProjectMemberRole.GIP,
        )
    )
    report.created["membership"] = 1


async def _ensure_stages(
    stage_repo: ReleaseStageRepository,
    project_id: UUID,
    options: SeedOptions,
    report: SeedReport,
) -> None:
    """Этапы по естественному ключу `spine_external_id` (резерв — название).

    Существующий этап не перезаписывается: `section_scope` ручного прогона
    остаётся прежним даже при другом `--stage-section-scope` — иначе повторный
    запуск менял бы уже проверенные живые данные.

    Ключи поиска — от точного к терпимому: `spine_external_id` сида, затем
    название внутри проекта (ручной прогон создавал этапы до появления
    идентификатора обмена), затем рамка «даты + область» того же типа этапа.
    Третий ключ нужен из-за живого прогона К3: этапы, созданные руками, позже
    получили от спайна **свой** `spine_external_id` (`gip-stage-…`), которого
    сид предсказать не может, — без этой ветки повторная подготовка добавила бы
    второй комплект этапов рядом с существующим (наблюдалось 16.12.2026 на
    dev-базе до правки).
    """
    existing_stages = await stage_repo.list_by_project(project_id)
    by_name = {stage.name: stage for stage in existing_stages}

    for spec in _stage_specs(options):
        external_id = spec.external_id(options.project_code)
        stage = await stage_repo.get_by_spine_external_id(external_id)
        if stage is not None and stage.project_id != project_id:
            report.warnings.append(
                f"spine_external_id {external_id} занят этапом другого проекта "
                f"({stage.project_id}): этап не создан"
            )
            continue
        if stage is None:
            stage = by_name.get(spec.name)
        if stage is None:
            stage = next(
                (
                    candidate
                    for candidate in existing_stages
                    if candidate.stage is options.project_stage
                    and candidate.planned_start_date == spec.planned_start_date
                    and candidate.planned_end_date == spec.planned_end_date
                    and list(candidate.section_codes)
                    == list(spec.section_codes)
                ),
                None,
            )
            if stage is not None:
                logger.info(
                    "Этап под рамку %s..%s и область %s уже есть (%s) — "
                    "переиспользован, не создан",
                    spec.planned_start_date,
                    spec.planned_end_date,
                    list(spec.section_codes),
                    stage.spine_external_id or stage.name,
                )
        if stage is not None:
            report.existing["stages"] += 1
            report.stage_ids.append((stage.spine_external_id or spec.name, stage.id))
            continue

        created = await stage_repo.save(
            ReleaseStage(
                project_id=project_id,
                name=spec.name,
                stage=options.project_stage,
                status=ReleaseStageStatus.IN_PROGRESS,
                planned_start_date=spec.planned_start_date,
                planned_end_date=spec.planned_end_date,
                section_codes=list(spec.section_codes),
                spine_external_id=external_id,
            )
        )
        report.created["stages"] += 1
        report.stage_ids.append((external_id, created.id))
        logger.info("Создан релиз-этап %s (%s)", external_id, created.id)


async def seed_demo(
    *,
    project_repo: ProjectRepository,
    member_repo: ProjectMemberRepository,
    user_repo: UserRepository,
    section_repo: ProjectSectionRepository,
    stage_repo: ReleaseStageRepository,
    options: SeedOptions,
) -> SeedReport:
    """Довести демо-данные прогона К3 до целевого состояния (идемпотентно).

    Порядок: пользователь → проект (с членством владельца, П-1) → членство →
    разделы → этапы. Все записи идут в одной транзакции вызывающего слоя
    (`main`), поэтому частичного «проект без членства» не остаётся.

    Args:
        project_repo: Репозиторий проектов.
        member_repo: Репозиторий членства.
        user_repo: Репозиторий пользователей.
        section_repo: Репозиторий разделов проекта.
        stage_repo: Репозиторий релиз-этапов.
        options: Параметры сида (код проекта, число разделов, этапы, область).

    Returns:
        Отчёт со счётчиками «создано / уже было», идентификаторами и
        предупреждениями.
    """
    report = SeedReport(options=options, project_code=options.project_code)
    for key in PROJECT_SECTION_SEED_KEYS:
        report.created[key] = 0
        report.existing[key] = 0

    gip = await _ensure_gip_user(user_repo, options, report)
    report.gip_user_id = gip.id
    report.gip_email = options.gip_email

    project = await project_repo.get_by_code(options.project_code)
    project_created = project is None
    if project is None:
        project = await ProjectService(
            project_repo,
            member_repo,
            user_repo,
        ).create_project(
            name=options.project_name,
            code=options.project_code,
            stage=options.project_stage,
            owner_user_id=gip.id,
        )
        report.created["project"] = 1
        logger.info(
            "Создан проект %s (%s)", options.project_code, project.id
        )
    else:
        report.existing["project"] = 1
        logger.info(
            "Проект %s уже существует (%s) — не перезаписывается",
            options.project_code,
            project.id,
        )
    report.project_id = project.id

    await _ensure_membership(
        member_repo, project.id, gip.id, project_created, report
    )

    seed_result = await ensure_project_sections(
        section_repo,
        project.id,
        _section_preset(options),
        include_fact_codes=False,
    )
    report.created["sections"] = seed_result.created
    report.existing["sections"] = seed_result.existing

    await _ensure_stages(stage_repo, project.id, options, report)
    return report


def _parse_scope(raw: str) -> tuple[str, ...]:
    """Область разделов из строки `"АР,КР"` (регистр и пробелы не важны)."""
    codes = tuple(part.strip() for part in raw.split(",") if part.strip())
    return tuple(code.upper() for code in codes)


def _parse_args(argv: list[str] | None = None) -> SeedOptions:
    """Разбор аргументов в `SeedOptions` (все параметры — из командной строки)."""
    parser = argparse.ArgumentParser(
        description=(
            "Идемпотентный сид демо-данных сквозного прогона К3 "
            "(пользователь ГИП, проект, членство, разделы, релиз-этапы)."
        ),
    )
    parser.add_argument(
        "--project-code",
        default=DEFAULT_PROJECT_CODE,
        help=f"код демо-проекта (по умолчанию {DEFAULT_PROJECT_CODE})",
    )
    parser.add_argument(
        "--project-name",
        default=DEFAULT_PROJECT_NAME,
        help="название проекта (используется только при создании)",
    )
    parser.add_argument(
        "--project-stage",
        default=StageType.PD.value,
        choices=[stage.value for stage in StageType],
        help="стадия проекта: от неё зависит пресет разделов (по умолчанию PD)",
    )
    parser.add_argument(
        "--sections",
        type=int,
        default=None,
        help=(
            "сколько разделов верхнего уровня создать; без значения — весь "
            "пресет стадии (для ПД это 13)"
        ),
    )
    parser.add_argument(
        "--gip-email",
        default=DEFAULT_GIP_EMAIL,
        help=f"email пользователя-ГИПа (по умолчанию {DEFAULT_GIP_EMAIL})",
    )
    parser.add_argument(
        "--gip-name",
        default=DEFAULT_GIP_NAME,
        help="имя пользователя-ГИПа (только при создании)",
    )
    parser.add_argument(
        "--stages",
        type=int,
        default=2,
        choices=[0, 1, 2],
        help="сколько релиз-этапов создать: 0 — ни одного, 1 — A, 2 — A и B",
    )
    parser.add_argument(
        "--stage-section-scope",
        default=",".join(DEFAULT_STAGE_SCOPE),
        help=(
            "область разделов этапа A через запятую "
            f"(по умолчанию {','.join(DEFAULT_STAGE_SCOPE)}); этап B — без области"
        ),
    )
    parser.add_argument(
        "--grant-role",
        action="store_true",
        help="поднять роль существующего пользователя до GIP",
    )
    args = parser.parse_args(argv)
    return SeedOptions(
        project_code=args.project_code,
        project_name=args.project_name,
        project_stage=StageType(args.project_stage),
        section_count=args.sections,
        gip_email=args.gip_email,
        gip_name=args.gip_name,
        stages=args.stages,
        stage_section_scope=_parse_scope(args.stage_section_scope),
        grant_role=args.grant_role,
    )


async def main(argv: list[str] | None = None) -> None:
    """Точка входа: сид в одной транзакции, сводка — в лог."""
    options = _parse_args(argv)
    async with AsyncSessionLocal() as session:
        async with session.begin():
            report = await seed_demo(
                project_repo=SqlAlchemyProjectRepository(session),
                member_repo=SqlAlchemyProjectMemberRepository(session),
                user_repo=SqlAlchemyUserRepository(session),
                section_repo=SqlAlchemyProjectSectionRepository(session),
                stage_repo=SqlAlchemyReleaseStageRepository(session),
                options=options,
            )
    for line in report.summary_lines():
        logger.info("%s", line)


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    asyncio.run(main())
