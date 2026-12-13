"""Статусы предъявления: документы А/В/С и состояние комплекта/тома.

Решение владельца (дословно):

    «статусы присваивают отдельным документам по результату их рассмотрения.
    А — согласовано без замечаний (все замечания к документу сняты или
    аннулированы); В — согласовано с замечаниями (речь о неблокирующих
    замечаниях, которые не отмечены флагом "блокирующее"); С — не согласовано/
    на доработку (имеются блокирующие замечания). Комплекты или разделы/тома
    получают статус по признаку наличия наихудшего статуса документа в этом
    комплекте/томе (если есть хотя бы один С — значит весь комплект С; если
    есть хотя бы один В, но нет С — весь комплект В; если все А — то А).
    Промежуточные состояния комплектов/томов: на согласовании, аннулирован.»

Модуль **не вычисляет** статус комплекта: наихудший статус считает СОД и
присылает готовым — приёмник обязан его принять, а не пересчитать (иначе две
правды о факте). Не пересчитывается и статус документа из замечаний: он тоже
приходит из СОД.

Перечень полей контракта статусов **не ратифицирован**, поэтому разбор
терпимый к именам полей — по смыслу:

- имя поля ищется по подсказкам (`status`/`state`/`статус`/`состояние`,
  `document`/`документ`, `increment`/`комплект`/`том`), а не по точному
  совпадению;
- значение нормализуется к каноническому коду: кириллическая `А`/`В`/`С` и
  латинские `A`/`B`/`C`, слова «согласовано», «согласовано с замечаниями»,
  «не согласовано»/«на доработку», «на согласовании», «аннулирован»;
- неопознанное значение — **диагностика**, а не отказ: факты СОД не теряются,
  человек видит исходный текст статуса как есть (тот же приём, что у
  `section_state` К3 и `severity` К5);
- отсутствие статусов в протоколе — не ошибка: это «СОД ещё не присылает
  статусы», и выдумывать «А» нельзя. Молчание источника видно в интерфейсе
  как «статус не сообщён», а не как согласование.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

#: Финальный статус документа «согласовано без замечаний».
DOC_STATUS_APPROVED = "A"
#: Финальный статус документа «согласовано с замечаниями» (неблокирующие).
DOC_STATUS_APPROVED_WITH_REMARKS = "B"
#: Финальный статус документа «не согласовано / на доработку» (блокирующие).
DOC_STATUS_NOT_APPROVED = "C"

#: Три финальных статуса документа в порядке возрастания тяжести.
DOC_STATUSES: tuple[str, ...] = (
    DOC_STATUS_APPROVED,
    DOC_STATUS_APPROVED_WITH_REMARKS,
    DOC_STATUS_NOT_APPROVED,
)

#: Промежуточное состояние комплекта/тома: «на согласовании».
SET_STATE_UNDER_REVIEW = "under_review"
#: Промежуточное состояние комплекта/тома: «аннулирован».
SET_STATE_ANNULLED = "annulled"

#: Промежуточные состояния комплекта/тома (показываются нейтрально).
INTERIM_SET_STATES: tuple[str, ...] = (SET_STATE_UNDER_REVIEW, SET_STATE_ANNULLED)

#: Все допустимые состояния комплекта/тома: три финальных + два промежуточных.
KNOWN_SET_STATES: tuple[str, ...] = (*DOC_STATUSES, *INTERIM_SET_STATES)

#: Человеческие подписи статусов документа (API и UI берут их отсюда).
DOC_STATUS_LABELS: dict[str, str] = {
    DOC_STATUS_APPROVED: "А — согласовано без замечаний",
    DOC_STATUS_APPROVED_WITH_REMARKS: "В — согласовано с замечаниями",
    DOC_STATUS_NOT_APPROVED: "С — не согласовано, на доработку",
}

#: Человеческие подписи состояний комплекта/тома.
SET_STATE_LABELS: dict[str, str] = {
    DOC_STATUS_APPROVED: "А — согласовано без замечаний",
    DOC_STATUS_APPROVED_WITH_REMARKS: "В — согласовано с замечаниями",
    DOC_STATUS_NOT_APPROVED: "С — не согласовано, на доработку",
    SET_STATE_UNDER_REVIEW: "на согласовании",
    SET_STATE_ANNULLED: "аннулирован",
}

#: Одиночные буквы в обоих алфавитах: СОД может прислать как `А`, так и `A`.
_SINGLE_LETTER: dict[str, str] = {
    "a": DOC_STATUS_APPROVED,
    "а": DOC_STATUS_APPROVED,
    "b": DOC_STATUS_APPROVED_WITH_REMARKS,
    "в": DOC_STATUS_APPROVED_WITH_REMARKS,
    "c": DOC_STATUS_NOT_APPROVED,
    "с": DOC_STATUS_NOT_APPROVED,
}

#: Префиксы, которые не несут смысла статуса и отбрасываются перед разбором.
_STATUS_PREFIXES = ("статус", "status", "state", "состояние", "результат", "result")

#: Подсказки имени поля статуса.
_STATUS_KEY_HINTS = (
    "status",
    "state",
    "verdict",
    "result",
    "статус",
    "состояние",
    "результат",
)

#: Подсказки имени поля идентификатора документа.
_ID_KEY_HINTS = (
    "external_id",
    "document_id",
    "doc_id",
    "id",
    "code",
    "number",
    "designation",
    "шифр",
    "обозначение",
)

#: Подсказки имени/текста документа для подписи в интерфейсе.
_TITLE_KEY_HINTS = ("title", "name", "наименование", "название", "caption")

#: Подсказки контейнера перечня документов.
_DOC_KEY_HINTS = ("document", "документ", "doc")

#: Подсказки поля статуса комплекта/тома.
_SET_KEY_HINTS = ("increment", "комплект", "том", "volume", "package")

#: Общие имена поля статуса: принимаются только при однозначном значении —
#: `status: "A"` или «на согласовании», но не `status: "accepted"`, которое
#: описывает другое измерение (исход протокола), а не статус комплекта.
_GENERIC_SET_KEYS = frozenset({"status", "state", "статус", "состояние"})

#: Обёртки конверта: статусы могут прийти на уровень ниже.
_WRAPPER_KEYS = ("data", "payload", "result")

#: Поля строки протокола, которые статусом комплекта не являются: `outcome` —
#: отдельное измерение К5 («исход предъявления»), и подменять его статусом
#: А/В/С нельзя (это была бы выдуманная связь двух разных полей).
_EXCLUDED_ROW_KEYS = frozenset(
    {
        "external_id",
        "outcome",
        "remarks",
        "presented_at",
        "increment_external_id",
        "backlog_item_external_ids",
        "remark_actions",
        "payload_version",
        "id",
        "source",
        "raw",
        "received_at",
        "created_at",
        "release_stage_id",
    }
)

#: Максимальная глубина обхода вложенности конверта.
MAX_NESTING = 2


def _compact(text: str) -> str:
    """Нормализовать текст для смыслового сравнения."""
    lowered = text.replace("ё", "е").replace("_", " ").replace("-", " ")
    return " ".join(lowered.split())


def _hinted(key: str, hints: tuple[str, ...]) -> bool:
    """Имя поля содержит подсказку целым словом (регистр и разделители не важны).

    Сравнение по словам, а не по подстроке: иначе подсказка `set` зацепила бы
    `settings`, а `state` — `statement`, и статус комплекта появился бы из
    постороннего поля.
    """
    tokens = _compact(str(key).lower()).split()
    for hint in hints:
        needle = _compact(hint.lower())
        for token in tokens:
            if token == needle:
                return True
            if len(needle) >= 3 and token.startswith(needle):
                return True
    return False


def normalize_presentation_status(value: Any) -> str | None:
    """Канонический код статуса по значению СОД; `None` — не распознано.

    Понимает три финальных статуса и два промежуточных состояния комплекта.
    Возвращает `None` для неопознанного: вызывающий обязан не падать, а
    сказать об этом диагностикой (требование «неопознанное — не падение»).

    Args:
        value: Сырое значение из ответа СОД.

    Returns:
        `A`/`B`/`C`/`under_review`/`annulled` либо `None`.
    """
    if value is None or isinstance(value, (dict, list)):
        return None
    text = _compact(str(value).strip().lower())
    if not text:
        return None
    if text in _SINGLE_LETTER:
        return _SINGLE_LETTER[text]
    for prefix in _STATUS_PREFIXES:
        if text.startswith(prefix) and text != prefix:
            rest = text[len(prefix) :].strip(" :.,;")
            if rest in _SINGLE_LETTER:
                return _SINGLE_LETTER[rest]
    # Отрицательные формы — раньше положительных: «не согласовано» содержит
    # «согласовано», и порядок проверок иначе дал бы ложное «А».
    if "не согласован" in text or "не accepted" in text or "not approved" in text:
        return DOC_STATUS_NOT_APPROVED
    if "доработк" in text or "rework" in text or "отклонен" in text:
        return DOC_STATUS_NOT_APPROVED
    if "reject" in text:
        return DOC_STATUS_NOT_APPROVED
    if (
        "аннулир" in text
        or "annul" in text
        or "отменен" in text
        or "void" in text
        or "cancel" in text
    ):
        return SET_STATE_ANNULLED
    if (
        "на согласовании" in text
        or "на рассмотрении" in text
        or "under review" in text
        or "in review" in text
        or "pending" in text
    ):
        return SET_STATE_UNDER_REVIEW
    approved = (
        "согласован" in text or "approv" in text or "accept" in text
    )
    # «без замечаний» — прямое отрицание замечаний, проверяется раньше
    # положительной формы «с замечаниями».
    if approved and (
        "без замечани" in text
        or "без замечаний" in text
        or "no remark" in text
        or "without remark" in text
        or "no comment" in text
    ):
        return DOC_STATUS_APPROVED
    remarked = "замечани" in text or "with remark" in text or "with comment" in text
    if approved and remarked:
        return DOC_STATUS_APPROVED_WITH_REMARKS
    if remarked:
        # «Замечания» без признака согласования неоднозначны (В или С):
        # угадывать нельзя, значение уходит человеку как есть.
        return None
    if approved:
        return DOC_STATUS_APPROVED
    return None


@dataclass(frozen=True)
class PresentationDocumentStatus:
    """Статус одного документа предъявления (А/В/С).

    Args:
        raw_status: Значение как пришло от СОД — показывается человеку, если
            код не распознан.
        field: Имя поля, из которого взято значение (для диагностики).

    Kwargs:
        status: Канонический код `A`/`B`/`C`; `None` — не распознан.
        external_id: Идентификатор документа в СОД, если он был в строке.
        title: Наименование/шифр документа, если он был в строке.
    """

    raw_status: str
    status: str | None = None
    external_id: str | None = None
    title: str | None = None
    field: str | None = None

    @property
    def recognized(self) -> bool:
        """Распознан ли статус как один из трёх финальных."""
        return self.status in DOC_STATUSES

    @property
    def label(self) -> str:
        """Подпись для человека: каноническая либо исходный текст СОД."""
        if self.status in DOC_STATUS_LABELS:
            return DOC_STATUS_LABELS[self.status]
        return f"статус не распознан: {self.raw_status}".strip()


@dataclass(frozen=True)
class PresentationSetStatus:
    """Статус комплекта/тома — **как его прислал СОД** (не пересчитывается).

    Args:
        raw_state: Значение как пришло от СОД.
        field: Имя поля, из которого взято значение.

    Kwargs:
        state: Канонический код `A`/`B`/`C`/`under_review`/`annulled` либо
            `None`, если значение не распознано.
        scope: Что именно описано — `комплект` или `том` (по имени поля),
            если это видно.
    """

    raw_state: str
    state: str | None = None
    field: str | None = None
    scope: str | None = None

    @property
    def recognized(self) -> bool:
        """Распознано ли состояние как известное (финальное или промежуточное)."""
        return self.state in KNOWN_SET_STATES

    @property
    def label(self) -> str:
        """Подпись для человека."""
        if self.state in SET_STATE_LABELS:
            return SET_STATE_LABELS[self.state]
        return f"состояние не распознано: {self.raw_state}".strip()


@dataclass
class PresentationStatuses:
    """Статусы одного протокола предъявления: документы и комплект/том."""

    documents: list[PresentationDocumentStatus] = field(default_factory=list)
    set_status: PresentationSetStatus | None = None
    diagnostics: list[str] = field(default_factory=list)

    @property
    def has_any(self) -> bool:
        """Пришли ли от СОД хоть какие-то статусы по этому протоколу."""
        return bool(self.documents) or self.set_status is not None


def _protocol_label(row: dict[str, Any]) -> str:
    """Подпись протокола для текста диагностики."""
    raw = row.get("external_id")
    if isinstance(raw, (str, int)) and str(raw).strip():
        return f"протокол {raw}"
    return "предъявление"


def _scalar_text(value: Any) -> str | None:
    """Строковое представление скалярного значения (иначе `None`)."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (str, int, float)):
        text = str(value).strip()
        return text or None
    return None


def _read_entry(
    entry: dict[str, Any]
) -> tuple[str | None, str | None]:
    """Вытащить сырое значение статуса и имя поля из объекта документа.

    Returns:
        Пару «сырое значение + имя поля» (оба `None` — статуса в объекте нет).
    """
    for key, value in entry.items():
        if not _hinted(key, _STATUS_KEY_HINTS):
            continue
        text = _scalar_text(value)
        if text is not None:
            return text, str(key)
    # Имя поля не опознано — берём первое скалярное значение, которое имеет
    # смысл статуса (терпимость к чужим именам, как у контейнера К5).
    for key, value in entry.items():
        text = _scalar_text(value)
        if text is None:
            continue
        if normalize_presentation_status(text) is not None:
            return text, str(key)
    return None, None


def _document_status(
    entry: dict[str, Any], protocol: str, result: PresentationStatuses
) -> PresentationDocumentStatus | None:
    """Собрать статус одного документа; неопознанное — диагностика."""
    raw, field_name = _read_entry(entry)
    external_id = None
    title = None
    for key, value in entry.items():
        text = _scalar_text(value)
        if text is None:
            continue
        if external_id is None and _hinted(
            key, ("external_id", "document_id", "doc_id", "id", "code", "шифр")
        ):
            external_id = text
        elif title is None and _hinted(key, _TITLE_KEY_HINTS):
            title = text
    if raw is None:
        result.diagnostics.append(
            f"{protocol}: у документа статус не найден — запись показана без "
            "статуса (перечень полей статусов контрактом не ратифицирован)"
        )
        return None
    status = normalize_presentation_status(raw)
    if status not in DOC_STATUSES:
        result.diagnostics.append(
            f"{protocol}: статус документа {raw!r} не распознан как А/В/С — "
            "показан как есть"
        )
        status = None
    return PresentationDocumentStatus(
        raw_status=raw,
        status=status,
        external_id=external_id,
        title=title,
        field=field_name,
    )


def _looks_like_document_entry(entry: dict[str, Any]) -> bool:
    """Похож ли объект на строку документа со статусом."""
    if not isinstance(entry, dict):
        return False
    if not any(
        _scalar_text(value) is not None and _hinted(key, _STATUS_KEY_HINTS)
        for key, value in entry.items()
    ) and not any(
        normalize_presentation_status(_scalar_text(value)) is not None
        for value in entry.values()
        if _scalar_text(value) is not None
    ):
        return False
    return any(
        _scalar_text(value) is not None
        and _hinted(key, ("external_id", "document_id", "doc_id", "id", "code", "шифр"))
        for key, value in entry.items()
    )


def _collect_documents(
    node: dict[str, Any], protocol: str, result: PresentationStatuses, depth: int = 1
) -> None:
    """Найти перечень статусов документов в объекте (терпимо к имени ключа)."""
    for key, value in node.items():
        if key in _EXCLUDED_ROW_KEYS:
            continue
        doc_container = _hinted(key, _DOC_KEY_HINTS)
        if isinstance(value, list) and value and all(
            isinstance(item, dict) for item in value
        ):
            entries = [item for item in value if _looks_like_document_entry(item)]
            if doc_container or len(entries) == len(value):
                if not entries:
                    result.diagnostics.append(
                        f"{protocol}: перечень документов {key!r} пришёл без "
                        "распознаваемых статусов"
                    )
                    continue
                for item in entries:
                    doc = _document_status(item, protocol, result)
                    if doc is not None:
                        result.documents.append(doc)
                continue
        if isinstance(value, dict):
            if doc_container:
                scalars = {
                    k: _scalar_text(v)
                    for k, v in value.items()
                    if _scalar_text(v) is not None
                }
                if scalars:
                    # Форма «документы: {"Д-01": "А", "Д-02": "С"}».
                    for doc_id, text in scalars.items():
                        status = normalize_presentation_status(text)
                        if status not in DOC_STATUSES:
                            result.diagnostics.append(
                                f"{protocol}: статус документа {doc_id!r} "
                                f"{text!r} не распознан как А/В/С — показан как есть"
                            )
                            status = None
                        result.documents.append(
                            PresentationDocumentStatus(
                                raw_status=text,
                                status=status,
                                external_id=str(doc_id),
                                field=str(key),
                            )
                        )
                    continue
                if _looks_like_document_entry(value):
                    doc = _document_status(value, protocol, result)
                    if doc is not None:
                        result.documents.append(doc)
                    continue
            if depth < MAX_NESTING and (
                key in _WRAPPER_KEYS or doc_container or not _hinted(key, _SET_KEY_HINTS)
            ):
                _collect_documents(value, protocol, result, depth + 1)


def _set_scope(key: str) -> str | None:
    """Что описывает поле статуса — комплект, том или не видно."""
    compact = _compact(key.lower())
    if "том" in compact or "volume" in compact:
        return "том"
    if "комплект" in compact or "increment" in compact or "package" in compact:
        return "комплект"
    return None


def _strict_set_state(value: str) -> str | None:
    """Однозначное состояние комплекта для поля с общим именем `status`.

    Общее имя поля не говорит, о чём статус, поэтому принимаются только
    однозначные формы: одиночная буква А/В/С и русские словесные формы.
    Английское `accepted` сюда не проходит — это исход протокола, а не статус
    комплекта, и связывать их значило бы выдумать поле.
    """
    text = _compact(value.lower())
    if text in _SINGLE_LETTER:
        return _SINGLE_LETTER[text]
    if text.startswith(("согласован", "не согласован", "доработ", "аннулир")):
        return normalize_presentation_status(value)
    return None


def _collect_set_status(
    node: dict[str, Any], protocol: str, result: PresentationStatuses, depth: int = 1
) -> None:
    """Найти статус комплекта/тома как прислал СОД (без пересчёта)."""
    if result.set_status is not None:
        return
    for key, value in node.items():
        if key in _EXCLUDED_ROW_KEYS:
            continue
        field_of_set = _hinted(key, _SET_KEY_HINTS)
        generic = _compact(str(key).lower()) in _GENERIC_SET_KEYS
        if isinstance(value, dict):
            if (
                (field_of_set or generic or key in _WRAPPER_KEYS)
                and depth < MAX_NESTING
            ):
                _collect_set_status(value, protocol, result, depth + 1)
            if result.set_status is not None:
                return
            continue
        if not (field_of_set or generic):
            continue
        text = _scalar_text(value)
        if text is None:
            continue
        state = normalize_presentation_status(text)
        if generic and not field_of_set:
            state = _strict_set_state(text)
            if state is None:
                # Поле с общим именем и неоднозначным значением — не наш факт.
                continue
        if state not in KNOWN_SET_STATES:
            result.diagnostics.append(
                f"{protocol}: состояние комплекта/тома в поле {key!r} "
                f"{text!r} не распознано — показано как есть"
            )
            state = None
        result.set_status = PresentationSetStatus(
            raw_state=text, state=state, field=str(key), scope=_set_scope(key)
        )
        return


def parse_presentation_statuses(row: dict[str, Any]) -> PresentationStatuses:
    """Разобрать статусы предъявления из строки протокола К5.

    Разбор ничего не пересчитывает: статус комплекта берётся готовым (его
    считает СОД по наихудшему документу), статус документа — тоже из ответа.
    Отсутствие статусов не является ошибкой и не превращается в «А»:
    статусов просто нет, и интерфейс говорит об этом прямо.

    Args:
        row: Сырая строка протокола из конверта К5.

    Returns:
        Разобранные статусы с диагностикой неопознанных значений.
    """
    result = PresentationStatuses()
    if not isinstance(row, dict):
        result.diagnostics.append(
            "строка предъявления не является объектом: статусы не прочитаны"
        )
        return result
    protocol = _protocol_label(row)
    _collect_documents(row, protocol, result)
    _collect_set_status(row, protocol, result)
    return result
