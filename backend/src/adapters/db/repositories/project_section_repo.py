"""SQLAlchemy-реализация ProjectSectionRepository."""

from uuid import UUID

import sqlalchemy as sa
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.src.adapters.db.models.project_section import (
    ProjectSection as ProjectSectionModel,
)
from backend.src.domain.entities.project_section import ProjectSection
from backend.src.domain.ports.repositories import ProjectSectionRepository
from backend.src.domain.value_objects.enums import (
    SectionMirrorState,
    SectionOrigin,
)

#: Пять источников ссылок на код раздела в виде `(таблица, колонка)`. Список
#: продублирован в четырёх местах этого модуля (`_REFERENCES_SQL`,
#: `_NOT_REFERENCED_SQL`, `_FACT_CODES_SQL`) и в data-миграции
#: `d0e1f2a3b4c5`, поэтому держится одной константой, а тест
#: `tests/test_section_reference_sources.py` проверяет, что каждый источник
#: присутствует во всех трёх запросах (аудит P-4: удаление клаузы обязано
#: ронять тест, а не проходить зелёным).
REFERENCE_SOURCES: tuple[tuple[str, str], ...] = (
    ("backlog_items", "section_code"),
    ("tasks", "section_code"),
    ("tasks", "to_section_code"),
    ("cross_tasks", "from_section_code"),
    ("cross_tasks", "to_section_code"),
    ("documents", "section_code"),
    ("release_stages", "section_codes"),
)

# Сколько фактов проекта ссылается на код раздела. Считаются все места, где
# `section_code` живёт строкой (решение §2.3 плана: строка + справочник), а
# также JSONB-массив `release_stages.section_codes`, для которого FK технически
# невозможен. Это **счёт для сообщения об ошибке**: решение «удалять /
# переименовывать» принимают запросы ниже, где то же условие стоит внутри DML.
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
    "     AND jsonb_exists(r.section_codes, :code))"
)

# Условие «на код строки `ps` (алиас `project_sections`) не ссылается ни один
# факт проекта». Входит **внутрь** DELETE/UPDATE, поэтому проверка ссылок и
# запись — одна инструкция, а не последовательность «проверили → записали»
# (TOCTOU-замечание M-3 аудита R1.1–R1.3, правила П-4/П-5).
# Пять мест — те же, что и в `_REFERENCES_SQL`: при добавлении нового факта со
# строковым `section_code` править оба списка.
_NOT_REFERENCED_SQL = (
    "NOT EXISTS (SELECT 1 FROM backlog_items b "
    "  WHERE b.project_id = ps.project_id AND b.section_code = ps.code) "
    "AND NOT EXISTS (SELECT 1 FROM tasks t "
    "  WHERE t.project_id = ps.project_id "
    "    AND (t.section_code = ps.code OR t.to_section_code = ps.code)) "
    "AND NOT EXISTS (SELECT 1 FROM cross_tasks c "
    "  WHERE c.project_id = ps.project_id "
    "    AND (c.from_section_code = ps.code OR c.to_section_code = ps.code)) "
    "AND NOT EXISTS (SELECT 1 FROM documents d "
    "  WHERE d.project_id = ps.project_id AND d.section_code = ps.code) "
    "AND NOT EXISTS (SELECT 1 FROM release_stages r "
    "  WHERE r.project_id = ps.project_id "
    "    AND jsonb_exists(r.section_codes, ps.code))"
)

_DELETE_IF_UNREFERENCED_SQL = sa.text(
    "DELETE FROM project_sections ps "
    f"WHERE ps.id = :section_id AND {_NOT_REFERENCED_SQL} "
    "RETURNING ps.id"
)

_RENAME_IF_UNREFERENCED_SQL = sa.text(
    "UPDATE project_sections ps "
    "SET code = :code, updated_at = now() "
    f"WHERE ps.id = :section_id AND {_NOT_REFERENCED_SQL} "
    "RETURNING ps.id"
)

# Коды разделов, фактически использованные фактами проекта (сид R1.5). Те же
# шесть мест, что и в `_REFERENCES_SQL`, но `UNION` — коды без повторов; JSONB
# `release_stages.section_codes` разворачивается `jsonb_array_elements_text`.
# Код нормализуется `btrim`: раздел с кодом `' АР '` был бы недостижим для
# клиента (сравнения в фактах и валидаторе идут по точной строке), поэтому сид
# создаёт раздел по коду без пробелов (аудит P-3).
_FACT_CODES_SQL = sa.text(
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


class SqlAlchemyProjectSectionRepository(ProjectSectionRepository):
    """Репозиторий разделов проекта (таблица `project_sections`)."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_id(self, section_id: UUID) -> ProjectSection | None:
        stmt = select(ProjectSectionModel).where(ProjectSectionModel.id == section_id)
        result = await self._session.execute(stmt)
        model = result.scalar_one_or_none()
        return self._to_domain(model) if model else None

    async def list_by_project(self, project_id: UUID) -> list[ProjectSection]:
        stmt = (
            select(ProjectSectionModel)
            .where(ProjectSectionModel.project_id == project_id)
            .order_by(ProjectSectionModel.order, ProjectSectionModel.code)
        )
        result = await self._session.execute(stmt)
        return [self._to_domain(m) for m in result.scalars().all()]

    async def get_by_project_and_code(
        self,
        project_id: UUID,
        code: str,
    ) -> ProjectSection | None:
        stmt = select(ProjectSectionModel).where(
            ProjectSectionModel.project_id == project_id,
            ProjectSectionModel.code == code,
        )
        result = await self._session.execute(stmt)
        model = result.scalar_one_or_none()
        return self._to_domain(model) if model else None

    async def list_codes(self, project_id: UUID) -> list[str]:
        stmt = (
            select(ProjectSectionModel.code)
            .where(ProjectSectionModel.project_id == project_id)
            .order_by(ProjectSectionModel.order, ProjectSectionModel.code)
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def next_order(self, project_id: UUID) -> int:
        stmt = select(func.max(ProjectSectionModel.order)).where(
            ProjectSectionModel.project_id == project_id
        )
        current = await self._session.scalar(stmt)
        return 0 if current is None else int(current) + 1

    async def count_references(self, project_id: UUID, code: str) -> int:
        total = await self._session.scalar(
            _REFERENCES_SQL,
            {"project_id": project_id, "code": code},
        )
        return int(total or 0)

    async def delete_if_unreferenced(self, section_id: UUID) -> bool:
        result = await self._session.execute(
            _DELETE_IF_UNREFERENCED_SQL, {"section_id": section_id}
        )
        deleted = result.scalar_one_or_none() is not None
        await self._session.flush()
        return deleted

    async def rename_code_if_unreferenced(
        self,
        section_id: UUID,
        code: str,
    ) -> bool:
        result = await self._session.execute(
            _RENAME_IF_UNREFERENCED_SQL,
            {"section_id": section_id, "code": code},
        )
        renamed = result.scalar_one_or_none() is not None
        await self._session.flush()
        return renamed

    async def list_fact_codes(self, project_id: UUID) -> list[str]:
        result = await self._session.execute(
            _FACT_CODES_SQL, {"project_id": project_id}
        )
        return [row[0] for row in result.all()]

    async def save(self, section: ProjectSection) -> ProjectSection:
        model = self._to_model(section)
        merged = await self._session.merge(model)
        await self._session.flush()
        await self._session.refresh(merged)
        return self._to_domain(merged)

    # Метода `delete(section_id)` в порте сознательно нет: удаление раздела без
    # проверки ссылок обходило бы правило П-5. Единственная точка удаления —
    # `delete_if_unreferenced` (условие «нет ссылок» внутри самого DELETE).
    # ---------- Mapping ----------

    @staticmethod
    def _to_domain(model: ProjectSectionModel) -> ProjectSection:
        return ProjectSection(
            id=model.id,
            project_id=model.project_id,
            code=model.code,
            name=model.name,
            order=model.order,
            mirror_state=SectionMirrorState(model.mirror_state),
            origin=SectionOrigin(model.origin) if model.origin else None,
            assigned_by_label=model.assigned_by_label,
            assigned_at=model.assigned_at,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )

    @staticmethod
    def _to_model(domain: ProjectSection) -> ProjectSectionModel:
        return ProjectSectionModel(
            id=domain.id,
            project_id=domain.project_id,
            code=domain.code,
            name=domain.name,
            order=domain.order,
            mirror_state=domain.mirror_state.value,
            origin=domain.origin.value if domain.origin else None,
            assigned_by_label=domain.assigned_by_label,
            assigned_at=domain.assigned_at,
        )
