"""Доменная сущность ProjectSection (раздел проекта).

Раздел — **сущность проекта**, а не константа кода (план
`_analysis/plan_roles_v3.md`, §1.3–§1.5, подзадача R1.3). Форма — по образцу
`Section` в СОД (`models.py:170-189`), отличия сознательные:

- `id` — UUID (правило репозитория ГИП-Ассистента, смешивать типы PK незачем);
- нет `folder_template` (в ГИП-Ассистенте нет структуры папок);
- нет `full_code` (в этом пакете не вводится: у `projects` нет `base_code`);
- нет `is_active` (деактивация заменена правилом «используемый раздел не
  удаляется», П-5).

`code` — неизменяемая часть после появления ссылок (правило П-4): это ключ
стыковки со спайном и СОД, а строки `section_code` в фактах
(`backlog_items`, `tasks`, `cross_tasks`, `documents`) остаются строками.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID, uuid4

from backend.src.domain.value_objects.enums import SectionMirrorState, SectionOrigin

#: Максимальная длина кода раздела. Согласована с кодом фактов
#: (`tasks.section_code`/`to_section_code`, `cross_tasks.*_section_code`,
#: `documents.section_code` — `VARCHAR(50)`, DTO допускают `max_length=50`) и
#: с колонкой `project_sections.code` после ревизии `e1f2a3b4c5d6` (аудит P-3).
#: Прежние 20 «как `Section.code` в СОД» были рассинхронизацией: сид копирует
#: коды фактов в справочник, и код длиннее 20 ронял бы сид/CLI усечением.
SECTION_CODE_MAX_LENGTH: int = 50

#: Максимальная длина названия раздела — как `Section.name` в СОД.
SECTION_NAME_MAX_LENGTH: int = 255


class ProjectSectionConflictError(Exception):
    """Конфликт правила разделов проекта (доменное правило, не ошибка БД).

    Возникает, когда:
    - код раздела уже занят в проекте (`UNIQUE(project_id, code)`);
    - раздел используется фактами, и его код пытаются переименовать (П-4);
    - используемый раздел пытаются удалить (П-5).

    Отдельный класс, а не `ValueError`: вызывающий слой (роуты R2.6)
    отображает его в 409 Conflict, а не в 422.
    """


class ProjectSectionNotFoundError(Exception):
    """Раздел проекта не найден (роуты отображают в 404)."""


@dataclass
class ProjectSection:
    """Раздел проекта (строка `project_sections`).

    Args:
        project_id: Проект-владелец раздела.
        code: Код раздела (уникален в проекте, <= 50 символов — как код факта).
        name: Название раздела (по умолчанию равно коду при внешнем вводе).
        order: Порядок в составе (0 — по умолчанию, сортировка по возрастанию).

    Kwargs:
        id: UUID раздела (нужен для join-таблиц `project_member_sections`).
        created_at: Дата создания.
        updated_at: Дата обновления.
    """

    project_id: UUID
    code: str
    name: str
    order: int = 0
    #: Состояние строки как зеркала состава СОД (ред. 2.1 §3.4). ГИП собственной
    #: правды по разделам не ведёт (П1): значение меняет только применение
    #: снимка К0-a, ручного редактирования состояния нет.
    mirror_state: SectionMirrorState = SectionMirrorState.ACTIVE
    #: Происхождение раздела по данным СОД (К0-a, §3.2): `preset` / `manual` /
    #: `assigned`. Диагностика, не права: ГИП по нему ничего не решает, а
    #: локальная правка признака не выживает — следующий pull перезаписывает
    #: его значением СОД (§3.4). `None` — СОД происхождение не сообщил
    #: (поле отсутствовало в снимке); известное значение в этом случае НЕ
    #: стирается — «не сообщили» не равно «происхождения нет».
    origin: SectionOrigin | None = None
    #: Инициатор задания ГИП (отображаемое имя, не UUID) — только для
    #: `origin="assigned"` (§3.2, §3.7); у прочих значений `None`.
    assigned_by_label: str | None = None
    #: Момент задания ГИП — только для `origin="assigned"` (§3.2, §3.7).
    assigned_at: datetime | None = None
    id: UUID = field(default_factory=uuid4)
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def rename(self, name: str) -> None:
        """Переименовать раздел (правило П-4 запрещает только смену `code`)."""
        cleaned = (name or "").strip()
        if not cleaned:
            raise ValueError("название раздела не может быть пустым")
        self.name = cleaned

    def reorder(self, order: int) -> None:
        """Изменить порядок раздела."""
        if order < 0:
            raise ValueError("порядок раздела не может быть отрицательным")
        self.order = order

    def apply_mirror(
        self,
        *,
        name: str,
        order: int,
        mirror_state: SectionMirrorState = SectionMirrorState.ACTIVE,
    ) -> bool:
        """Перезаписать строку данными снимка СОД; вернуть «что-то изменилось».

        Единственный путь записи `name`/`order` из спайна (ред. 2.1 §3.4):
        локальная правка раздела не выживает, СОД побеждает. `code` не
        меняется никогда — это ключ стыковки (П-4), смена кода в СОД для v1
        запрещена контрактом (§3.4).

        Args:
            name: Наименование раздела по СОД (ПП № 87 / ГОСТ Р 21.101-2026).
            order: Порядок в составе проекта по СОД.
            mirror_state: Целевое состояние строки зеркала.

        Returns:
            `True`, если хотя бы одно поле отличается от текущего (тогда
            вызывающий сохраняет строку), иначе `False` — запись не нужна и
            повторное применение того же снимка остаётся пустым по записям.
        """
        changed = (
            self.name != name
            or self.order != order
            or self.mirror_state != mirror_state
        )
        self.name = name
        self.order = order
        self.mirror_state = mirror_state
        return changed

    def mirror_of(self, mirror_state: SectionMirrorState) -> bool:
        """Пометить строку состоянием зеркала; вернуть «что-то изменилось»."""
        if self.mirror_state == mirror_state:
            return False
        self.mirror_state = mirror_state
        return True

    def apply_provenance(
        self,
        *,
        origin: SectionOrigin | None,
        assigned_by_label: str | None,
        assigned_at: datetime | None,
    ) -> bool:
        """Перезаписать признаки происхождения значением снимка СОД (§3.2).

        Единственный путь записи `origin`/`assigned_*` из спайна: ручная правка
        признака в ГИП не выживает — следующий pull перекрывает её значением
        СОД (§3.4). Признак «задано ГИП» (`origin="assigned"`) не даёт ГИП
        никаких прав (П7): он только объясняет человеку, откуда взялся раздел.

        Правила:
        - `origin is None` — в снимке происхождение **не сообщено** (поле
          отсутствовало): строка не меняется, известное значение не стирается;
        - `origin is ASSIGNED` — сохраняются спутники `assigned_by_label` и
          `assigned_at` (что пришло, то и пишем: их отсутствие — дефект
          источника, а не повод выдумать значение);
        - прочие `origin` — спутники обнуляются: у `preset`/`manual` их быть не
          может, и после ручной правки в СОД признак задания **снимается**
          (§3.7).

        Returns:
            `True`, если хотя бы одно поле отличается от текущего.
        """
        if origin is None:
            return False
        keep_assignment = origin is SectionOrigin.ASSIGNED
        label = assigned_by_label if keep_assignment else None
        moment = assigned_at if keep_assignment else None
        changed = (
            self.origin is not origin
            or self.assigned_by_label != label
            or self.assigned_at != moment
        )
        self.origin = origin
        self.assigned_by_label = label
        self.assigned_at = moment
        return changed
