"""Пресеты разделов проекта (стартовый набор, а не источник истины).

Источник истины по составу разделов проекта — данные проекта
(`project_sections`), а не этот модуль (план `_analysis/plan_roles_v3.md`,
§1.5). Здесь живёт **стартовый набор**, которым проект заполняется при
создании (подзадача R1.5) и который позволяет начать работу, пока
справочник не синхронизирован с СОД (§2.4: источник истины — СОД,
обмен — будущий контракт, в этом пакете не реализован).

До подзадачи R1.3 набор был `frozenset` из 19 кодов внутри
`domain/services/backlog_item_service.py` и одновременно играл роль
валидатора («неизвестный код раздела»). Теперь:

- проекты хранят свои разделы в БД (таблица `project_sections`);
- валидация выполняется по **кодам проекта**, переданным снаружи
  (`validate_granularity(..., allowed_section_codes)`), — домен остаётся
  без I/O;
- этот модуль — только заготовка данных для сида.

**Пресет выбирается по стадии проекта** (решение владельца, подзадача R1.5):
стадии ПД (`EP`, `PP`, `PD`) получают ПД-пресет из 19 кодов, стадия `RD` —
РД-пресет из 11 базовых марок. Состав и коды совпадают с марками в СОД
(`PD_SECTIONS` / `RD_SECTIONS`, `project_templates.py:62-195` и `:257-272`) —
это условие будущей синхронизации (§2.4). Коды **не переименовываются**
(правило П-4 пакета): они же ключ стыковки со спайном и СОД.

Перечень ПД не является строго перечнем разделов ПП РФ № 87: включает
подразделы и служебные коды — так было в исходной константе, состав
сохранён как есть.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable
from dataclasses import dataclass

from backend.src.domain.value_objects.enums import StageType


@dataclass(frozen=True)
class SectionPreset:
    """Строка пресета: код раздела, название и порядок.

    Args:
        code: Код раздела (<= 20 символов, как `project_sections.code`).
        name: Название раздела.
        order: Порядок в составе (с 1).
    """

    code: str
    name: str
    order: int


#: 19 кодов разделов ПД — стартовый набор проекта (перенос из константы
#: реестра разделов, жившей в `domain/services/backlog_item_service.py`;
#: состав не менялся).
PD_PRESET_19: tuple[SectionPreset, ...] = (
    SectionPreset("ПЗ", "Пояснительная записка", 1),
    SectionPreset("СХ", "Схема планировочной организации земельного участка", 2),
    SectionPreset("АР", "Архитектурные решения", 3),
    SectionPreset("КР", "Конструктивные решения", 4),
    SectionPreset("ИО", "Инженерное оборудование, сети, системы", 5),
    SectionPreset("ЭС", "Электроснабжение", 6),
    SectionPreset("ЭОМ", "Электрооборудование и электроосвещение", 7),
    SectionPreset("ОВ", "Отопление и вентиляция", 8),
    SectionPreset("ВК", "Водоснабжение и водоотведение", 9),
    SectionPreset("СС", "Связь и сигнализация", 10),
    SectionPreset("ГС", "Газоснабжение", 11),
    SectionPreset("ТК", "Технологические решения", 12),
    SectionPreset("ПОС", "Проект организации строительства", 13),
    SectionPreset("ПОД", "Проект организации работ по сносу", 14),
    SectionPreset("ООС", "Охрана окружающей среды", 15),
    SectionPreset("ПБ", "Пожарная безопасность", 16),
    SectionPreset("ОДИ", "Доступность маломобильных групп", 17),
    SectionPreset("СМ", "Сметная документация", 18),
    SectionPreset("ИД", "Иная документация", 19),
)

#: 11 базовых марок РД — стартовый набор проекта стадии `RD`.
#: Состав и порядок — как `RD_SECTIONS` в СОД (`project_templates.py:257-272`,
#: шаблон `RD_GOST`); коды `СПА`, `АК`, `ТХ` — наследуемые марки СОД, поэтому
#: переносятся как есть (канонизация — дело СОД, не ГИП-Ассистента).
RD_PRESET_11: tuple[SectionPreset, ...] = (
    SectionPreset("АР", "Архитектурные решения", 1),
    SectionPreset("КР", "Конструктивные решения", 2),
    SectionPreset("КЖ", "Конструкции железобетонные", 3),
    SectionPreset("КМ", "Конструкции металлические", 4),
    SectionPreset("ОВ", "Отопление, вентиляция и кондиционирование", 5),
    SectionPreset("ВК", "Внутренние системы водоснабжения и канализации", 6),
    SectionPreset(
        "ЭОМ",
        "Силовое электрооборудование и электрическое освещение (внутреннее)",
        7,
    ),
    SectionPreset("СПА", "Системы пожарной автоматики", 8),
    SectionPreset("СС", "Сети связи", 9),
    SectionPreset("АК", "Автоматизация комплексная", 10),
    SectionPreset("ТХ", "Технология производства", 11),
)

#: Пресет по умолчанию: проекты заполняются им при создании (R1.5).
#: Пресетов по `(стадия × тип объекта)` в этом пакете нет: у `projects` есть
#: `stage`, но нет `object_type` (решение Q-5 плана).
DEFAULT_SECTION_PRESET: tuple[SectionPreset, ...] = PD_PRESET_19

#: Стадии, которым соответствует ПД-пресет. `EP` и `PP` — тоже ПД-пресет:
#: решение владельца «для EP/PP — ПД-пресет» (стадия проекта, не тип объекта).
PD_STAGES: frozenset[str] = frozenset(
    {StageType.EP.value, StageType.PP.value, StageType.PD.value}
)


def preset_for_stage(stage: str | StageType | None) -> tuple[SectionPreset, ...]:
    """Стартовый набор разделов по стадии проекта.

    Args:
        stage: Значение `projects.stage` (`EP`/`PP`/`PD`/`RD`) или `None`.

    Returns:
        `RD_PRESET_11` для стадии РД, иначе `DEFAULT_SECTION_PRESET` (ПД).
        Неизвестная/пустая стадия не роняет сид: проект получает ПД-пресет,
        потому что ПД — стадия по умолчанию (`projects.stage default 'PD'`).
    """
    value = stage.value if isinstance(stage, StageType) else stage
    if isinstance(value, str) and value.strip().upper() == StageType.RD.value:
        return RD_PRESET_11
    return DEFAULT_SECTION_PRESET


def preset_codes(preset: Iterable[SectionPreset]) -> frozenset[str]:
    """Коды пресета — для сида и тестов (не для валидации бизнес-правил)."""
    return frozenset(item.code for item in preset)


def normalize_codes(codes: Collection[str]) -> frozenset[str]:
    """Нормализовать список кодов раздела: обрезка пробелов, без пустых.

    Доменная функция без I/O: используется и валидатором гранулярности,
    и сервисом разделов.
    """
    return frozenset(code.strip() for code in codes if (code or "").strip())
