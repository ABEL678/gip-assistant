"""Все Enum'ы домена ГИП-Ассистента (см. ТЗ 3.0, раздел 4.2)."""

import unicodedata
from enum import StrEnum


class StageType(StrEnum):
    """Стадия проекта — единый перечень ПП / ПД / РД (контракт ред. 2.3, §1.3).

    Перечень совпадает со стороной СОД один-к-одному: `ПП`↔`PP`, `ПД`↔`PD`,
    `РД`↔`RD`. Стадия `ЭП` **исключена полностью** — это удаление, а не алиас:
    ни в перечне, ни в пресетах, ни в схемах обмена её нет (алиасы стадий не
    вводятся, то же правило, что для кодов разделов).

    Смысл `PP` уточнён: **Предпроектная проработка** (концепция, эскиз); прежнее
    «Предварительный проект» больше не действует. Собственных разделов у стадии
    нет — состав берётся из ПП № 87 в облегчённом объёме (§1.3.1).
    """

    PP = "PP"  # Предпроектная проработка: концепция, эскиз (§1.3)
    PD = "PD"  # Проектная документация
    RD = "RD"  # Рабочая документация (стадия РД)


#: Причина отказа «стадия не из перечня» — значение `details.reason` контракта
#: (§1.3 п. 1). Одна константа на все границы, где стадия проверяется.
UNKNOWN_STAGE_REASON = "unknown_stage"

#: Legacy-код ПД в модели СОД до переименования пакетом С15 (контракт §1.3
#: п. 4): единственный допустимый алиас ПД, и только **на чтении** входящего
#: контракта. В БД ГИП `P` не пишется, и наружу `P` не отправляется.
LEGACY_STAGE_PD_CODE = "P"


#: Сколько символов фактического кода стадии допускается в ответ и в лог.
STAGE_CODE_DISPLAY_LIMIT = 20

#: Маркер «значение вне перечня, но показывать нечего» (N-5 повторной проверки
#: аудита пакета «долг №2»). Если фактическое значение из БД целиком состоит из
#: управляющих/bidi-символов, `safe_stage_code` вернёт пустую строку; пустой
#: `status_raw` сделал бы дефектную строку неотличимой от «статус не задан»
#: (`status=null` + `status_raw=null`) и спрятал бы дефект из ответа, который
#: создан, чтобы его показывать. Непустой маркер держит и запись под отказом:
#: `status_for_write` отвергает строку с нераспознанным `status_raw`.
UNSAFE_VALUE_MARKER = "?"


class DomainDataError(Exception):
    """Дефект собственных данных ГИП (не отказ запроса и не сбой контура).

    База намеренно **не** `ValueError`: иначе широкие `except ValueError` в
    роутах (`routes/release_stages.py`, `routes/spine.py`) перехватывают
    дефект данных раньше зарегистрированного обработчика и подменяют
    обещанный контрактом `409` на `404`/`400` — «строку нельзя прочитать»
    выдаётся за «объекта нет». Отдельная ветка иерархии гарантирует, что до
    обработчика (`adapters/api/errors.py`, `_unknown_stage`) дойдёт любой
    путь: карточка этапа, overview, sync, pull К3/К4/К5.
    """


def safe_stage_code(
    value: object, *, limit: int = STAGE_CODE_DISPLAY_LIMIT
) -> str:
    """Фактическое значение стадии в безопасном для ответа и лога виде.

    Значение — это **данные** (строка `projects.stage`/`release_stages.stage`
    до 10 символов, поле конверта СОД до 200 символов), а не текст программы,
    поэтому наружу оно попадает только после чистки:

    - убираются все символы категории `C`: управляющие `Cc` (`\\n`, `\\t`),
      форматирующие `Cf` — в том числе bidi-переопределения `U+202A..U+202E`,
      изоляты `U+2066..U+2069`, zero-width и RTL-марки, — суррогаты, приватная
      область, не назначенные коды. Без этого значение переформатировало бы
      видимый текст ответа и строку лога (bidi/RTL-подделка);
    - обрезка до `limit` символов — тело ответа не раздувается мусором.

    Args:
        value: Сырое значение стадии (из БД, конверта или исключения).
        limit: Максимум символов в результате.

    Returns:
        Очищенную строку (пустая строка, если показывать нечего).
    """
    if value is None:
        return ""
    cleaned = "".join(
        char for char in str(value) if unicodedata.category(char)[0] != "C"
    )
    return cleaned.strip()[:limit]


class UnknownStageError(DomainDataError):
    """Стадия не из перечня `PP`/`PD`/`RD` (контракт §1.3).

    Наследуется от `DomainDataError`, а не от `ValueError` — правка по аудиту
    пакета Г12 (находка M1/S-2): дефект данных не должен попадать под широкие
    `except ValueError` роутов, иначе обещанный `409` недостижим (до правки
    overview отдавал `404`, sync — `400`, pull К3/К4/К5 — незадокументированный
    `409` с текстом исключения).

    Несёт три факта, которые обязаны попасть в ответ: фактическое значение,
    объект (или поле контракта) и признак причины `unknown_stage` для
    машинного разбора. Полный текст (`str(exc)`) предназначен для лога и
    диагностики конверта; в тело ответа он не идёт — там собирается
    безопасный текст из полей (`adapters/api/errors.py`).

    Raises-контекст важен: значение приходит либо из БД (тогда это дефект
    данных — `stage_from_db`), либо из конверта СОД (тогда это отказ контракта
    — `normalize_incoming_stage`).
    """

    reason = UNKNOWN_STAGE_REASON

    def __init__(self, value: object, *, object_label: str) -> None:
        self.value = value
        self.object_label = object_label
        allowed = ", ".join(stage.value for stage in StageType)
        super().__init__(
            f"неизвестная стадия {value!r} ({object_label}); "
            f"допустимые значения: {allowed} "
            f"(причина {UNKNOWN_STAGE_REASON})"
        )


def normalize_incoming_stage(value: object, *, field_name: str = "stage") -> StageType:
    """Стадия из конверта СОД → `StageType`; `P` принимается как `PD`.

    Нормализация **на границе чтения** (контракт §1.3 п. 4): СОД до пакета С15
    писал ПД как `P`, а контракт называет стадию `PD`. ГИП обязан принимать
    оба обозначения, отправлять — только `PD`; поэтому `P` приводится здесь и
    дальше по коду не встречается (в БД не пишется, в payload не уходит).

    Алиасов кроме `P` нет: `ЭП` в перечень не входит и отвергается.

    Args:
        value: Значение поля стадии из конверта СОД.
        field_name: Имя поля контракта — попадает в текст ошибки.

    Returns:
        Каноническую стадию ГИП (`PP`/`PD`/`RD`).

    Raises:
        UnknownStageError: значение не из перечня (в т.ч. исключённый `EP`).
    """
    text = str(value).strip().upper() if value is not None else ""
    if text == LEGACY_STAGE_PD_CODE:
        return StageType.PD
    if text in {stage.value for stage in StageType}:
        return StageType(text)
    raise UnknownStageError(value, object_label=f"поле {field_name}")


def stage_from_db(value: object, *, object_label: str) -> StageType:
    """Стадия из строки БД → `StageType`; неизвестное значение — отказ (Д2).

    Терпимое **чтение**: в базе может лежать значение, которого домен не знает
    (бэкап, ручная правка, откат кода). Молчаливая подстановка `PD` запрещена:
    это подмена смысла управленческого решения. Поэтому неизвестная строка
    даёт `UnknownStageError` с фактическим значением и объектом — API отдаёт
    внятный отказ вместо `500` из валидатора схемы ответа.

    Агрегирующее чтение (список проектов) отказ **не** роняет: репозиторий
    проектов читает такую строку терпимо (`stage=None` + фактический код в
    `Project.stage_raw`), иначе один дефект делал бы недоступным главный
    экран всем, включая администратора (аудит Г12, S-1).

    Legacy-алиас `P` здесь **не** принимается: это код СОД, а не ГИП; в БД
    ГИП он не пишется (и если появился — это тоже дефект данных).

    Args:
        value: Значение колонки `stage` из строки БД.
        object_label: Человекочитаемое имя объекта («релиз-этап <id>»).

    Returns:
        Каноническую стадию ГИП.

    Raises:
        UnknownStageError: значение не из перечня.
    """
    text = str(value).strip() if value is not None else ""
    if text in {stage.value for stage in StageType}:
        return StageType(text)
    raise UnknownStageError(value, object_label=object_label)


#: Причина отказа «значение колонки не из перечня» — машинночитаемое поле
#: `reason` в теле ответа (по образцу `UNKNOWN_STAGE_REASON`).
UNKNOWN_ENUM_VALUE_REASON = "unknown_enum_value"


class UnknownEnumValueError(DomainDataError):
    """Значение enum-колонки не входит в доменное перечисление (дефект данных).

    Долг №2: `tasks.status`, `projects.stage`, `cross_tasks.status`,
    `import_logs.status` были `VARCHAR`, поэтому в БД могло лежать значение,
    которого домен не знает. Такое значение доезжало до Pydantic-валидации
    схемы ответа (`TaskRead.status: TaskStatus`) и превращалось в `500` из
    недр ORM/валидатора. Теперь тип колонки — PostgreSQL enum, но чтение
    остаётся защищённым: строка, пришедшая из бэкапа/ручной правки/отката
    кода, даёт внятный отказ (`409`, `reason=unknown_enum_value`), а не `500`.

    Наследуется от `DomainDataError` (не от `ValueError`) по той же причине,
    что `UnknownStageError`: широкие `except ValueError` роутов не должны
    перехватывать дефект данных и подменять обещанный ответ.

    Несёт три факта для ответа и лога: фактическое значение, колонку и
    объект домена (по нему дефект находится).
    """

    reason = UNKNOWN_ENUM_VALUE_REASON

    def __init__(
        self,
        value: object,
        *,
        field: str,
        enum_class: type[StrEnum],
        object_label: str,
    ) -> None:
        self.value = value
        self.field = field
        self.object_label = object_label
        self.allowed = ", ".join(member.value for member in enum_class)
        super().__init__(
            f"значение {value!r} колонки {field} ({object_label}) не входит "
            f"в перечень {self.allowed} (причина {UNKNOWN_ENUM_VALUE_REASON})"
        )


def enum_from_db[EnumT: StrEnum](
    enum_class: type[EnumT],
    value: object,
    *,
    field: str,
    object_label: str,
) -> EnumT:
    """Значение enum-колонки из строки БД → член перечисления.

    Терпимого режима нет (в отличие от `stage_from_db`): подставлять первый
    член перечисления значило бы подменить смысл управленческого решения.
    Значение, которого нет в перечне, — дефект данных и внятный отказ.

    Args:
        enum_class: доменное перечисление колонки (`TaskStatus`, …).
        value: значение из строки БД (может быть уже членом перечисления —
        тогда оно возвращается как есть, без повторной обёртки).
        field: имя колонки для ответа и лога (`tasks.status`, …).
        object_label: человекочитаемое имя объекта («задача <id>»).

    Returns:
        Член перечисления.

    Raises:
        UnknownEnumValueError: значение не входит в перечень.
    """
    if isinstance(value, enum_class):
        return value
    text = str(value).strip() if value is not None else ""
    try:
        return enum_class(text)
    except ValueError as err:
        raise UnknownEnumValueError(
            value, field=field, enum_class=enum_class, object_label=object_label
        ) from err


def status_from_db[EnumT: StrEnum](
    enum_class: type[EnumT],
    value: object,
    *,
    field: str,
    object_label: str,
) -> tuple[EnumT | None, str | None]:
    """Терпимое чтение статуса: `(член перечисления, None)` либо `(None, код)`.

    Решение владельца M-3 (пакет «долг №2»): политика единая для трёх
    сущностей — `tasks.status`, `import_logs.status`, `cross_tasks.status` —
    и совпадает с уже принятой для `projects.stage` (аудит Г12, S-1):

    - значение из перечня → член перечисления, сырой код `None`;
    - значение вне перечня → `None` + сырой код в отдельном поле (`status_raw`,
      как `stage_raw` у проекта). Список не пустеет, ответ не падает: дефект
      виден клиенту именно как «статус неизвестен».

    Терпимость только на **чтении**: запись строки с нераспознанным статусом
    отвергается внятным отказом (`status_for_write`), молчаливая подстановка
    первого члена перечисления запрещена (правило Д2).

    Args:
        enum_class: доменное перечисление колонки (`TaskStatus`, …).
        value: значение из строки БД (может быть уже членом перечисления).
        field: имя колонки для лога и отказа (`tasks.status`, …).
        object_label: человекочитаемое имя объекта («задача <id>»).

    Returns:
        Пару `(член перечисления | None, сырой код | None)`; ровно один
        элемент пары не `None`.
    """
    try:
        member = enum_from_db(
            enum_class, value, field=field, object_label=object_label
        )
    except UnknownEnumValueError as err:
        # `None` — статуса нет вообще (дефекта нет). Непустое значение, от
        # которого после чистки не осталось символов, — дефект данных; пустая
        # строка спрятала бы его, поэтому отдаём маркер (N-5).
        if err.value is None:
            return None, None
        return None, safe_stage_code(err.value) or UNSAFE_VALUE_MARKER
    return member, None


def status_for_write[EnumT: StrEnum](
    enum_class: type[EnumT],
    status: EnumT | None,
    status_raw: str | None,
    *,
    field: str,
    object_label: str,
) -> EnumT:
    """Статус для записи строки; строка с нераспознанным статусом — отказ.

    Изменять строку, у которой статус не распознан при чтении (`status=None`,
    сырой код в `status_raw`), нельзя: иначе запись либо потеряла бы дефект
    (NULL вместо фактического значения), либо выдала бы `500` из ограничения
    БД. Отказ несёт строку и значение — по ним дефект данных находится.

    Args:
        enum_class: доменное перечисление колонки.
        status: статус сущности из чтения (`None` — нераспознан).
        status_raw: фактический код нераспознанного статуса.
        field: имя колонки для ответа (`tasks.status`, …).
        object_label: человекочитаемое имя объекта со строкой («задача <id>»).

    Returns:
        Член перечисления — значение для записи.

    Raises:
        UnknownEnumValueError: статус строки не распознан (дефект данных).
    """
    if status is None:
        raise UnknownEnumValueError(
            status_raw if status_raw is not None else "",
            field=field,
            enum_class=enum_class,
            object_label=object_label,
        )
    return status


class TaskStatus(StrEnum):
    """Статус задачи."""

    NOT_STARTED = "NOT_STARTED"  # Не начата
    IN_PROGRESS = "IN_PROGRESS"  # В работе
    REVIEW = "REVIEW"  # На проверке
    REWORK = "REWORK"  # На доработке
    DONE = "DONE"  # Завершена
    CANCELLED = "CANCELLED"  # Отменена


class CrossTaskStatus(StrEnum):
    """Статус задания смежнику (ячейка матрицы)."""

    NOT_STARTED = "NOT_STARTED"
    IN_PROGRESS = "IN_PROGRESS"
    WAITING_INFO = "WAITING_INFO"
    DONE = "DONE"
    OVERDUE = "OVERDUE"


class ExecutorType(StrEnum):
    """Тип исполнителя."""

    STAFF = "STAFF"  # Штатный
    CONTRACTOR = "CONTRACTOR"  # Подрядчик


class UserRole(StrEnum):
    """Роль пользователя."""

    GIP = "GIP"  # Главный инженер проекта
    ORG_HEAD = "ORG_HEAD"  # Руководитель организации
    GROUP_LEAD = "GROUP_LEAD"  # Руководитель группы
    ADMIN = "ADMIN"  # Администратор (вытесняет users.is_admin)
    OBSERVER = "OBSERVER"  # Наблюдатель


class ProjectMemberRole(StrEnum):
    """Роль пользователя в проекте (членство, `project_members`).

    Глобальная роль (`UserRole`) отвечает за область по всей системе, роль в
    проекте — только за конкретный проект. `ORG_HEAD` и `ADMIN` в членстве не
    нуждаются: их доступ вычисляется глобальной ролью.
    """

    GIP = "gip"  # ГИП проекта
    GROUP_LEAD = "group_lead"  # Руководитель группы (дисциплины — следующий шаг)
    OBSERVER = "observer"  # Наблюдатель: чтение проекта


class ImportStatus(StrEnum):
    """Статус импорта Excel."""

    SUCCESS = "SUCCESS"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"


class PremiseCategory(StrEnum):
    """Категория вводной (Premise)."""

    CONTRACT = "contract"  # Договор
    TZ = "tz"  # ТЗ
    CUSTOMER_REQUIREMENT = "customer_requirement"  # Требования Заказчика
    SOURCE_DATA = "source_data"  # Исходные данные
    NORM = "norm"  # Нормативные документы
    NPA = "npa"  # НПА
    BUREAUCRACY = "bureaucracy"  # Гос. бюрократия
    INTERNAL = "internal"  # Внутренние причины


class GoalState(StrEnum):
    """Состояние цели (Goal)."""

    PLAN = "plan"  # В плане
    IN_PROGRESS = "in_progress"  # В работе
    ACHIEVED = "achieved"  # Достигнута
    CANCELLED = "cancelled"  # Отменена


class VerificationStatus(StrEnum):
    """Статус проверки (verification_status). DOMAIN.md §4.4.1."""

    CONFIRMED = "confirmed"  # Подтверждено (есть доказательство)
    NOT_CONFIRMED = "not_confirmed"  # Не соответствует (есть доказательство обратного)
    REQUIRES_CHECK = "requires_check"  # Требует проверки (данных достаточно, вывод не авто)
    NO_DATA = "no_data"  # Нет данных (сигнал к RFI, не ошибка)
    # Изменено молча: доказательство изменилось без уведомления (DOMAIN.md §4.4.1).
    # «Не "нет данных" и не "не соответствует" — сигнал к остановке и выяснению».
    CHANGED_SILENTLY = "changed_silently"


class ChangeStatus(StrEnum):
    """Статус изменения между ревизиями."""

    ADDED = "added"
    REMOVED = "removed"
    CHANGED = "changed"
    UNCHANGED = "unchanged"


class RevisionDecisionType(StrEnum):
    """Решение по ревизии (6 статусов)."""

    ACCEPTED = "accepted"
    ACCEPTED_WITH_FRAME = "accepted_with_frame"
    REMARK = "remark"
    REJECTED = "rejected"
    MOVED = "moved"
    DEADLINE = "deadline"


class ProjectStandardType(StrEnum):
    """Тип стандарта проекта (spec_week_1.md §2.4)."""

    DEADLINE = "deadline"
    COMPOSITION = "composition"
    FORMAT = "format"


class ActionState(StrEnum):
    """Состояние действия (Action)."""

    PLAN = "plan"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    OVERDUE = "overdue"
    CANCELLED = "cancelled"


class DecisionState(StrEnum):
    """Состояние решения (Decision)."""

    PLAN = "plan"  # В плане
    IN_PROGRESS = "in_progress"  # В работе
    ACCEPTED = "accepted"  # Принято
    CANCELLED = "cancelled"  # Отменено
    REPLACED = "replaced"  # Заменено
    # Additive-значение шага 5.3 (решение владельца №4): предложение системы
    # из замечаний предъявления К5; ГИП утверждает в существующем контуре.
    PROPOSED = "proposed"  # Предложено


class NormType(StrEnum):
    """Тип нормативного документа (spec_week_3.md §2.2)."""

    GOST = "gost"  # ГОСТ
    SNIP = "snip"  # СНиП
    NPA = "npa"  # НПА
    XML_SCHEMA = "xml_schema"  # XML-схема
    OTHER = "other"  # Прочее


class DecisionLinkType(StrEnum):
    """Тип связи между решениями (spec_week_3.md §2.3)."""

    SEQUENTIAL = "sequential"  # Последовательная
    PARALLEL = "parallel"  # Параллельная
    NESTED = "nested"  # Вложенная


class RfiState(StrEnum):
    """Состояние RFI (spec_week_4.md §2.4)."""

    OPEN = "open"  # Создан, Actions не начаты
    SENT = "sent"  # Запрос отправлен, ждём ответ
    ANSWERED = "answered"  # Ответ получен (Document с rfi_id)
    REGISTERED = "registered"  # Новые ИД зарегистрированы (Premise с source_document_id)
    CLOSED = "closed"  # RFI закрыт
    ESCALATED = "escalated"  # Просрочен, эскалирован


class LLMProvider(StrEnum):
    """LLM-провайдер (6.14a)."""

    QWEN = "qwen"  # Локальная Qwen
    OPENAI_COMPATIBLE = "openai_compatible"  # provod.ai, Cloud.ru


class DataSecurityLevel(StrEnum):
    """Уровень периметра данных проекта (светофор для LLM, 6.14a)."""

    GREEN = "green"  # Обезличенные/открытые данные
    YELLOW = "yellow"  # Спецификации/ВОР/сметы после обезличивания
    RED = "red"  # Полные комплекты ПД, ПДн, договоры с суммами


class ReleaseStageStatus(StrEnum):
    """Статус релиз-этапа (шаг 5.1, пакет 7.1)."""

    PLAN = "plan"  # В плане
    IN_PROGRESS = "in_progress"  # В работе
    ACCEPTED = "accepted"  # Принят (приёмка/экспертиза пройдена)
    CLOSED = "closed"  # Закрыт
    CANCELLED = "cancelled"  # Отменён


class MilestoneType(StrEnum):
    """Тип вехи релиз-этапа (шаг 5.1)."""

    ACCEPTANCE = "acceptance"  # Приёмка
    EXPERTISE = "expertise"  # Экспертиза


class BacklogItemState(StrEnum):
    """Состояние элемента состава работ (шаг 5.1)."""

    DRAFT = "draft"  # Черновик
    READY = "ready"  # Готов к работе
    IN_PROGRESS = "in_progress"  # В работе
    DONE = "done"  # Завершён
    CANCELLED = "cancelled"  # Отменён


class ExternalIdObjectType(StrEnum):
    """Тип внутреннего объекта в реестре external_id (шаг 5.1)."""

    BACKLOG_ITEM = "backlog_item"  # Элемент состава работ
    TASK = "task"  # Задача
    INCREMENT = "increment"  # Инкремент (К3)
    DELIVERABLE = "deliverable"  # Результат поставки (сущности нет — только реестр)
    DECISION = "decision"  # Решение
    RFI = "rfi"  # Запрос информации


class ExternalIdSource(StrEnum):
    """Источник идентификатора обмена (шаг 5.1)."""

    SOD = "sod"  # Идентификатор присвоен СОД
    ASSISTANT = "assistant"  # Идентификатор присвоен ассистентом


class ObjectType(StrEnum):
    """Тип объекта проекта — половина ключа пресета СОД (К0-b, ред. 2.1 §3.1).

    Пресет разделов в СОД адресуется парой `(стадия, тип объекта)`, а не одной
    стадией (`SPINE_CONTRACT_REV2.md` §3.3). Значение приходит в ГИП из СОД
    вместе с составом разделов (К0-a) и хранится в зеркале проекта (Г4).
    """

    RESIDENTIAL = "residential"  # Жилое
    PUBLIC = "public"  # Общественное
    INDUSTRIAL = "industrial"  # Производственное
    LINEAR = "linear"  # Линейный объект


class ObjectTypeSource(StrEnum):
    """Кем задано текущее значение `object_type` проекта (К0-a, ред. 2.5 §3.1).

    Поле `object_type_source` описывает **происхождение** значения типа объекта,
    а не право его менять: ГИП не становится источником типа объекта (Г4) и
    своё значение передаёт вниз только разовым заданием (§3.7).

    - `sod` — значение задал человек в СОД (норма);
    - `gip` — значение пришло разовым заданием ГИП (§3.7). Признак нужен,
      чтобы человек в СОД видел, откуда взялось значение, и не «исправлял» его
      как ошибку; после ручной правки в СОД признак снимается (`sod`).
    """

    SOD = "sod"  # Задано в СОД (норма)
    GIP = "gip"  # Пришло разовым заданием ГИП (§3.7)


class SectionState(StrEnum):
    """Состояние раздела в составе проекта по данным СОД (К0-a, §3.2)."""

    ACTIVE = "active"  # Действующий
    ARCHIVED = "archived"  # Архивирован (физического удаления в СОД нет)


class SectionOrigin(StrEnum):
    """Происхождение раздела в СОД (К0-a, §3.2): диагностика, не права.

    Значения — дословно §3.2 контракта ред. 2.5. `assigned` (2.3, П7) означает,
    что раздел **заведён заданием ГИП** (§3.7): это не повод считать его
    «ошибкой» и не право ГИП править состав — просто признак происхождения.
    У `assigned` есть спутники `assigned_by_label` / `assigned_at` (у остальных
    `origin` они `null`).
    """

    PRESET = "preset"  # Из предустановки
    MANUAL = "manual"  # Добавлен в СОД вручную
    ASSIGNED = "assigned"  # Заведён заданием ГИП (§3.7)


class SectionMirrorState(StrEnum):
    """Состояние строки локального зеркала разделов (ред. 2.1 §3.4).

    ГИП собственной правды по разделам не ведёт (П1), поэтому состояние
    строки описывает только отношение зеркала к снимку К0-a:

    - `active` — код есть в актуальном составе СОД;
    - `archived` — кода нет в снимке и на него не ссылается ни один факт ГИП;
      строка сохраняется (правило §3.4: «строку не удаляет, помечает
      архивной»), чтобы не терять историю;
    - `orphan_referenced` — кода нет в снимке, но факты ГИП на него
      ссылаются: молча архивировать нельзя (блокирующая диагностика §3.4),
      строка помечается отдельно и попадает в отчёт pull.
    """

    ACTIVE = "active"
    ARCHIVED = "archived"
    ORPHAN_REFERENCED = "orphan_referenced"


class SpineContract(StrEnum):
    """Контракт спайна (SPINE_CONTRACT_REV2.md, ред. 2.5)."""

    K0 = "K0"  # К0-a состав разделов / К0-b пресет-образец (СОД → ГИП)
    K1 = "K1"  # Контракт K1
    K2 = "K2"  # Контракт K2
    K3 = "K3"  # Контракт K3
    K4 = "K4"  # Контракт K4
    K5 = "K5"  # Контракт K5
    # K6 — задание сверху (ГИП → СОД, разово, §3.7): отдельный входящий
    # поток СОД, схема `k6-assignment-v1`, scope `project:assign`.
    K6 = "K6"


class SpineDirection(StrEnum):
    """Направление вызова спайна (шаг 5.1)."""

    TO_SOD = "to_sod"  # Ассистент → СОД
    FROM_SOD = "from_sod"  # СОД → ассистент


class SpineCallStatus(StrEnum):
    """Статус вызова спайна (шаг 5.1)."""

    OK = "ok"  # Успешно
    FAILED = "failed"  # Ошибка
    TIMEOUT = "timeout"  # Таймаут
    SKIPPED = "skipped"  # Пропущен (идемпотентность/отключено)

class DecisionType(StrEnum):
    """Тип управленческого решения (шаг 5.2, пакет 7.2)."""

    DECISION = "decision"  # Обычное решение
    PRESENTATION = "presentation"  # Решение по предъявлению
    RETROSPECTIVE = "retrospective"  # Ретроспективное решение


class ManagementDecisionStatus(StrEnum):
    """Статус решения со следом (шаг 5.2)."""

    PROPOSED = "proposed"  # Предложено
    APPROVED = "approved"  # Утверждено ГИПом
    SENT = "sent"  # Передано в СОД
    IMPLEMENTED = "implemented"  # Реализовано
    VERIFIED = "verified"  # Проверено


class ManagementDecisionBasis(StrEnum):
    """Основание управленческого решения (шаг 5.2)."""

    BI_SLICE = "bi_slice"  # BI-срез
    RULE = "rule"  # Правило
    LLM_PROPOSAL = "llm_proposal"  # LLM-предложение


class ImplementationPlanStatus(StrEnum):
    """Статус передачи реализационного следа (шаг 5.2)."""

    DRAFT = "draft"
    READY = "ready"
    SENT = "sent"
    FAILED = "failed"


class SpineOutboxStatus(StrEnum):
    """Статус строки очереди недоставленного (шаг 5.2)."""

    PENDING = "pending"
    IN_FLIGHT = "in_flight"
    SENT = "sent"
    DEAD = "dead"


class IncrementStatus(StrEnum):
    """Статус комплекта СОД (К3, ТЗ 8.0 §3.6 Т1; шаг 5.3)."""

    DRAFT = "draft"  # Черновик
    READY = "ready"  # Готов к предъявлению
    PRESENTED = "presented"  # Предъявлен
    ACCEPTED = "accepted"  # Принят
    ACCEPTED_WITH_REMARKS = "accepted_with_remarks"  # Принят с замечаниями
    REJECTED = "rejected"  # Отклонён


class PresentationOutcomeStatus(StrEnum):
    """Исход протокола предъявления (К5, SPINE_CONTRACTS §6; шаг 5.3)."""

    ACCEPTED = "accepted"  # Принят
    ACCEPTED_WITH_REMARKS = "accepted_with_remarks"  # Принят с замечаниями
    REJECTED = "rejected"  # Отклонён


class RaciObjectType(StrEnum):
    """Тип объекта RACI-назначения (пакет 1, шаг 1.1 плана управленческих методик).

    Полиморфный ключ: `raci_assignments.object_id` ссылается на строку одной
    из этих таблиц без FK (прецедент — `external_id_links`). RACI-ролей на
    объекте ровно столько, сколько нужно по смыслу: A/C/I здесь, R —
    существующий ответственный (`tasks.assignee_id`, решение владельца Д1).
    """

    TASK = "task"  # Задача
    BACKLOG_ITEM = "backlog_item"  # Элемент состава работ
    DECISION = "decision"  # Решение


class RaciRole(StrEnum):
    """Роль в RACI-назначении (решение владельца Д1: R — не здесь).

    * `accountable` — отвечает за результат (ровно один на объект);
    * `consulted` — с ним консультируются (двусторонняя связь);
    * `informed` — его информируют (односторонняя связь).

    `R` (responsible) хранится там, где уже был: `tasks.assignee_id` и
    `goals.responsible_id`; дублировать его в этой таблице запрещено (Д1).
    """

    ACCOUNTABLE = "accountable"
    CONSULTED = "consulted"
    INFORMED = "informed"


class PriorityQuadrant(StrEnum):
    """Квадрант матрицы Эйзенхауэра (пакет 1, шаг 1.4 плана методик).

    Значения только **вычисляются** из данных (приоритет, срок, блокирующий
    RFI, связь с целью высокого приоритета): ручного ввода квадранта нет.
    """

    DO_NOW = "do_now"  # Важно и срочно — делать сейчас
    SCHEDULE = "schedule"  # Важно, не срочно — запланировать
    DELEGATE = "delegate"  # Не важно, срочно — делегировать
    LATER = "later"  # Не важно и не срочно — отложить


class CauseSourceType(StrEnum):
    """Факт-источник дерева причин (пакет 2, пакет 7.1 плана методик).

    Дерево причин привязано к **факту**: замечание протокола предъявления,
    стоп-сигнал, просроченная задача или отклонённое предъявление. Сам факт
    не переписывается — узел лишь ссылается на него полиморфной парой
    `(source_type, source_id)` без FK.
    """

    REMARK = "remark"  # Замечание протокола предъявления (К5)
    STOP_FLAG = "stop_flag"  # Стоп-сигнал ревизии
    OVERDUE_TASK = "overdue_task"  # Просроченная задача
    PRESENTATION_REJECTED = "presentation_rejected"  # Отклонённое предъявление


class CorrectiveActionState(StrEnum):
    """Состояние корректирующего действия (PDCA, Act; пакет 2 плана методик).

    Разрешённые переходы: `proposed → approved | rejected`,
    `approved → done`. Повторный `approve` запрещён: черновик `Goal`/`Task`
    создаётся ровно один раз.
    """

    PROPOSED = "proposed"  # Предложено (черновик ГИПа)
    APPROVED = "approved"  # Утверждено (создан черновик Goal/Task)
    REJECTED = "rejected"  # Отклонено
    DONE = "done"  # Выполнено
