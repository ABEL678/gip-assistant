"""SQLAlchemy-реализация ReleaseStageRepository (шаг 5.1)."""

from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.src.adapters.db.models.release_stage import ReleaseStageModel
from backend.src.adapters.db.models.release_stage_result import (
    ReleaseStageResultModel,
)
from backend.src.domain.entities.release_stage import ReleaseStage
from backend.src.domain.ports.repositories import ReleaseStageRepository
from backend.src.domain.value_objects.enums import stage_from_db


class SqlAlchemyReleaseStageRepository(ReleaseStageRepository):
    """Репозиторий релиз-этапов на SQLAlchemy."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, stage_id: UUID) -> ReleaseStage | None:
        model = await self._session.get(ReleaseStageModel, stage_id)
        if model is None:
            return None
        result_ids = await self.result_ids(stage_id)
        return self._to_domain(model, result_ids=result_ids)

    async def list_by_project(self, project_id: UUID) -> list[ReleaseStage]:
        stmt = (
            select(ReleaseStageModel)
            .where(ReleaseStageModel.project_id == project_id)
            .order_by(
                ReleaseStageModel.planned_start_date,
                ReleaseStageModel.created_at,
            )
        )
        result = await self._session.execute(stmt)
        models = result.scalars().all()
        stages = []
        for model in models:
            result_ids = await self.result_ids(model.id)
            stages.append(self._to_domain(model, result_ids=result_ids))
        return stages

    async def get_by_spine_external_id(
        self, external_id: str
    ) -> ReleaseStage | None:
        """Этап по стабильному идентификатору обмена (pull К3/К4/К5)."""
        stmt = select(ReleaseStageModel).where(
            ReleaseStageModel.spine_external_id == external_id
        )
        result = await self._session.execute(stmt)
        model = result.scalar_one_or_none()
        if model is None:
            return None
        result_ids = await self.result_ids(model.id)
        return self._to_domain(model, result_ids=result_ids)

    async def save(self, stage: ReleaseStage) -> ReleaseStage:
        model = self._to_model(stage)
        merged = await self._session.merge(model)
        await self._session.flush()
        await self._session.refresh(merged)

        # Синхронизация release_stage_results: DELETE + INSERT
        del_stmt = delete(ReleaseStageResultModel).where(
            ReleaseStageResultModel.release_stage_id == merged.id
        )
        await self._session.execute(del_stmt)

        for result_id in stage.result_ids or []:
            self._session.add(
                ReleaseStageResultModel(
                    release_stage_id=merged.id,
                    result_id=result_id,
                )
            )

        await self._session.flush()
        return await self.get(merged.id)

    async def add_result_link(self, stage_id: UUID, result_id: UUID) -> None:
        """Связать этап с результатом (идемпотентно, merge ассоциации)."""
        await self._session.merge(
            ReleaseStageResultModel(
                release_stage_id=stage_id,
                result_id=result_id,
            )
        )
        await self._session.flush()

    async def result_ids(self, stage_id: UUID) -> list[UUID]:
        stmt = select(ReleaseStageResultModel.result_id).where(
            ReleaseStageResultModel.release_stage_id == stage_id
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def project_id_of(self, stage_id: UUID) -> UUID | None:
        """Проект этапа без чтения стадии (гейт доступа, S-3 аудита Г12).

        `get()` маппит стадию и на дефектной строке бросает
        `UnknownStageError`; для решения о доступе нужен только
        `project_id`, поэтому он читается отдельным запросом.
        """
        stmt = select(ReleaseStageModel.project_id).where(
            ReleaseStageModel.id == stage_id
        )
        result = await self._session.execute(stmt)
        return result.scalars().first()

    # ---------- Mapping ----------

    def _to_domain(
        self,
        model: ReleaseStageModel,
        result_ids: list[UUID] | None = None,
    ) -> ReleaseStage:
        return ReleaseStage(
            id=model.id,
            project_id=model.project_id,
            name=model.name,
            # Терпимое чтение (Д2): неизвестная стадия в строке — внятный
            # отказ домена с фактическим значением, а не `ValueError` из
            # конструктора `StageType` и не молчаливая подмена на `PD`.
            stage=stage_from_db(
                model.stage, object_label=f"релиз-этап {model.id}"
            ),
            status=model.status,
            planned_start_date=model.planned_start_date,
            planned_end_date=model.planned_end_date,
            actual_start_date=model.actual_start_date,
            actual_end_date=model.actual_end_date,
            section_codes=list(model.section_codes or []),
            result_ids=result_ids or [],
            spine_external_id=model.spine_external_id,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )

    @staticmethod
    def _to_model(domain: ReleaseStage) -> ReleaseStageModel:
        return ReleaseStageModel(
            id=domain.id,
            project_id=domain.project_id,
            name=domain.name,
            stage=domain.stage.value,
            status=domain.status,
            planned_start_date=domain.planned_start_date,
            planned_end_date=domain.planned_end_date,
            actual_start_date=domain.actual_start_date,
            actual_end_date=domain.actual_end_date,
            section_codes=list(domain.section_codes or []),
            spine_external_id=domain.spine_external_id,
        )
