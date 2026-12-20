"""Идемпотентный сид содержимого демо-проекта DEMO-2026 (ЖК «Солнечный»).

Зачем: стенд под демо-админом показывал пустые списки — у проекта были
только разделы и этапы. Скрипт наполняет пользовательские разделы через
доменные сервисы (не сырым SQL), сохраняя инварианты валидации:

* вводные — `PremiseService.create` (данные с владельцем и источником);
* цели — `GoalService.create` (связи с вводными, срок, приоритет, состояние;
  `verification_status` остаётся доменным по умолчанию `requires_check`);
* задачи — `TaskService.create` + `update` (модель не принимает статус и
  `sort_order` при создании);
* действия — `ActionService.create` (привязка к задаче того же проекта);
* нормы, результаты, решения — своими сервисами;
* RFI — `RfiService.create` (причина ровно одна: решение XOR цель;
  `section_code` проставляется штатным `TaskService.update`);
* документы — `DocumentService.create`, версии — `DocumentVersionService.upload`
  (небольшие текстовые образцы в штатном хранилище), связи — `DocumentLinkService`;
* типы/экземпляры сущностей — `EntityTypeService` / `EntityService`;
* стандарты проекта, связи решений, связи решений с нормами — своими сервисами;
* матрица смежников — `MatrixService.generate_matrix` (только если ячеек ещё нет).

Повторный запуск идемпотентен: каждый объект ищется по естественному ключу
(вводная — имя, цель/действие/решение/результат — формулировка, задача/RFI —
название, норма — код, документ — шифр, тип сущности — имя, экземпляр —
`data["title"]`, стандарт — пара «вводная + тип»). Найденные объекты **не
перезаписываются**: правки владельца остаются как есть. Матрица при наличии
хотя бы одной ячейки не перегенерируется (ручные статусы не затираются).
Версии документа добавляются только документу, у которого версий ещё нет.

Запуск (из корня worktree, окружение — из `_runtime/gip-env.ps1`, БД — демо)::

    .venv\\Scripts\\python.exe -m backend.scripts.seed_demo_content
    .venv\\Scripts\\python.exe -m backend.scripts.seed_demo_content \\
        --project-code DEMO-2026 --owner-email owner@gip-demo.ru

Защита от чужой БД: `--expected-db` (по умолчанию `gip_assistant_mvp3_demo`);
при несовпадении имени БД скрипт падает до открытия сессии. Секретов скрипт
не читает и не печатает; вывод — через `logging`.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
from dataclasses import dataclass, field
from datetime import date
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from backend.scripts.demo_content_data import (
    DemoContent,
    build_content,
)
from backend.scripts.demo_content_specs import (
    DEFAULT_OWNER_EMAIL,
    DEFAULT_PROJECT_CODE,
)
from backend.src.adapters.db.repositories import (
    SqlAlchemyActionRepository,
    SqlAlchemyCrossTaskRepository,
    SqlAlchemyDecisionLinkRepository,
    SqlAlchemyDecisionNormRepository,
    SqlAlchemyDecisionRepository,
    SqlAlchemyDocumentLinkRepository,
    SqlAlchemyDocumentRepository,
    SqlAlchemyDocumentTypeRepository,
    SqlAlchemyDocumentVersionRepository,
    SqlAlchemyEntityRepository,
    SqlAlchemyEntityTypeRepository,
    SqlAlchemyGoalRepository,
    SqlAlchemyNormRepository,
    SqlAlchemyPremiseRepository,
    SqlAlchemyProjectRepository,
    SqlAlchemyProjectStandardRepository,
    SqlAlchemyResultRepository,
    SqlAlchemyRfiRepository,
    SqlAlchemyTaskRepository,
    SqlAlchemyUserRepository,
)
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.adapters.storage import build_storage
from backend.src.config import settings
from backend.src.domain.services.action_service import ActionService
from backend.src.domain.services.decision_link_service import DecisionLinkService
from backend.src.domain.services.decision_norm_service import DecisionNormService
from backend.src.domain.services.decision_service import DecisionService
from backend.src.domain.services.document_link_service import DocumentLinkService
from backend.src.domain.services.document_service import DocumentService
from backend.src.domain.services.document_version_service import DocumentVersionService
from backend.src.domain.services.entity_service import EntityService
from backend.src.domain.services.entity_type_service import EntityTypeService
from backend.src.domain.services.goal_service import GoalService
from backend.src.domain.services.matrix_service import MatrixService
from backend.src.domain.services.norm_service import NormService
from backend.src.domain.services.premise_service import PremiseService
from backend.src.domain.services.project_standard_service import ProjectStandardService
from backend.src.domain.services.result_service import ResultService
from backend.src.domain.services.rfi_service import RfiService
from backend.src.domain.services.task_service import TaskService

logger = logging.getLogger(__name__)

#: Ожидаемая БД по умолчанию — демо-стенд (dev-БД `gip_assistant` не трогаем).
DEFAULT_EXPECTED_DB = "gip_assistant_mvp3_demo"

SECTION_KEYS: tuple[str, ...] = (
    "premises",
    "goals",
    "tasks",
    "actions",
    "norms",
    "results",
    "decisions",
    "decision_links",
    "decision_norms",
    "rfis",
    "documents",
    "document_versions",
    "document_links",
    "entity_types",
    "entities",
    "project_standards",
    "cross_tasks",
)


@dataclass
class SeedReport:
    """Итог сида: сколько создано, сколько уже было (по разделам)."""

    project_code: str = DEFAULT_PROJECT_CODE
    project_id: UUID | None = None
    created: dict[str, int] = field(default_factory=dict)
    existing: dict[str, int] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        for key in SECTION_KEYS:
            self.created.setdefault(key, 0)
            self.existing.setdefault(key, 0)

    def add_created(self, key: str, count: int = 1) -> None:
        self.created[key] = self.created.get(key, 0) + count

    def add_existing(self, key: str, count: int = 1) -> None:
        self.existing[key] = self.existing.get(key, 0) + count

    def summary_lines(self) -> list[str]:
        created = ", ".join(f"{key}={self.created[key]}" for key in SECTION_KEYS)
        existing = ", ".join(f"{key}={self.existing[key]}" for key in SECTION_KEYS)
        lines = [
            f"Демо-контент {self.project_code}: создано [{created}]",
            f"уже было [{existing}]",
        ]
        lines.extend(f"примечание: {note}" for note in self.notes)
        return lines


def check_database_name(actual: str, expected: str) -> None:
    """Отказ до открытия сессии, если БД не та, что ожидалась (защита dev-БД)."""
    if actual.strip() != expected.strip():
        raise RuntimeError(
            f"Отказ: БД {actual!r} не совпадает с ожидаемой {expected!r}. "
            "Сид предназначен только для демо-БД; для другой БД явно передайте "
            "--expected-db <имя>."
        )


class DemoContentSeeder:
    """Наполнение одного проекта демо-содержимым (одна транзакция вызывающего)."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        project_id: UUID,
        owner_id: UUID,
        today: date,
    ) -> None:
        self._session = session
        self._project_id = project_id
        self._owner_id = owner_id
        self._content: DemoContent = build_content(today)
        self._report = SeedReport(project_id=project_id)
        self._premise_ids: dict[str, UUID] = {}
        self._goal_ids: dict[str, UUID] = {}
        self._task_ids: dict[str, UUID] = {}
        self._decision_ids: dict[str, UUID] = {}
        self._document_ids: dict[str, UUID] = {}

    async def run(self) -> SeedReport:
        """Заполнить все разделы в порядке зависимостей."""
        await self._seed_premises()
        await self._seed_goals()
        await self._seed_tasks()
        await self._seed_actions()
        await self._seed_norms()
        await self._seed_results()
        await self._seed_decisions()
        await self._seed_decision_links()
        await self._seed_decision_norms()
        await self._seed_rfis()
        await self._seed_documents()
        await self._seed_document_links()
        await self._seed_entity_types()
        await self._seed_standards()
        await self._seed_matrix()
        return self._report

    async def _seed_premises(self) -> None:
        repo = SqlAlchemyPremiseRepository(self._session)
        service = PremiseService(repo=repo)
        existing = {p.name: p for p in await repo.list_by_project(self._project_id)}
        for spec in self._content.premises:
            found = existing.get(spec.name)
            if found is None:
                found = await service.create(
                    project_id=self._project_id,
                    category=spec.category,
                    name=spec.name,
                    source=spec.source,
                    date=spec.date,
                    actual=spec.actual,
                    mandatory=spec.mandatory,
                    valid_until=spec.valid_until,
                    data=spec.data,
                )
                self._report.add_created("premises")
            else:
                self._report.add_existing("premises")
            self._premise_ids[spec.name] = found.id

    async def _seed_goals(self) -> None:
        repo = SqlAlchemyGoalRepository(self._session)
        premise_repo = SqlAlchemyPremiseRepository(self._session)
        service = GoalService(repo=repo, premise_repo=premise_repo)
        existing = {
            g.formulation: g for g in await repo.list_by_project(self._project_id)
        }
        for spec in self._content.goals:
            found = existing.get(spec.formulation)
            if found is None:
                found = await service.create(
                    project_id=self._project_id,
                    formulation=spec.formulation,
                    premise_ids=[self._premise_ids[n] for n in spec.premise_names],
                    deadline=spec.deadline,
                    priority=spec.priority,
                    state=spec.state,
                    created_by=self._owner_id,
                )
                self._report.add_created("goals")
            else:
                self._report.add_existing("goals")
            self._goal_ids[spec.formulation] = found.id

    async def _seed_tasks(self) -> None:
        repo = SqlAlchemyTaskRepository(self._session)
        service = TaskService(repo=repo)
        all_tasks = await repo.get_by_project(self._project_id, limit=5000)
        existing = {t.title: t for t in all_tasks if not t.is_rfi}
        for spec in self._content.tasks:
            found = existing.get(spec.title)
            if found is None:
                created = await service.create(
                    project_id=self._project_id,
                    title=spec.title,
                    description=spec.description,
                    deadline=spec.deadline,
                    section_code=spec.section_code,
                    to_section_code=spec.to_section_code,
                )
                found = await service.update(
                    created.id, status=spec.status, sort_order=spec.sort_order
                )
                self._report.add_created("tasks")
            else:
                self._report.add_existing("tasks")
            self._task_ids[spec.title] = found.id

    async def _seed_actions(self) -> None:
        repo = SqlAlchemyActionRepository(self._session)
        task_repo = SqlAlchemyTaskRepository(self._session)
        service = ActionService(repo=repo, task_repo=task_repo)
        existing = {
            a.formulation: a for a in await repo.list_by_project(self._project_id)
        }
        for spec in self._content.actions:
            if spec.formulation in existing:
                self._report.add_existing("actions")
                continue
            await service.create(
                project_id=self._project_id,
                formulation=spec.formulation,
                task_id=self._task_ids[spec.task_title],
                measurable_result=spec.measurable_result,
                deadline=spec.deadline,
                responsible_id=self._owner_id,
                state=spec.state,
            )
            self._report.add_created("actions")

    async def _seed_norms(self) -> None:
        repo = SqlAlchemyNormRepository(self._session)
        service = NormService(
            repo=repo, document_repo=SqlAlchemyDocumentRepository(self._session)
        )
        existing = {n.code: n for n in await repo.list_by_project(self._project_id)}
        for spec in self._content.norms:
            if spec.code in existing:
                self._report.add_existing("norms")
                continue
            await service.create(
                project_id=self._project_id,
                code=spec.code,
                title=spec.title,
                norm_type=spec.norm_type,
            )
            self._report.add_created("norms")

    async def _seed_results(self) -> None:
        repo = SqlAlchemyResultRepository(self._session)
        service = ResultService(repo=repo)
        existing = {
            r.formulation: r for r in await repo.list_by_project(self._project_id)
        }
        for spec in self._content.results:
            if spec.formulation in existing:
                self._report.add_existing("results")
                continue
            await service.create(
                project_id=self._project_id,
                formulation=spec.formulation,
                source=spec.source,
            )
            self._report.add_created("results")

    async def _seed_decisions(self) -> None:
        repo = SqlAlchemyDecisionRepository(self._session)
        service = DecisionService(
            repo=repo,
            project_repo=SqlAlchemyProjectRepository(self._session),
            premise_repo=SqlAlchemyPremiseRepository(self._session),
            goal_repo=SqlAlchemyGoalRepository(self._session),
        )
        existing = {
            d.formulation: d for d in await repo.list_by_project(self._project_id)
        }
        for spec in self._content.decisions:
            found = existing.get(spec.formulation)
            if found is None:
                found = await service.create(
                    project_id=self._project_id,
                    formulation=spec.formulation,
                    premise_ids=[self._premise_ids[n] for n in spec.premise_names],
                    goal_ids=[
                        self._goal_ids[g] for g in spec.goal_formulations
                    ],
                    rationale=spec.rationale,
                    context=spec.context,
                    deadline=spec.deadline,
                    state=spec.state,
                    created_by=self._owner_id,
                )
                self._report.add_created("decisions")
            else:
                self._report.add_existing("decisions")
            self._decision_ids[spec.formulation] = found.id

    async def _seed_decision_links(self) -> None:
        repo = SqlAlchemyDecisionLinkRepository(self._session)
        service = DecisionLinkService(
            repo=repo, decision_repo=SqlAlchemyDecisionRepository(self._session)
        )
        existing = await repo.list_by_project(self._project_id)
        for spec in self._content.decision_links:
            source = self._decision_ids[spec.from_formulation]
            target = self._decision_ids[spec.to_formulation]
            already = any(
                link.from_decision_id == source
                and link.to_decision_id == target
                and link.link_type == spec.link_type
                for link in existing
            )
            if already:
                self._report.add_existing("decision_links")
                continue
            created = await service.create(self._project_id, source, target, spec.link_type)
            existing.append(created)
            self._report.add_created("decision_links")

    async def _seed_decision_norms(self) -> None:
        repo = SqlAlchemyDecisionNormRepository(self._session)
        service = DecisionNormService(
            repo=repo,
            decision_repo=SqlAlchemyDecisionRepository(self._session),
            norm_repo=SqlAlchemyNormRepository(self._session),
        )
        norms = {
            n.code: n for n in await SqlAlchemyNormRepository(self._session).list_by_project(self._project_id)
        }
        for spec in self._content.decision_norms:
            decision_id = self._decision_ids[spec.decision_formulation]
            norm_id = norms[spec.norm_code].id
            already = await repo.list_norms_by_decision(decision_id)
            if norm_id in already:
                self._report.add_existing("decision_norms")
                continue
            await service.link(decision_id, norm_id)
            self._report.add_created("decision_norms")

    async def _seed_rfis(self) -> None:
        task_repo = SqlAlchemyTaskRepository(self._session)
        rfi_repo = SqlAlchemyRfiRepository(self._session)
        service = RfiService(
            task_repo=task_repo,
            project_repo=SqlAlchemyProjectRepository(self._session),
            decision_repo=SqlAlchemyDecisionRepository(self._session),
            goal_repo=SqlAlchemyGoalRepository(self._session),
            rfi_repo=rfi_repo,
        )
        task_service = TaskService(repo=task_repo)
        existing = {t.title: t for t in await rfi_repo.list_rfis_by_project(self._project_id)}
        for spec in self._content.rfis:
            found = existing.get(spec.title)
            if found is None:
                cause_decision = (
                    self._decision_ids[spec.cause_decision]
                    if spec.cause_decision is not None
                    else None
                )
                cause_goal = (
                    self._goal_ids[spec.cause_goal]
                    if spec.cause_goal is not None
                    else None
                )
                created = await service.create(
                    project_id=self._project_id,
                    title=spec.title,
                    rfi_cause_decision_id=cause_decision,
                    rfi_cause_goal_id=cause_goal,
                    rfi_due_date=spec.rfi_due_date,
                    rfi_state=spec.rfi_state,
                    deadline=spec.deadline,
                    is_complex=spec.is_complex,
                    description=spec.description,
                )
                found = await task_service.update(created.id, section_code=spec.section_code)
                self._report.add_created("rfis")
            else:
                self._report.add_existing("rfis")
            self._task_ids[spec.title] = found.id

    async def _seed_documents(self) -> None:
        doc_type_repo = SqlAlchemyDocumentTypeRepository(self._session)
        document_repo = SqlAlchemyDocumentRepository(self._session)
        version_repo = SqlAlchemyDocumentVersionRepository(self._session)
        task_repo = SqlAlchemyTaskRepository(self._session)
        service = DocumentService(
            repo=document_repo,
            document_type_repo=doc_type_repo,
            task_repo=task_repo,
            entity_repo=SqlAlchemyEntityRepository(self._session),
            action_repo=SqlAlchemyActionRepository(self._session),
        )
        version_service = DocumentVersionService(
            version_repo=version_repo,
            document_repo=document_repo,
            storage_port=build_storage(settings),
        )
        doc_types = {dt.code: dt for dt in await doc_type_repo.list_all()}
        existing = {d.cipher: d for d in await document_repo.list_by_project(self._project_id)}
        for spec in self._content.documents:
            doc_type = doc_types.get(spec.document_type_code)
            if doc_type is None:
                raise ValueError(
                    f"Тип документа {spec.document_type_code!r} не найден в справочнике "
                    "document_types: демо-документ не создан"
                )
            found = existing.get(spec.cipher)
            if found is None:
                found = await service.create(
                    project_id=self._project_id,
                    document_type_id=doc_type.id,
                    document_name=spec.document_name,
                    cipher=spec.cipher,
                    document_kind=spec.document_kind,
                    doc_part_type=spec.doc_part_type,
                    section_code=spec.section_code,
                    lifecycle_status=spec.lifecycle_status,
                )
                self._report.add_created("documents")
            else:
                self._report.add_existing("documents")
            self._document_ids[spec.cipher] = found.id

            versions = await version_repo.list_by_document(found.id)
            if versions:
                self._report.add_existing("document_versions", len(versions))
                continue
            for vspec in spec.versions:
                created_version = await version_service.upload(
                    document_id=found.id,
                    version=vspec.version,
                    file_name=vspec.file_name,
                    data=vspec.text.encode("utf-8"),
                    content_type="text/plain; charset=utf-8",
                    format_original="txt",
                    uploaded_by=self._owner_id,
                )
                await version_service.set_current(found.id, created_version.id)
                self._report.add_created("document_versions")

    async def _seed_document_links(self) -> None:
        repo = SqlAlchemyDocumentLinkRepository(self._session)
        service = DocumentLinkService(
            repo=repo, document_repo=SqlAlchemyDocumentRepository(self._session)
        )
        for spec in self._content.document_links:
            source = self._document_ids[spec.source_cipher]
            target = self._document_ids[spec.target_cipher]
            existing = await repo.list_by_source(source)
            if any(
                link.target_document_id == target and link.link_type == spec.link_type
                for link in existing
            ):
                self._report.add_existing("document_links")
                continue
            await service.create(source, target, spec.link_type)
            self._report.add_created("document_links")

    async def _seed_entity_types(self) -> None:
        type_repo = SqlAlchemyEntityTypeRepository(self._session)
        entity_repo = SqlAlchemyEntityRepository(self._session)
        type_service = EntityTypeService(repo=type_repo)
        entity_service = EntityService(repo=entity_repo, entity_type_repo=type_repo)
        existing_types = {t.name: t for t in await type_repo.list_by_project(self._project_id)}
        for spec in self._content.entity_types:
            entity_type = existing_types.get(spec.name)
            if entity_type is None:
                entity_type = await type_service.create(
                    project_id=self._project_id,
                    name=spec.name,
                    icon=spec.icon,
                    color=spec.color,
                    description=spec.description,
                    field_schema={"fields": list(spec.fields)},
                )
                self._report.add_created("entity_types")
            else:
                self._report.add_existing("entity_types")
            records = {
                str(e.data.get("title", "")): e
                for e in await entity_repo.list_by_type(entity_type.id)
            }
            for index, record in enumerate(spec.records):
                if record.title in records:
                    self._report.add_existing("entities")
                    continue
                await entity_service.create(
                    project_id=self._project_id,
                    entity_type_id=entity_type.id,
                    data=dict(record.data),
                    sort_order=index * 10,
                )
                self._report.add_created("entities")

    async def _seed_standards(self) -> None:
        repo = SqlAlchemyProjectStandardRepository(self._session)
        service = ProjectStandardService(
            repo=repo, premise_repo=SqlAlchemyPremiseRepository(self._session)
        )
        cache: dict[UUID, list] = {}
        for spec in self._content.standards:
            premise_id = self._premise_ids[spec.premise_name]
            if premise_id not in cache:
                cache[premise_id] = list(await repo.list_by_premise(premise_id))
            if any(s.type == spec.standard_type for s in cache[premise_id]):
                self._report.add_existing("project_standards")
                continue
            created = await service.create(
                premise_id=premise_id,
                type=spec.standard_type,
                value=dict(spec.value),
            )
            cache[premise_id].append(created)
            self._report.add_created("project_standards")

    async def _seed_matrix(self) -> None:
        cross_repo = SqlAlchemyCrossTaskRepository(self._session)
        task_repo = SqlAlchemyTaskRepository(self._session)
        existing = await cross_repo.get_by_project(self._project_id)
        if existing:
            self._report.add_existing("cross_tasks", len(existing))
            self._report.notes.append(
                "матрица смежников уже заполнена — автогенерация не выполнялась, "
                "ручные статусы ячеек сохранены"
            )
            return
        service = MatrixService(cross_task_repo=cross_repo, task_repo=task_repo)
        created = await service.generate_matrix(self._project_id)
        self._report.add_created("cross_tasks", created)


async def seed_demo_content(
    session: AsyncSession,
    *,
    project_code: str = DEFAULT_PROJECT_CODE,
    owner_email: str = DEFAULT_OWNER_EMAIL,
    today: date | None = None,
) -> SeedReport:
    """Наполнить существующий демо-проект; отсутствующие проект/владелец — отказ."""
    project_repo = SqlAlchemyProjectRepository(session)
    project = await project_repo.get_by_code(project_code)
    if project is None:
        raise ValueError(
            f"Проект с кодом {project_code!r} не найден: сначала выполните "
            "backend.scripts.seed_demo_project"
        )
    owner = await SqlAlchemyUserRepository(session).get_by_email(owner_email)
    if owner is None:
        raise ValueError(
            f"Пользователь {owner_email!r} не найден: демо-админ должен существовать "
            "до наполнения (скрипт не создаёт учётные записи)"
        )
    seeder = DemoContentSeeder(
        session,
        project_id=project.id,
        owner_id=owner.id,
        today=today or date.today(),
    )
    report = await seeder.run()
    report.project_code = project.code
    report.notes.append(
        "исполнители задач/RFI не назначены: assignee_id ссылается на справочник "
        "executors, у которого нет доменной сущности/сервиса для наполнения "
        "(сырой SQL и фиктивные пользователи не используются)"
    )
    logger.info(
        "Демо-контент: проект %s (%s), владелец найден по email=%s",
        project.code,
        project.id,
        owner_email,
    )
    return report


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Идемпотентное наполнение демо-проекта DEMO-2026 (ЖК «Солнечный») "
            "через доменные сервисы."
        ),
    )
    parser.add_argument(
        "--project-code",
        default=DEFAULT_PROJECT_CODE,
        help=f"код проекта (по умолчанию {DEFAULT_PROJECT_CODE})",
    )
    parser.add_argument(
        "--owner-email",
        default=DEFAULT_OWNER_EMAIL,
        help=f"email владельца-демо (по умолчанию {DEFAULT_OWNER_EMAIL})",
    )
    parser.add_argument(
        "--expected-db",
        default=DEFAULT_EXPECTED_DB,
        help=(
            "ожидаемое имя БД: при несовпадении скрипт откажется работать "
            f"(по умолчанию {DEFAULT_EXPECTED_DB})"
        ),
    )
    return parser.parse_args(argv)


async def main(argv: list[str] | None = None) -> SeedReport:
    """Точка входа: проверка БД → одна транзакция → сводка в лог."""
    args = _parse_args(argv)
    check_database_name(settings.DB_NAME, args.expected_db)
    async with AsyncSessionLocal() as session:
        async with session.begin():
            report = await seed_demo_content(
                session,
                project_code=args.project_code,
                owner_email=args.owner_email,
            )
    for line in report.summary_lines():
        logger.info("%s", line)
    return report


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    asyncio.run(main())
