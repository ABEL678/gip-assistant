"""BacklogItemService — правило «вводная/решение → элемент состава работ».

Шаг 5.1 (пакет 7.1). Создание элемента состава выполняется по двум
источникам:

- `create_from_premise` — из **действующей** вводной (`premise.actual is True`,
  не отозванной). Формальное поле «утверждение вводной» появится решением
  пакета 7.x; существующую сущность `Premise` не меняем (МАСТЕР-СПЕКА 8.0 §5).
- `create_from_decision` — из **принятого** решения (`DecisionState.ACCEPTED`,
  строгий критерий): «решение без следа вниз не передаётся» (МАСТЕР-СПЕКА §0.6),
  элемент состава — след решения.

Валидатор гранулярности — по DOMAIN.md §3.8 (пять критериев томов).
Машинно-проверяемые признаки: формулировка не короче 10 символов, оценка
в нормо-часах > 0, раздел из **справочника разделов проекта**
(`project_sections`, подзадача R1.3), приоритет 1–5, `order_index >= 0`.
Критерии «дисциплина / исполнитель / финансовый этап / потребительская
ценность» остаются на человеке. Оценка свыше
`GRANULARITY_SPLIT_HINT_NORM_HOURS` (1200 н/ч) — предупреждение
«делить по критерию 5 (срок)», не блокирует создание.

Без эндпоинтов и UI: точка входа появится в 5.2/5.3.
"""

from __future__ import annotations

import re
from collections.abc import Collection
from decimal import Decimal
from uuid import UUID

from backend.src.domain.entities.backlog_item import BacklogItem, GranularityIssue
from backend.src.domain.entities.release_stage import ReleaseStage
from backend.src.domain.ports.repositories import (
    BacklogItemRepository,
    DecisionRepository,
    PremiseRepository,
    ProjectSectionRepository,
    ReleaseStageRepository,
)
from backend.src.domain.value_objects.enums import (
    BacklogItemState,
    DecisionState,
    ReleaseStageStatus,
)
from backend.src.domain.value_objects.section_presets import normalize_codes

# Порог предупреждения «делить» по критерию 5 (срок), DOMAIN.md §3.8.
GRANULARITY_SPLIT_HINT_NORM_HOURS: int = 1200

# Минимальная длина формулировки элемента состава работ.
MIN_FORMULATION_LENGTH: int = 10


def validate_granularity(
    formulation: str,
    estimate_norm_hours: Decimal | int | float,
    priority: int,
    section_code: str,
    allowed_section_codes: Collection[str],
    order_index: int = 0,
) -> list[GranularityIssue]:
    """Проверить элемент состава работ по DOMAIN.md §3.8.

    Чистая функция без БД и без I/O: список допустимых кодов приходит
    аргументом от вызывающего слоя (подзадача R1.3). Источник истины —
    справочник разделов **проекта** (таблица `project_sections`), а не
    константа в коде: набор кодов расширяется данными проекта.

    Args:
        formulation: Формулировка элемента.
        estimate_norm_hours: Оценка в нормо-часах.
        priority: Приоритет 1–5.
        section_code: Код раздела проекта.
        allowed_section_codes: Коды разделов проекта (пустой список — ошибка:
            у проекта нет ни одного раздела).
        order_index: Порядок в составе.

    Returns:
        Список замечаний: `severity="error"` блокируют создание,
        `severity="warning"` — рекомендация разбиения.
    """
    issues: list[GranularityIssue] = []
    allowed = normalize_codes(allowed_section_codes)
    code = (section_code or "").strip()

    if len((formulation or "").strip()) < MIN_FORMULATION_LENGTH:
        issues.append(
            GranularityIssue(
                field="formulation",
                message=(
                    f"формулировка короче {MIN_FORMULATION_LENGTH} символов — "
                    "не гранулярна (DOMAIN §3.8)"
                ),
                severity="error",
            )
        )

    if Decimal(str(estimate_norm_hours)) <= 0:
        issues.append(
            GranularityIssue(
                field="estimate_norm_hours",
                message="оценка в нормо-часах должна быть > 0",
                severity="error",
            )
        )
    elif Decimal(str(estimate_norm_hours)) > GRANULARITY_SPLIT_HINT_NORM_HOURS:
        issues.append(
            GranularityIssue(
                field="estimate_norm_hours",
                message=(
                    f"оценка больше {GRANULARITY_SPLIT_HINT_NORM_HOURS} н/ч — "
                    "делить (критерий 5 — срок, DOMAIN §3.8)"
                ),
                severity="warning",
            )
        )

    if not code:
        issues.append(
            GranularityIssue(
                field="section_code",
                message="раздел ПП № 87 не задан",
                severity="error",
            )
        )
    elif not allowed:
        issues.append(
            GranularityIssue(
                field="section_code",
                message=(
                    "раздел ПП № 87 не задан: справочник разделов проекта пуст "
                    "(project_sections)"
                ),
                severity="error",
            )
        )
    elif code not in allowed:
        issues.append(
            GranularityIssue(
                field="section_code",
                message=f"неизвестный код раздела: {code!r}",
                severity="error",
            )
        )

    if not 1 <= priority <= 5:
        issues.append(
            GranularityIssue(
                field="priority",
                message="приоритет должен быть в диапазоне 1–5",
                severity="error",
            )
        )

    if order_index < 0:
        issues.append(
            GranularityIssue(
                field="order_index",
                message="порядок в составе не может быть отрицательным",
                severity="error",
            )
        )

    return issues


def smart_warnings(formulation: str) -> list[GranularityIssue]:
    """SMART-предупреждения элемента состава (шаг 1.3 плана методик).

    Чистая функция; аналог `smart_goal_warnings` у цели. Предупреждения
    **не блокируют** создание (решение владельца Д4) и не попадают в
    `granularity_warnings` — это отдельный список `smart_warnings`:
    существующий контракт валидатора гранулярности (ошибки/предупреждения
    §3.8) не меняется.

    Правило по данным: в формулировке нет измеримого результата — ни одного
    числа. Срок и приоритет у элемента состава задаются полями (`priority`
    обязателен и проверяется гранулярностью), поэтому «нет срока» здесь не
    оценивается: поля срока у `BacklogItem` нет.

    Args:
        formulation: Формулировка элемента состава работ.

    Returns:
        Список предупреждений (`severity="warning"`).
    """
    warnings: list[GranularityIssue] = []
    if not re.search(r"\d", formulation or ""):
        warnings.append(
            GranularityIssue(
                field="formulation",
                message=(
                    "SMART: в формулировке нет измеримого результата "
                    "(ни одного числа)"
                ),
                severity="warning",
            )
        )
    return warnings


class BacklogItemService:
    """Сервис создания элементов состава работ (правило «вводная → элемент»)."""

    def __init__(
        self,
        backlog_repo: BacklogItemRepository,
        stage_repo: ReleaseStageRepository,
        premise_repo: PremiseRepository,
        decision_repo: DecisionRepository,
        section_repo: ProjectSectionRepository,
    ) -> None:
        self._backlog_repo = backlog_repo
        self._stage_repo = stage_repo
        self._premise_repo = premise_repo
        self._decision_repo = decision_repo
        self._section_repo = section_repo

    async def create_from_premise(
        self,
        premise_id: UUID,
        release_stage_id: UUID,
        formulation: str,
        estimate_norm_hours: Decimal,
        priority: int,
        section_code: str,
        order_index: int = 0,
    ) -> BacklogItem:
        """Создать элемент состава из действующей вводной.

        Критерий источника — `premise.actual is True` («действующая вводная»,
        не отозванная). Формальное поле утверждения вводной — решение пакета
        7.x; сущность `Premise` в шаге 5.1 не меняется.

        Args:
            premise_id: UUID вводной-источника.
            release_stage_id: UUID релиз-этапа.
            formulation: Формулировка элемента.
            estimate_norm_hours: Оценка в нормо-часах.
            priority: Приоритет 1–5.
            section_code: Раздел ПП № 87.
            order_index: Порядок в составе.

        Returns:
            Сохранённый элемент; предупреждения валидатора — в
            `BacklogItem.granularity_warnings`.

        Raises:
            ValueError: вводная не найдена/не действует, этап не найден/отменён,
                проекты не совпадают, есть ошибки гранулярности.
        """
        premise = await self._premise_repo.get_by_id(premise_id)
        if premise is None:
            raise ValueError(f"вводная не найдена: {premise_id}")
        if premise.actual is not True:
            raise ValueError("вводная не действует (actual=False)")

        stage = await self._get_stage(release_stage_id)
        self._check_same_project(premise.project_id, stage)

        warnings = await self._validate(
            stage.project_id,
            formulation,
            estimate_norm_hours,
            priority,
            section_code,
            order_index,
        )

        item = BacklogItem(
            project_id=stage.project_id,
            release_stage_id=stage.id,
            formulation=formulation,
            estimate_norm_hours=Decimal(str(estimate_norm_hours)),
            priority=priority,
            section_code=section_code,
            order_index=order_index,
            state=BacklogItemState.DRAFT,
            premise_ids=[premise.id],
        )
        saved = await self._backlog_repo.save(item)
        saved.granularity_warnings = warnings
        saved.smart_warnings = smart_warnings(formulation)
        return saved

    async def create_from_decision(
        self,
        decision_id: UUID,
        release_stage_id: UUID,
        formulation: str,
        estimate_norm_hours: Decimal,
        priority: int,
        section_code: str,
        order_index: int = 0,
    ) -> BacklogItem:
        """Создать элемент состава из принятого решения (`ACCEPTED`).

        Строгий критерий: решение без следа вниз не передаётся
        (МАСТЕР-СПЕКА §0.6) — элемент состава и есть след. Вводные решения
        копируются в M:N `backlog_item_premises`.

        Args:
            decision_id: UUID решения-источника.
            release_stage_id: UUID релиз-этапа.
            formulation: Формулировка элемента.
            estimate_norm_hours: Оценка в нормо-часах.
            priority: Приоритет 1–5.
            section_code: Раздел ПП № 87.
            order_index: Порядок в составе.

        Returns:
            Сохранённый элемент; предупреждения валидатора — в
            `BacklogItem.granularity_warnings`.

        Raises:
            ValueError: решение не найдено/не принято, этап не найден/отменён,
                проекты не совпадают, есть ошибки гранулярности.
        """
        decision = await self._decision_repo.get_by_id(decision_id)
        if decision is None:
            raise ValueError(f"решение не найдено: {decision_id}")
        if decision.state != DecisionState.ACCEPTED:
            raise ValueError("решение не принято")

        stage = await self._get_stage(release_stage_id)
        self._check_same_project(decision.project_id, stage)

        warnings = await self._validate(
            stage.project_id,
            formulation,
            estimate_norm_hours,
            priority,
            section_code,
            order_index,
        )

        item = BacklogItem(
            project_id=stage.project_id,
            release_stage_id=stage.id,
            formulation=formulation,
            estimate_norm_hours=Decimal(str(estimate_norm_hours)),
            priority=priority,
            section_code=section_code,
            order_index=order_index,
            state=BacklogItemState.DRAFT,
            source_decision_id=decision.id,
            premise_ids=list(decision.premise_ids or []),
        )
        saved = await self._backlog_repo.save(item)
        saved.granularity_warnings = warnings
        saved.smart_warnings = smart_warnings(formulation)
        return saved

    # ---------- Внутренние проверки ----------

    async def _get_stage(self, release_stage_id: UUID) -> ReleaseStage:
        stage = await self._stage_repo.get(release_stage_id)
        if stage is None:
            raise ValueError(f"релиз-этап не найден: {release_stage_id}")
        if stage.status == ReleaseStageStatus.CANCELLED:
            raise ValueError("релиз-этап отменён (status=cancelled)")
        return stage

    @staticmethod
    def _check_same_project(source_project_id: UUID, stage: ReleaseStage) -> None:
        if source_project_id != stage.project_id:
            raise ValueError("вводная/решение и релиз-этап из разных проектов")

    async def _validate(
        self,
        project_id: UUID,
        formulation: str,
        estimate_norm_hours: Decimal,
        priority: int,
        section_code: str,
        order_index: int,
    ) -> list[GranularityIssue]:
        """Проверить гранулярность: ошибки → ValueError, предупреждения → список.

        Допустимые коды берутся из справочника разделов проекта (таблица
        `project_sections`), поэтому сам валидатор остаётся чистой функцией
        без I/O: чтение делает сервис через порт.
        """
        allowed_codes = await self._section_repo.list_codes(project_id)
        issues = validate_granularity(
            formulation,
            estimate_norm_hours,
            priority,
            section_code,
            allowed_section_codes=allowed_codes,
            order_index=order_index,
        )
        errors = [i for i in issues if i.severity == "error"]
        if errors:
            details = "; ".join(f"{i.field}: {i.message}" for i in errors)
            raise ValueError(f"элемент не гранулярен: {details}")
        return [i for i in issues if i.severity == "warning"]
