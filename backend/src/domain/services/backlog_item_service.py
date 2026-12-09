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
в нормо-часах > 0, раздел ПП № 87 из справочного перечня, приоритет 1–5,
`order_index >= 0`. Критерии «дисциплина / исполнитель / финансовый этап /
потребительская ценность» остаются на человеке. Оценка свыше
`GRANULARITY_SPLIT_HINT_NORM_HOURS` (1200 н/ч) — предупреждение
«делить по критерию 5 (срок)», не блокирует создание.

Без эндпоинтов и UI: точка входа появится в 5.2/5.3.
"""

from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from backend.src.domain.entities.backlog_item import BacklogItem, GranularityIssue
from backend.src.domain.entities.release_stage import ReleaseStage
from backend.src.domain.ports.repositories import (
    BacklogItemRepository,
    DecisionRepository,
    PremiseRepository,
    ReleaseStageRepository,
)
from backend.src.domain.value_objects.enums import (
    BacklogItemState,
    DecisionState,
    ReleaseStageStatus,
)

# Справочник используемых кодов разделов (не строго перечень разделов
# ПП РФ № 87: включает подразделы и служебные коды). Расширяется по мере
# ввода разделов в проектах.
SECTION_CODE_REGISTRY: frozenset[str] = frozenset(
    {
        "ПЗ",  # Пояснительная записка
        "СХ",  # Схема планировочной организации земельного участка
        "АР",  # Архитектурные решения
        "КР",  # Конструктивные решения
        "ИО",  # Инженерное оборудование, сети, системы
        "ЭС",  # Электроснабжение
        "ЭОМ",  # Электрооборудование и электроосвещение
        "ОВ",  # Отопление и вентиляция
        "ВК",  # Водоснабжение и водоотведение
        "СС",  # Связь и сигнализация
        "ГС",  # Газоснабжение
        "ТК",  # Технологические решения
        "ПОС",  # Проект организации строительства
        "ПОД",  # Проект организации работ по сносу
        "ООС",  # Охрана окружающей среды
        "ПБ",  # Пожарная безопасность
        "ОДИ",  # Доступность маломобильных групп
        "СМ",  # Сметная документация
        "ИД",  # Иная документация
    }
)

# Порог предупреждения «делить» по критерию 5 (срок), DOMAIN.md §3.8.
GRANULARITY_SPLIT_HINT_NORM_HOURS: int = 1200

# Минимальная длина формулировки элемента состава работ.
MIN_FORMULATION_LENGTH: int = 10


def validate_granularity(
    formulation: str,
    estimate_norm_hours: Decimal | int | float,
    priority: int,
    section_code: str,
    order_index: int = 0,
) -> list[GranularityIssue]:
    """Проверить элемент состава работ по DOMAIN.md §3.8.

    Чистая функция без БД: те же правила применяет `BacklogItemService`.

    Args:
        formulation: Формулировка элемента.
        estimate_norm_hours: Оценка в нормо-часах.
        priority: Приоритет 1–5.
        section_code: Раздел ПП № 87.
        order_index: Порядок в составе.

    Returns:
        Список замечаний: `severity="error"` блокируют создание,
        `severity="warning"` — рекомендация разбиения.
    """
    issues: list[GranularityIssue] = []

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

    if not (section_code or "").strip():
        issues.append(
            GranularityIssue(
                field="section_code",
                message="раздел ПП № 87 не задан",
                severity="error",
            )
        )
    elif section_code not in SECTION_CODE_REGISTRY:
        issues.append(
            GranularityIssue(
                field="section_code",
                message=f"неизвестный код раздела: {section_code!r}",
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


class BacklogItemService:
    """Сервис создания элементов состава работ (правило «вводная → элемент»)."""

    def __init__(
        self,
        backlog_repo: BacklogItemRepository,
        stage_repo: ReleaseStageRepository,
        premise_repo: PremiseRepository,
        decision_repo: DecisionRepository,
    ) -> None:
        self._backlog_repo = backlog_repo
        self._stage_repo = stage_repo
        self._premise_repo = premise_repo
        self._decision_repo = decision_repo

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

        warnings = self._validate(
            formulation, estimate_norm_hours, priority, section_code, order_index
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

        warnings = self._validate(
            formulation, estimate_norm_hours, priority, section_code, order_index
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

    def _validate(
        self,
        formulation: str,
        estimate_norm_hours: Decimal,
        priority: int,
        section_code: str,
        order_index: int,
    ) -> list[GranularityIssue]:
        """Проверить гранулярность: ошибки → ValueError, предупреждения → список."""
        issues = validate_granularity(
            formulation,
            estimate_norm_hours,
            priority,
            section_code,
            order_index,
        )
        errors = [i for i in issues if i.severity == "error"]
        if errors:
            details = "; ".join(f"{i.field}: {i.message}" for i in errors)
            raise ValueError(f"элемент не гранулярен: {details}")
        return [i for i in issues if i.severity == "warning"]
