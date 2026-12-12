"""Область этапа в К2: отправка `section_scope` и разбор отказа (пакет Г9).

Контракт спайна ред. 2.5, §5.2 (схема `k2-stage-v1`), §5.2.1 (валидация
области), §5.3–§5.5 и §8 строка Г9. Чистый stdlib (AGENTS.md: домен не
зависит от fastapi/sqlalchemy/pydantic).

**Что уходит.** `ReleaseStage.section_codes` — коды разделов ПП № 87, известные
самому ГИПу, — впервые начинает уходить в СОД полем `section_scope`: список
**кодов** без наименований. Названия, `order`, `parent_code` и `canonical_mark`
в этап не переезжают: разделы — правда СОД (П1), ГИП на них только ссылается
(§5.7). Правила §8 Г9 дословно и их выражения здесь:

- «`[]` не отправляется никогда» → пустой список даёт **отсутствие поля**
  (`SECTION_SCOPE_FIELD`), а не пустой массив. Двусмысленности «выпускаем
  ничего / забыли передать» из §5.2.1 в грузе не возникает вовсе;
- «„все разделы“ — поле отсутствует или `null`» → отсутствие и есть наш выбор
  для «всех разделов»: `null` тоже допустим контрактом, но грузить пустой
  смысл незачем — поле `null` не отправляется;
- «ответ `409` разбирается в UI как „раздел не найден в СОД — обновите К0-a и
  повторите“, а не как сбой сети» → `classify_section_scope_refusal` даёт
  человеческий текст **на каждую** причину отказа, а `409` с чужим смыслом
  (`idempotency_conflict`, §5.5) и `409` без конверта не перехватываются и
  остаются с прежним поведением.

**Почему причин `409` больше одной.** `state_conflict` в §2.3 — **семейство**
доменных конфликтов, а не синоним «нет раздела». Приёмная сторона К2 отдаёт
этим кодом как минимум два разных смысла: «кода нет в актуальном составе
К0-a» (`details.unknown_section_codes`, §5.2.1) и «внешний идентификатор уже
связан с другой записью» (`details.reason="external_id_object_mismatch"`,
§7.1, `sod-project`: `external_api/views_release_stage.py`). Первое чинится
обновлением состава, второе — нет, поэтому один текст на оба смысла был бы
ложным диагнозом и предлагал бы бесполезное действие.

**Почему дубли дедуплицируются, а пустые коды — нет.** Дубль смысла области
не меняет, ошибка на нём только мешала бы (§5.2.1, строка «Дубли кодов»).
Пустой/пробельный код — не дубль, а дефект строки: молча выбросить его значит
расширить область (после отбрасывания всех кодов этап стал бы «по всем
разделам», хотя человек объявил ограничение) — ровно то «молчаливое
игнорирование», которое §5.2.1 запрещает. Поэтому груз, в котором **после
`trim` не осталось ни одного кода**, не собирается (`ValueError`, до сети);
одиночные пустые элементы вперемешку с валидными отбрасываются молча.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum

#: Поле груза К2, которым передаётся область этапа (§5.2).
#:
#: Пределы области (§5.2: ≤200 кодов, каждый ≤20 символов) проверяет **СОД**
#: схемой запроса — это его словарь и его отказ. ГИП пределы не дублирует:
#: локальная проверка отсекала бы коды, которые СОД как раз принял бы (П1).
SECTION_SCOPE_FIELD = "section_scope"

#: `code` конверта §2.2, означающий доменное расхождение (§5.2.1: «кода нет в
#: актуальном составе К0-a»). `422` здесь не годится: форма верна, расходится
#: факт, и повтор после обновления состава пройдёт тем же байт-в-байт грузом.
#: Тот же `code` несёт и другой смысл — см. `EXTERNAL_ID_OBJECT_MISMATCH_REASON`.
STATE_CONFLICT_CODE = "state_conflict"

#: `details` конверта §5.2.1: полный список неизвестных СОД кодов.
UNKNOWN_SECTION_CODES_KEY = "unknown_section_codes"

#: `details.reason` конверта §5.2.1 — запасной признак того же отказа.
UNKNOWN_SECTION_CODES_REASON = "unknown_section_codes"

#: `details.reason` **другого** `409 state_conflict` (§7.1): внешний
#: идентификатор этапа уже связан с другой записью в СОД. К составу разделов
#: отношения не имеет, и обновление К0-a его не лечит — поэтому свой текст.
EXTERNAL_ID_OBJECT_MISMATCH_REASON = "external_id_object_mismatch"

#: `code` конверта §2.2 у **третьего** `409` (§5.5): та же версия этапа пришла
#: с другим содержимым. Это не расхождение области, и текст про К0-a здесь был
#: бы ложным диагнозом — поэтому такой ответ разбирается прежним путём.
IDEMPOTENCY_CONFLICT_CODE = "idempotency_conflict"


class SectionScopeOutcome(StrEnum):
    """Исход отказа СОД по К2 в терминах человека (не HTTP-код СОД)."""

    #: `409 state_conflict`: кодов нет в актуальном составе К0-a (§5.2.1).
    UNKNOWN_SECTIONS = "unknown_sections"
    #: `409 state_conflict`: внешний идентификатор занят другой записью (§7.1).
    EXTERNAL_ID_MISMATCH = "external_id_mismatch"
    #: `409 state_conflict` без распознанного `details.reason`: смысл неизвестен.
    UNRECOGNIZED_CONFLICT = "unrecognized_state_conflict"


#: Что человеку сказать про неизвестные разделы (§8 Г9 дословно: «обновите
#: К0-a и повторите»). Не «сбой сети»: СОД ответил, и ответ понятен.
UNKNOWN_SECTIONS_MESSAGE = (
    "СОД не нашёл в составе проекта разделы из области этапа — этап не "
    "записан. Обновите состав (К0-a) и повторите отправку: если раздела в "
    "СОД ещё нет, сначала заведите его там."
)

#: Второй смысл того же `409`: чинится не составом, а разбором реестра §7.1.
EXTERNAL_ID_MISMATCH_MESSAGE = (
    "СОД отказал: внешний идентификатор этапа уже связан с другой записью — "
    "этап не записан. Обновление состава (К0-a) здесь не поможет: повтор той "
    "же отправки придёт к тому же отказу. Передайте ответ СОД разработчикам — "
    "нужен разбор реестра внешних идентификаторов (§7.1)."
)

#: Третий случай: `state_conflict` без известного `details.reason`. Честный
#: текст: причина не детализирована, и «обновите состав» может быть ни при чём.
UNRECOGNIZED_CONFLICT_MESSAGE = (
    "СОД отклонил запись этапа по расхождению состояния (state_conflict) — "
    "этап не записан. Причина в ответе СОД не детализирована, поэтому "
    "обновление состава (К0-a) может быть ни при чём. Повторите отправку; "
    "если отказ повторится, передайте ответ СОД разработчикам."
)


@dataclass(frozen=True)
class SectionScopeRefusal:
    """Разобранный отказ СОД: исход, текст человеку и коды области."""

    outcome: str
    message: str
    unknown_section_codes: tuple[str, ...] = ()


def normalize_section_scope(codes: Iterable[str] | None) -> list[str]:
    """Коды области из строки этапа: `trim`, дедупликация, порядок сохраняется.

    Args:
        codes: `ReleaseStage.section_codes` (JSONB-массив) либо `None`.

    Returns:
        Нормализованный список кодов — **пустой** для «всех разделов»
        (`None` и `[]` дают одно и то же: поля в грузе не будет).

    Raises:
        ValueError: непустой вход дал пустой результат, то есть все коды пусты
            или пробельны. Молча превратить это в «этап по всем разделам»
            нельзя: человек объявил ограничение, а получил бы его отсутствие
            (§5.2.1, «Молчаливое игнорирование запрещено»). Одиночные пустые
            элементы рядом с валидными кодами отбрасываются молча: область от
            них не сужается и не расширяется.
    """
    if not codes:
        return []
    normalized: list[str] = []
    seen: set[str] = set()
    for raw in codes:
        code = str(raw).strip()
        if not code or code in seen:
            continue
        seen.add(code)
        normalized.append(code)
    if not normalized:
        raise ValueError(
            "область этапа задана, но не содержит ни одного кода раздела — "
            "исправьте область или очистите её целиком (пустая область "
            "означает «все разделы» и в СОД не отправляется)"
        )
    return normalized


def section_scope_payload(codes: Iterable[str] | None) -> dict[str, list[str]]:
    """Фрагмент груза К2 с областью: `{}` для «всех разделов», иначе поле.

    Отдельная функция, а не `body[field] = ...` в сервисе: правило «пустой
    список не отправляется никогда» (§8 Г9) должно быть одним и проверяемым,
    а не разбросанным по веткам сборки груза.
    """
    scope = normalize_section_scope(codes)
    if not scope:
        return {}
    return {SECTION_SCOPE_FIELD: scope}


def classify_section_scope_refusal(
    *,
    code: str | None,
    reason: str | None = None,
    details: dict[str, object] | None = None,
) -> SectionScopeRefusal | None:
    """Разобрать `409` от СОД: что именно случилось и что сказать человеку.

    Признаки берутся из конверта §2.2 (тот же механизм, что в Г11), а не из
    текста ошибки. Три различимых исхода — и разные тексты на каждый:

    - `details.unknown_section_codes` (список) либо
      `details.reason="unknown_section_codes"` → `UNKNOWN_SECTIONS`: раздела
      нет в актуальном составе К0-a (§5.2.1), лечится обновлением состава;
    - `details.reason="external_id_object_mismatch"` → `EXTERNAL_ID_MISMATCH`:
      идентификатор занят другой записью (§7.1), состав тут ни при чём;
    - иной `state_conflict` без распознанного `reason` → `UNRECOGNIZED_CONFLICT`:
      честный текст «причина не детализирована», а не выдуманный диагноз.

    Не перехватываются (возвращается `None`, прежний путь маппинга ошибок):
    `idempotency_conflict` (§5.5, другой смысл) и `409` без конверта —
    различить причины там нельзя.

    Args:
        code: `code` конверта §2.2 (`None`, если конверта нет).
        reason: `details.reason` конверта (если адаптер отдал его отдельно).
        details: `details` конверта целиком.

    Returns:
        Разобранный отказ по К2 либо `None`, если ответ разбирается прежним
        путём.
    """
    envelope = dict(details or {})
    if reason is None:
        raw_reason = envelope.get("reason")
        reason = raw_reason if isinstance(raw_reason, str) else None
    if code == IDEMPOTENCY_CONFLICT_CODE:
        return None
    raw_codes = envelope.get(UNKNOWN_SECTION_CODES_KEY)
    if reason == UNKNOWN_SECTION_CODES_REASON or (
        code == STATE_CONFLICT_CODE and isinstance(raw_codes, list)
    ):
        codes = _clean_codes(raw_codes if isinstance(raw_codes, list) else [])
        return SectionScopeRefusal(
            outcome=SectionScopeOutcome.UNKNOWN_SECTIONS.value,
            message=unknown_sections_message(codes),
            unknown_section_codes=tuple(codes),
        )
    if reason == EXTERNAL_ID_OBJECT_MISMATCH_REASON:
        return SectionScopeRefusal(
            outcome=SectionScopeOutcome.EXTERNAL_ID_MISMATCH.value,
            message=EXTERNAL_ID_MISMATCH_MESSAGE,
        )
    if code == STATE_CONFLICT_CODE:
        return SectionScopeRefusal(
            outcome=SectionScopeOutcome.UNRECOGNIZED_CONFLICT.value,
            message=UNRECOGNIZED_CONFLICT_MESSAGE,
        )
    return None


def unknown_sections_message(codes: Iterable[str] | None = None) -> str:
    """Человеческий текст отказа по области: причина + что делать (+ коды).

    Список кодов показывается полностью (§5.2.1: «не первым найденным кодом —
    заявка чинится одним шагом») и **один раз**: дописывать его в интерфейсе
    повторно не нужно.
    """
    listed = _clean_codes(codes)
    if not listed:
        return UNKNOWN_SECTIONS_MESSAGE
    return f"{UNKNOWN_SECTIONS_MESSAGE} Неизвестные коды: {', '.join(listed)}."


def _clean_codes(raw: Iterable[object] | None) -> list[str]:
    """Коды из ответа СОД: `trim`, без пустых, порядок сохраняется."""
    codes: list[str] = []
    for item in raw or []:
        text = str(item).strip()
        if text and text not in codes:
            codes.append(text)
    return codes
