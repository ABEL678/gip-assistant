"""Доменная сущность RootCauseNode (узел дерева причин сбоя).

Пакет 2 плана `docs/tasks/management_methods_plan.md`, онтология DOMAIN §6.1.
«5 почему» и диаграмма Исикавы — **две визуализации одного дерева**:
структуру, глубину и категории даёт система, формулировки причин — ГИП
(DOMAIN §2: «система предлагает — ГИП утверждает»). ИИ-предложение причин —
отдельный шаг, не пакет 2.

Дерево привязано к факту полиморфной парой `(source_type, source_id)` и
ключом `source_key` (external_id замечания внутри протокола). Ссылка без FK
(прецедент `external_id_links`): факт живёт в другой таблице и не редактируется.

Инварианты проверяются доменом **до записи**:

* текст причины непустой (≤ 1000 символов), категория ≤ 50;
* `parent` — в том же проекте и в том же источнике (`source_type`, `source_id`,
  `source_key`), глубина ребёнка = глубина родителя + 1 (корень = 0),
  жёсткий предел глубины — 8; у корневой причины не может быть дочерних
  причин (она — лист);
* корневая причина (`is_root_cause`) — только у листа и ровно одна на дерево;
  при повторной пометке прежняя снимается сервисом;
* `source_key` (external_id замечания в протоколе) допустим только для
  `CauseSourceType.REMARK`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID, uuid4

from backend.src.domain.value_objects.enums import CauseSourceType

#: Максимальная длина текста причины (`root_cause_nodes.text`).
ROOT_CAUSE_TEXT_MAX_LENGTH: int = 1000
#: Максимальная длина категории Исикавы (`root_cause_nodes.category`).
ROOT_CAUSE_CATEGORY_MAX_LENGTH: int = 50
#: Максимальная длина ключа замечания (`root_cause_nodes.source_key`).
ROOT_CAUSE_SOURCE_KEY_MAX_LENGTH: int = 100
#: Жёсткий предел глубины дерева: корень — 0, лист — не глубже 8.
ROOT_CAUSE_MAX_DEPTH: int = 8


class RootCauseInvariantError(ValueError):
    """Нарушен инвариант дерева причин (ответ API — 422).

    Наследуется от `ValueError` намеренно: это отказ валидации входа, а не
    дефект собственных данных. Сообщение перечисляет нарушенные правила.
    """


@dataclass
class RootCauseNode:
    """Узел дерева причин.

    Args:
        project_id: UUID проекта (периметр; FK `projects` CASCADE).
        source_type: Тип факта-источника (замечание, стоп-сигнал, …).
        source_id: UUID факта-источника (полиморфно, без FK).
        text: Формулировка причины (непустая, ≤ 1000 символов).

    Kwargs:
        source_key: external_id замечания внутри протокола (≤ 100 символов).
        parent_id: Родительский узел (None — корень дерева, глубина 0).
        category: Категория Исикавы (≤ 50 символов).
        is_root_cause: Корневая причина — только у листа, одна на дерево.
        depth: Глубина узла (корень = 0, ребёнок = родитель + 1).
        created_by: Автор формулировки (FK `users` SET NULL).
        id: UUID узла.
        created_at / updated_at: Метки времени строки.
    """

    project_id: UUID
    source_type: CauseSourceType
    source_id: UUID
    text: str
    source_key: str | None = None
    parent_id: UUID | None = None
    category: str | None = None
    is_root_cause: bool = False
    depth: int = 0
    created_by: UUID | None = None
    id: UUID = field(default_factory=uuid4)
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def source_identity(self) -> tuple[CauseSourceType, UUID, str | None]:
        """Ключ дерева: тип факта + его UUID + ключ замечания."""
        return (self.source_type, self.source_id, self.source_key)


def normalize_root_cause_text(text: str) -> str:
    """Проверить и нормализовать формулировку причины (непустая, ≤ 1000)."""
    value = (text or "").strip()
    if not value:
        raise RootCauseInvariantError("формулировка причины не может быть пустой")
    if len(value) > ROOT_CAUSE_TEXT_MAX_LENGTH:
        raise RootCauseInvariantError(
            f"формулировка причины длиннее {ROOT_CAUSE_TEXT_MAX_LENGTH} символов"
        )
    return value


def normalize_root_cause_category(category: str | None) -> str | None:
    """Проверить категорию Исикавы (≤ 50 символов; пустая — None)."""
    if category is None:
        return None
    value = category.strip()
    if not value:
        return None
    if len(value) > ROOT_CAUSE_CATEGORY_MAX_LENGTH:
        raise RootCauseInvariantError(
            f"категория длиннее {ROOT_CAUSE_CATEGORY_MAX_LENGTH} символов"
        )
    return value


def normalize_source_key(source_key: str | None) -> str | None:
    """Проверить ключ замечания внутри протокола (≤ 100 символов)."""
    if source_key is None:
        return None
    value = source_key.strip()
    if not value:
        return None
    if len(value) > ROOT_CAUSE_SOURCE_KEY_MAX_LENGTH:
        raise RootCauseInvariantError(
            f"ключ факта длиннее {ROOT_CAUSE_SOURCE_KEY_MAX_LENGTH} символов"
        )
    return value


def ensure_source_key_allowed(
    source_type: CauseSourceType, source_key: str | None
) -> None:
    """Ключ замечания допустим только для источника `remark`.

    Для остальных типов (`stop_flag`, `overdue_task`, `presentation_rejected`)
    ключ дробил бы дерево факта и обходил правило «одна корневая причина на
    факт» (уникальность считается по ключу дерева).

    Raises:
        RootCauseInvariantError: непустой ключ при типе, отличном от `remark`.
    """
    if source_key is None:
        return
    if source_type != CauseSourceType.REMARK:
        raise RootCauseInvariantError(
            "ключ допустим только для замечания протокола: "
            f"источник {source_type.value} не имеет ключей замечаний"
        )


def validate_parent_link(node: RootCauseNode, parent: RootCauseNode | None) -> int:
    """Проверить размещение узла под родителем и вернуть его глубину.

    Правила: родитель — из того же проекта и того же дерева (тип, UUID и
    ключ факта совпадают); у корневой причины не может быть дочерних причин;
    глубина ребёнка = глубина родителя + 1; предел глубины —
    `ROOT_CAUSE_MAX_DEPTH`. `parent is None` — корень дерева (глубина 0).

    Raises:
        RootCauseInvariantError: перечисление нарушенных правил.
    """
    if parent is None:
        if node.parent_id is not None:
            raise RootCauseInvariantError(
                f"родительский узел не найден: {node.parent_id}"
            )
        return 0

    violations: list[str] = []
    if parent.project_id != node.project_id:
        violations.append("родительский узел относится к другому проекту")
    if parent.source_identity() != node.source_identity():
        violations.append(
            "родительский узел относится к другому факту-источнику"
        )
    if parent.is_root_cause:
        violations.append(
            "у корневой причины не может быть дочерних причин"
        )
    depth = parent.depth + 1
    if depth > ROOT_CAUSE_MAX_DEPTH:
        violations.append(
            f"глубина дерева причин превышает предел {ROOT_CAUSE_MAX_DEPTH}"
        )
    if violations:
        raise RootCauseInvariantError("; ".join(violations))
    return depth


def validate_root_cause_promotion(
    nodes: list[RootCauseNode], node: RootCauseNode
) -> list[RootCauseNode]:
    """Проверить, что корневой причиной может стать узел, и вернуть прежние.

    Правила: корневая причина — только лист (у узла нет детей); на дерево
    ровно одна корневая причина — прежняя при повторной пометке снимается
    (возвращается вызывающему сервису списком для сохранения).

    Args:
        nodes: Все узлы дерева (того же факта-источника).
        node: Узел, который помечается корневой причиной.

    Returns:
        Узлы, у которых нужно снять прежнюю пометку (кроме самого `node`).

    Raises:
        RootCauseInvariantError: у узла есть дочерние узлы.
    """
    if any(item.parent_id == node.id for item in nodes):
        raise RootCauseInvariantError(
            "корневая причина — только лист дерева: у узла есть дочерние причины"
        )
    return [
        item
        for item in nodes
        if item.is_root_cause and item.id != node.id
    ]
