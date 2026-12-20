"""Справочная часть демо-содержимого ЖК «Солнечный» (чистые описания).

Нормы, результаты, решения и их связи, RFI, документы и версии, типы и
экземпляры сущностей, стандарты проекта. Даты считаются от `today`.
"""

from __future__ import annotations

from datetime import date, timedelta

from backend.scripts.demo_content_specs import (
    DecisionLinkSpec,
    DecisionNormSpec,
    DecisionSpec,
    DocumentLinkSpec,
    DocumentSpec,
    EntityRecordSpec,
    EntityTypeSpec,
    NormSpec,
    ProjectStandardSpec,
    ResultSpec,
    RfiSpec,
    VersionSpec,
)
from backend.src.domain.value_objects.document import (
    DocPartType,
    DocumentKind,
    DocumentLinkType,
    LifecycleStatus,
)
from backend.src.domain.value_objects.enums import (
    DecisionLinkType,
    DecisionState,
    NormType,
    ProjectStandardType,
    RfiState,
)


def _norms() -> tuple[NormSpec, ...]:
    return (
        NormSpec(
            "ГОСТ Р 21.101-2026",
            "Система проектной документации для строительства. "
            "Основные требования к проектной и рабочей документации",
            NormType.GOST,
        ),
        NormSpec(
            "СП 54.13330.2022",
            "Здания жилые многоквартирные",
            NormType.SNIP,
        ),
        NormSpec(
            "СП 20.13330.2016",
            "Нагрузки и воздействия",
            NormType.SNIP,
        ),
        NormSpec(
            "СП 59.13330.2020",
            "Доступность зданий и сооружений для маломобильных групп населения",
            NormType.SNIP,
        ),
        NormSpec(
            "Федеральный закон № 123-ФЗ",
            "Технический регламент о требованиях пожарной безопасности",
            NormType.NPA,
        ),
    )


def _results() -> tuple[ResultSpec, ...]:
    return (
        ResultSpec(
            "Комплект проектной документации получил положительное заключение "
            "государственной экспертизы",
            "Договор № 14-ПИР/2026, п. 2.1",
        ),
        ResultSpec(
            "Проектные решения соответствуют техническому заданию и действующим нормативам",
            "ТЗ на проектирование, разд. 4",
        ),
        ResultSpec(
            "Сроки разработки разделов выдержаны по календарному плану договора",
            "Договор № 14-ПИР/2026, п. 3.1",
        ),
        ResultSpec(
            "Замечания Заказчика и экспертизы устранены в полном объёме",
            "Протоколы технических совещаний",
        ),
        ResultSpec(
            "Сметная стоимость строительства подтверждена заключением о достоверности",
            "Договор № 14-ПИР/2026, п. 2.1",
        ),
    )


_D1 = "Принять к исполнению график выдачи проектной документации, ред. 2"
_D2 = "Заказать у Заказчика уточнение состава встроенных помещений корпуса 2"
_D3 = "Перейти на актуализированную редакцию СП 59.13330.2020 для раздела ОДИ"
_D4 = "Рассмотреть вариант замены индивидуального теплового пункта на блочный"
_D5 = "Отклонить предложение по изменению этажности корпуса 3 с 16 до 12 этажей"
_D6 = "Применять СП 59.13330.2016 при разработке раздела ОДИ"


def _decisions(today: date) -> tuple[DecisionSpec, ...]:
    return (
        DecisionSpec(
            _D1,
            "Сроки выдачи разделов синхронизированы с договором № 14-ПИР/2026.",
            "График ред. 1 утратил актуальность после уточнения сроков ИОС.",
            today + timedelta(days=2),
            DecisionState.ACCEPTED,
            premise_names=(
                "Договор № 14-ПИР/2026 на выполнение проектных работ",
                "График выдачи проектной документации, ред. 1",
            ),
            goal_formulations=(
                "Завершить разработку проектной документации стадии П по всем разделам",
            ),
        ),
        DecisionSpec(
            _D2,
            "В ТЗ не указано назначение встроенных помещений на 1-м этаже корпуса 2.",
            "От состава помещений зависят разделы АР, ТХ и ИОС.",
            today + timedelta(days=3),
            DecisionState.IN_PROGRESS,
            premise_names=(
                "Техническое задание на проектирование ЖК «Солнечный»",
                "Требования Заказчика к архитектурно-планировочным решениям",
            ),
        ),
        DecisionSpec(
            _D3,
            "Редакция СП 59.13330.2016 утратила актуальность, проект ведётся по СП 59.13330.2020.",
            "Требования доступности МГН проверяются по действующей редакции.",
            today + timedelta(days=1),
            DecisionState.ACCEPTED,
            premise_names=(
                "Перечень НПА и нормативно-технических документов проекта",
            ),
            goal_formulations=(
                "Обеспечить соответствие проектных решений требованиям доступности для МГН",
            ),
        ),
        DecisionSpec(
            _D4,
            "Блочный ИТП сокращает площадь техподземелья и срок монтажа.",
            "Требуется оценить стоимость и тепловые нагрузки встроенных помещений.",
            today + timedelta(days=12),
            DecisionState.PLAN,
            premise_names=(
                "Требования Заказчика к инженерным системам",
                "Технические условия на теплоснабжение № ТС-208",
            ),
        ),
        DecisionSpec(
            _D5,
            "Изменение этажности не укладывается в ТЭП и предельную высоту по ГПЗУ.",
            "Предложение рассмотрено на техническом совещании и отклонено.",
            today - timedelta(days=1),
            DecisionState.CANCELLED,
            premise_names=(
                "Градостроительный план земельного участка № РФ-77-3-01-045-2026",
                "Техническое задание на проектирование ЖК «Солнечный»",
            ),
        ),
        DecisionSpec(
            _D6,
            "Ранее применявшаяся редакция заменена решением о переходе на СП 59.13330.2020.",
            "Историческое решение; сохранено для прослеживаемости.",
            today + timedelta(days=1),
            DecisionState.REPLACED,
            premise_names=(
                "Перечень НПА и нормативно-технических документов проекта",
            ),
            goal_formulations=(
                "Обеспечить соответствие проектных решений требованиям доступности для МГН",
            ),
        ),
    )


def _decision_links() -> tuple[DecisionLinkSpec, ...]:
    return (
        DecisionLinkSpec(_D6, _D3, DecisionLinkType.SEQUENTIAL),
        DecisionLinkSpec(_D2, _D4, DecisionLinkType.PARALLEL),
    )


def _decision_norms() -> tuple[DecisionNormSpec, ...]:
    return (
        DecisionNormSpec(_D4, "СП 20.13330.2016"),
        DecisionNormSpec(_D3, "СП 59.13330.2020"),
        DecisionNormSpec(_D1, "ГОСТ Р 21.101-2026"),
    )


def _rfis(today: date) -> tuple[RfiSpec, ...]:
    return (
        RfiSpec(
            "Уточнить назначение и площади встроенных помещений корпуса 2",
            "В ТЗ отсутствует состав встроенных помещений на 1-м этаже корпуса 2; "
            "требуется письменное подтверждение Заказчика.",
            RfiState.OPEN,
            today + timedelta(days=2),
            today + timedelta(days=3),
            "АР",
            cause_decision=_D2,
        ),
        RfiSpec(
            "Предоставить уточнённые тепловые нагрузки на встроенные помещения",
            "Тепловые нагрузки встроенных помещений корпуса 2 не подтверждены "
            "ресурсоснабжающей организацией.",
            RfiState.SENT,
            today + timedelta(days=5),
            today + timedelta(days=6),
            "ТХ",
            cause_decision=_D4,
            is_complex=True,
        ),
        RfiSpec(
            "Подтвердить возможность подключения к сетям водоснабжения по ТУ № 112-ВК",
            "Требуется подтверждение точки подключения и гарантированного расхода "
            "410 м³/сут для корпусов 1–3.",
            RfiState.OPEN,
            today - timedelta(days=3),
            today - timedelta(days=3),
            "ИОС",
            cause_decision=_D1,
        ),
        RfiSpec(
            "Уточнить категорию надёжности электроснабжения корпуса 3",
            "В договоре № 26-ТП/Э категория указана для объекта в целом; "
            "для корпуса 3 требуется уточнение.",
            RfiState.SENT,
            today + timedelta(days=4),
            today + timedelta(days=4),
            "ИОС",
            cause_goal=(
                "Завершить разработку проектной документации стадии П по всем разделам"
            ),
        ),
        RfiSpec(
            "Уточнить границы сервитута для проезда пожарной техники по ГПЗУ",
            "В ГПЗУ не отражена граница сервитута вдоль северной стороны участка; "
            "вопрос эскалирован Заказчику.",
            RfiState.ESCALATED,
            today - timedelta(days=6),
            today - timedelta(days=5),
            "ПЗУ",
            cause_goal="Проверить полноту исходно-разрешительной документации",
            is_complex=True,
        ),
        RfiSpec(
            "Предоставить прайс-лист на блочный ИТП для сметы",
            "Для подтверждения стоимости ИТП в разделе СМ запрошены коммерческие "
            "предложения производителей; ответ получен.",
            RfiState.ANSWERED,
            today + timedelta(days=1),
            today + timedelta(days=1),
            "СМ",
            cause_goal="Подтвердить достоверность сметной стоимости строительства",
        ),
    )


def _documents() -> tuple[DocumentSpec, ...]:
    def _version(cipher: str, version: str, subject: str) -> VersionSpec:
        return VersionSpec(
            version=version,
            file_name=f"{cipher}_{version}.txt",
            text=(
                "ГИП-Ассистент — демонстрационный образец версии документа\n"
                f"Шифр: {cipher}\nВерсия: {version}\nСодержание: {subject}\n"
                "Файл создан воспроизводимым сидом DEMO-2026 и не является "
                "проектной документацией.\n"
            ),
        )

    return (
        DocumentSpec(
            document_type_code="pz",
            document_name="Пояснительная записка. Том 1",
            cipher="14-ПИР-2026-ПЗ",
            section_code="ПЗ",
            document_kind=DocumentKind.PD,
            doc_part_type=DocPartType.TCH,
            lifecycle_status=LifecycleStatus.NORMOCONTROL,
            versions=(
                _version(
                    "14-ПИР-2026-ПЗ",
                    "1.0",
                    "состав проекта, исходные данные, технико-экономические показатели",
                ),
            ),
        ),
        DocumentSpec(
            document_type_code="drawing",
            document_name="Архитектурные решения. Планы этажей корпусов 1–3",
            cipher="14-ПИР-2026-АР.1",
            section_code="АР",
            document_kind=DocumentKind.PD,
            doc_part_type=DocPartType.GCH,
            lifecycle_status=LifecycleStatus.IN_REVIEW,
            versions=(
                _version("14-ПИР-2026-АР.1", "1.0", "планы этажей корпусов 1–3"),
                _version(
                    "14-ПИР-2026-АР.1",
                    "1.1",
                    "планы этажей с учётом замечаний смежников",
                ),
            ),
        ),
        DocumentSpec(
            document_type_code="scheme",
            document_name="Система электроснабжения и электроосвещения (ЭОМ)",
            cipher="14-ПИР-2026-ИОС.ЭОМ",
            section_code="ИОС",
            document_kind=DocumentKind.PD,
            doc_part_type=DocPartType.GCH,
            lifecycle_status=LifecycleStatus.DRAFT,
            versions=(
                _version(
                    "14-ПИР-2026-ИОС.ЭОМ",
                    "1.0",
                    "принципиальная схема электроснабжения и освещения",
                ),
            ),
        ),
        DocumentSpec(
            document_type_code="calculation",
            document_name="Расчёт монолитного фундаментного основания",
            cipher="14-ПИР-2026-КР.Р",
            section_code="КР",
            document_kind=DocumentKind.PD,
            doc_part_type=DocPartType.TCH,
            lifecycle_status=LifecycleStatus.IN_REVIEW,
            versions=(
                _version(
                    "14-ПИР-2026-КР.Р",
                    "1.0",
                    "расчёт основания по данным инженерно-геологических изысканий",
                ),
            ),
        ),
    )


def _document_links() -> tuple[DocumentLinkSpec, ...]:
    return (
        DocumentLinkSpec(
            "14-ПИР-2026-ПЗ", "14-ПИР-2026-АР.1", DocumentLinkType.REFERENCE
        ),
        DocumentLinkSpec(
            "14-ПИР-2026-ПЗ", "14-ПИР-2026-КР.Р", DocumentLinkType.REFERENCE
        ),
    )


def _entity_types(today: date) -> tuple[EntityTypeSpec, ...]:
    risk_fields = (
        {"key": "title", "label": "Наименование", "type": "text", "required": True},
        {
            "key": "probability",
            "label": "Вероятность",
            "type": "select",
            "required": True,
            "options": ["Низкая", "Средняя", "Высокая"],
        },
        {
            "key": "impact",
            "label": "Влияние",
            "type": "select",
            "required": True,
            "options": ["Низкое", "Среднее", "Высокое"],
        },
        {"key": "owner", "label": "Владелец риска", "type": "text"},
        {"key": "mitigation", "label": "Меры реагирования", "type": "textarea"},
        {"key": "due_date", "label": "Срок реагирования", "type": "date"},
    )
    approval_fields = (
        {
            "key": "title",
            "label": "Предмет согласования",
            "type": "text",
            "required": True,
        },
        {"key": "authority", "label": "Согласующая организация", "type": "text"},
        {
            "key": "status",
            "label": "Статус",
            "type": "select",
            "required": True,
            "options": ["Запланировано", "На рассмотрении", "Согласовано", "Отклонено"],
        },
        {"key": "submitted_at", "label": "Дата направления", "type": "date"},
        {"key": "responsible", "label": "Ответственный", "type": "text"},
        {"key": "decision", "label": "Результат", "type": "textarea"},
    )
    return (
        EntityTypeSpec(
            name="Риск",
            icon="⚠️",
            color="red",
            description="Риски проекта, влияющие на сроки и качество проектирования.",
            fields=risk_fields,
            records=(
                EntityRecordSpec(
                    "Задержка выдачи ТУ на теплоснабжение",
                    {
                        "title": "Задержка выдачи ТУ на теплоснабжение",
                        "probability": "Средняя",
                        "impact": "Высокое",
                        "owner": "ГИП",
                        "mitigation": "Повторно запросить ТУ, зафиксировать срок ответа в протоколе",
                        "due_date": (today + timedelta(days=15)).isoformat(),
                    },
                ),
                EntityRecordSpec(
                    "Неполнота исходных данных по встроенным помещениям",
                    {
                        "title": "Неполнота исходных данных по встроенным помещениям",
                        "probability": "Высокая",
                        "impact": "Среднее",
                        "owner": "ГИП",
                        "mitigation": "Направить RFI Заказчику, приостановить разработку ТХ",
                        "due_date": (today + timedelta(days=5)).isoformat(),
                    },
                ),
                EntityRecordSpec(
                    "Расхождение планировочных решений с ГПЗУ по предельной высоте",
                    {
                        "title": "Расхождение планировочных решений с ГПЗУ по предельной высоте",
                        "probability": "Низкая",
                        "impact": "Высокое",
                        "owner": "ГАП",
                        "mitigation": "Проверить отметки и высоту корпусов до выпуска раздела АР",
                        "due_date": (today + timedelta(days=10)).isoformat(),
                    },
                ),
            ),
        ),
        EntityTypeSpec(
            name="Согласование",
            icon="📝",
            color="blue",
            description="Внешние согласования проекта с организациями и органами власти.",
            fields=approval_fields,
            records=(
                EntityRecordSpec(
                    "Согласование архитектурного облика с главным архитектором города",
                    {
                        "title": "Согласование архитектурного облика с главным архитектором города",
                        "authority": "Комитет по архитектуре и градостроительству",
                        "status": "На рассмотрении",
                        "submitted_at": (today - timedelta(days=8)).isoformat(),
                        "responsible": "ГАП",
                    },
                ),
                EntityRecordSpec(
                    "Согласование технических условий на электроснабжение с сетевой организацией",
                    {
                        "title": "Согласование технических условий на электроснабжение с сетевой организацией",
                        "authority": "Сетевая организация",
                        "status": "Запланировано",
                        "responsible": "ГИП ЭОМ",
                    },
                ),
            ),
        ),
    )


def _standards(today: date) -> tuple[ProjectStandardSpec, ...]:
    return (
        ProjectStandardSpec(
            "Техническое задание на проектирование ЖК «Солнечный»",
            ProjectStandardType.DEADLINE,
            {
                "text": "Проектная документация стадии П — до "
                + (today + timedelta(days=35)).isoformat(),
                "days_from_today": 35,
            },
        ),
        ProjectStandardSpec(
            "Техническое задание на проектирование ЖК «Солнечный»",
            ProjectStandardType.FORMAT,
            {
                "text": "Документация оформляется по ГОСТ Р 21.101-2026; "
                "выдача — PDF и DWG",
            },
        ),
        ProjectStandardSpec(
            "Требования Заказчика к архитектурно-планировочным решениям",
            ProjectStandardType.COMPOSITION,
            {
                "text": "В составе ПД предусмотреть разделы ПЗ, ПЗУ, АР, КР, ИОС, "
                "ПОС, ОДИ, ПБ, ООС, ТБЭ, ТХ, СМ, ИД",
            },
        ),
    )
