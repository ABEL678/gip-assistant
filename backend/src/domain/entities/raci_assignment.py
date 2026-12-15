"""Доменная сущность RaciAssignment (RACI-роль на объекте проекта).

Пакет 1 (шаг 1.1) плана `docs/tasks/management_methods_plan.md`. RACI — линза
над существующими данными, а не новая анкета (DOMAIN §2):

* **R** (responsible) — существующий ответственный (`tasks.assignee_id`), в
  эту таблицу не пишется (решение владельца Д1);
* **A / C / I** — строки `raci_assignments` с полиморфной ссылкой
  `(object_type, object_id)` (без FK, прецедент — `external_id_links`).

Инварианты проверяются доменом (`raci_invariants`) **до записи**; в БД те же
правила стоят последним рубежом (уникальные индексы, см. модель).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID, uuid4

from backend.src.domain.value_objects.enums import RaciObjectType, RaciRole

#: Длина кода раздела в RACI-назначении (`raci_assignments.section_code`).
RACI_SECTION_CODE_MAX_LENGTH: int = 20


class RaciInvariantError(ValueError):
    """Нарушен инвариант RACI-назначения (ответ API — 422).

    Наследуется от `ValueError` намеренно: это отказ валидации входа, а не
    дефект собственных данных (для дефектов есть `DomainDataError`). Сообщение
    перечисляет нарушенные правила — человеку его видно в ответе.
    """


@dataclass
class RaciAssignment:
    """RACI-роль (`accountable` / `consulted` / `informed`) на объекте.

    Args:
        project_id: UUID проекта (периметр; FK `projects` CASCADE).
        object_type: Тип объекта (`task` / `backlog_item` / `decision`).
        object_id: UUID объекта (полиморфно, без FK).
        role: Роль A/C/I (R — не здесь, решение Д1).

    Kwargs:
        user_id: Пользователь-субъект роли (FK `users` SET NULL).
        section_code: Код раздела ПП № 87, если роль назначена разделу, а не
            человеку.
        id: UUID назначения.
        created_at / updated_at: Метки времени строки.
    """

    project_id: UUID
    object_type: RaciObjectType
    object_id: UUID
    role: RaciRole
    user_id: UUID | None = None
    section_code: str | None = None
    id: UUID = field(default_factory=uuid4)
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def subject_key(self) -> tuple[str, str]:
        """Ключ субъекта роли: человек или раздел (ровно один из двух)."""
        if self.user_id is not None:
            return ("user", str(self.user_id))
        if self.section_code:
            return ("section", self.section_code.strip())
        return ("none", "")


def validate_raci_invariants(assignments: list[RaciAssignment]) -> None:
    """Проверить инварианты набора RACI-назначений одного объекта.

    Правила (шаг 1.1 плана):

    1. у каждого назначения ровно один субъект — `user_id` **или**
       `section_code`, не оба и не ни одного;
    2. ровно один `accountable` на объект (`object_type`, `object_id`);
    3. набор уникален по `(object_type, object_id, role, субъект)`.

    Args:
        assignments: Назначения одного объекта (замена ролей целиком).

    Raises:
        RaciInvariantError: перечисление нарушенных правил в тексте.
    """
    violations: list[str] = []

    for item in assignments:
        has_user = item.user_id is not None
        has_section = bool(item.section_code and item.section_code.strip())
        if has_user == has_section:
            violations.append(
                f"роль {item.role.value}: нужен ровно один субъект — "
                "user_id или section_code"
            )
        elif has_section and len(item.section_code.strip()) > RACI_SECTION_CODE_MAX_LENGTH:
            violations.append(
                f"роль {item.role.value}: код раздела длиннее "
                f"{RACI_SECTION_CODE_MAX_LENGTH} символов"
            )

    objects = {(item.object_type, item.object_id) for item in assignments}
    if len(objects) > 1:
        violations.append(
            "набор ролей относится к разным объектам: роли заменяются "
            "целиком по одному объекту"
        )

    accountable = [item for item in assignments if item.role == RaciRole.ACCOUNTABLE]
    if objects and len(accountable) != 1:
        violations.append(
            f"на объект должен быть ровно один accountable (сейчас {len(accountable)})"
        )

    seen: set[tuple[object, object, str, tuple[str, str]]] = set()
    for item in assignments:
        key = (item.object_type, item.object_id, item.role.value, item.subject_key())
        if key in seen:
            violations.append(
                f"роль {item.role.value} дублируется для одного субъекта"
            )
        seen.add(key)

    if violations:
        raise RaciInvariantError("; ".join(violations))
