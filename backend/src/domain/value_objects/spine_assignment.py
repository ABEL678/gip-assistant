"""Value-объекты задания сверху (пакет Г11, контракт спайна ред. 2.5 §3.7).

Чистый stdlib (AGENTS.md: домен не зависит от fastapi/sqlalchemy/pydantic).

Задание — **разовое исключение** из штатного режима (§1.4): ГИП не становится
источником состава проекта, он один раз задаёт пустой в СОД тип объекта или
раздел/марку вне набора. Из этого следуют все правила модуля:

- **один вызов — один объект** (§3.7 «Чего задание не делает»): пакетной
  отправки нет, поэтому в грузе нет ни списков заданий, ни состава проекта;
- `reason`, `initiator_label`, `assigned_at` обязательны: у задания есть
  обоснование и автор, иначе оно неотличимо от штатной синхронизации;
- `initiator_label` — **отображаемое имя**, внутренние UUID ГИП наружу не
  выходят (§1.1, `API.md`);
- `external_id` = `gip-assign-<hex16>` (§1.2), присваивается один раз и не
  переиспользуется;
- **груз замораживается один раз** (`AssignmentFact`): `assigned_at` и тело
  берутся при первом обращении и переиспользуются при повторе. Иначе повтор
  после недоставленного ответа нёс бы другой `assigned_at` → другой
  `payload_hash` при том же `external_id` → `409 idempotency_conflict`,
  который человек читал бы как ложное расхождение (аудит Г11, B1).
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from enum import StrEnum

from backend.src.domain.value_objects.spine import message_payload_version

#: Схема сообщения задания (§3.7 «Транспорт», имя зафиксировано с С14).
ASSIGNMENT_SCHEMA = "k6-assignment-v1"

#: Путь входящего потока СОД (§3.7). База уже содержит `/api/v1` (§2).
ASSIGNMENT_PATH_TEMPLATE = "/projects/{project_code}/assignments/sync/"

#: Write-scope СОД, без которого задание не принимается (§2.1, §3.7).
#: ГИП его не выдумывает: токен выдаётся с этим scope в СОД.
ASSIGNMENT_SCOPE = "project:assign"

#: Префикс `external_id` задания (§1.2).
ASSIGNMENT_EXTERNAL_ID_PREFIX = "gip-assign-"

#: Длина hex-части `external_id` (`<hex16>`, §1.2).
ASSIGNMENT_EXTERNAL_ID_HEX_LEN = 16

#: Пределы полей §3.7.
MAX_REASON_LEN = 500
MAX_NAME_LEN = 255
MAX_LABEL_LEN = 255
MAX_SECTION_CODE_LEN = 20
#: Общий предел `value` на границе HTTP: приёмная сторона (С14) допускает до
#: 255 и проверяет 20 только для `kind="section"`. Точная граница по виду
#: задания — доменное правило ниже (`SpineAssignmentService._validate`), иначе
#: длинное значение типа объекта получало бы 422 с текстом про код раздела.
MAX_VALUE_LEN = 255

#: Форма кода раздела/марки из §3.7.
SECTION_CODE_RE = re.compile(r"^[A-Za-zА-Яа-я0-9_\-]+$")


class AssignmentKind(StrEnum):
    """Что именно задаётся — ровно два вида (§3.7).

    Задание **не может** задать стадию, переименовать раздел, изменить
    пресет или отменить штатную правку СОД: перечня видов закрыт.
    """

    OBJECT_TYPE = "object_type"  # тип объекта проекта, когда в СОД пусто
    SECTION = "section"  # раздел/марка вне набора


class AssignmentOutcome(StrEnum):
    """Исход задания с точки зрения ГИП (не путать со статусом СОД).

    Разделение нужно, чтобы человек видел **разницу** между «СОД отказал по
    факту» (`value_already_set`), «у ГИПа нет права» (`forbidden`) и «связи
    нет» (`unavailable`): раньше все три выглядели одинаково — «ошибка».

    Два вида `409` контракта (§2.3, §3.7) различаются и здесь:
    `value_already_set` — в СОД уже **другое** значение (расхождение
    разбирает человек), `idempotency_conflict` — то же задание пришло с
    другим содержимым версии (ответ прошлой отправки, видимо, не дошёл).
    Один текст на оба случая — это ложный диагноз (аудит Г11, M1/B1).
    """

    APPLIED = "applied"  # 200 applied — задание применено
    DUPLICATE = "duplicate"  # 200 duplicate / повтор не отправлялся
    VALUE_ALREADY_SET = "value_already_set"  # 409 — в СОД уже другое значение
    IDEMPOTENCY_CONFLICT = "idempotency_conflict"  # 409 — та же версия, другой хеш
    REASON_REQUIRED = "reason_required"  # 422 — нет обоснования
    REJECTED = "rejected"  # 422 — прочий отказ схемы/правил СОД
    FORBIDDEN = "forbidden"  # 403 — у токена нет scope `project:assign`
    UNAUTHORIZED = "unauthorized"  # 401 — токен не принят
    NOT_FOUND = "not_found"  # 404 — проекта нет в СОД
    UNAVAILABLE = "unavailable"  # сеть/таймаут/5xx — СОД не ответил
    UNEXPECTED = "unexpected_response"  # 2xx без понятного статуса
    SKIPPED = "skipped"  # спайн отключён/вызов пропущен — не отправлено
    INVALID = "invalid_assignment"  # отказ до сети (валидация ГИП)


#: Человеческие сообщения: что произошло и что делать.
#:
#: Формулировка `VALUE_ALREADY_SET` — дословно из §3.7/§8 (Г11): расхождение
#: разбирает человек, и это **не** сбой сети.
HUMAN_MESSAGES: dict[AssignmentOutcome, str] = {
    AssignmentOutcome.APPLIED: (
        "Задание применено в СОД. Значение вернётся в ГИП при следующей "
        "синхронизации состава проекта — ждать ответа не нужно."
    ),
    AssignmentOutcome.DUPLICATE: (
        "В СОД это значение уже задано — повтор не создал новой записи."
    ),
    AssignmentOutcome.VALUE_ALREADY_SET: (
        "В СОД уже задано другое значение — разберите расхождение. "
        "Задание не применено, правда СОД не перезаписана."
    ),
    AssignmentOutcome.IDEMPOTENCY_CONFLICT: (
        "Это задание уже отправлялось в СОД, но тогдашний ответ не дошёл, и "
        "СОД видит другую версию тех же данных. Повтор не применён: сначала "
        "сверьте состав проекта синхронизацией — возможно, значение уже "
        "задано и повторять задание не нужно."
    ),
    AssignmentOutcome.REASON_REQUIRED: (
        "СОД отклонил задание: не указано основание (reason). "
        "Задание не применено — укажите основание и отправьте снова."
    ),
    AssignmentOutcome.REJECTED: (
        "СОД отклонил задание. Задание не применено — причина в журнале "
        "вызовов спайна."
    ),
    AssignmentOutcome.FORBIDDEN: (
        "Нет права на задание: токену спайна не выдан scope "
        f"«{ASSIGNMENT_SCOPE}». Задание не отправлено — обратитесь к "
        "администратору СОД."
    ),
    AssignmentOutcome.UNAUTHORIZED: (
        "СОД не принял токен спайна (401). Задание не отправлено — "
        "проверьте настройки подключения к СОД."
    ),
    AssignmentOutcome.NOT_FOUND: (
        "Проект не найден в СОД — задание не отправлено."
    ),
    AssignmentOutcome.UNAVAILABLE: (
        "СОД недоступен: задание не отправлено. Это сбой связи, а не решение "
        "СОД — повторите позже."
    ),
    AssignmentOutcome.UNEXPECTED: (
        "СОД ответил успехом без понятного статуса. Проверьте состав проекта "
        "синхронизацией: задание могло примениться."
    ),
    AssignmentOutcome.SKIPPED: (
        "Задание не отправлено: спайн отключён в настройках ГИП или вызов "
        "пропущен. Проверьте подключение к СОД и повторите."
    ),
    AssignmentOutcome.INVALID: (
        "Задание не отправлено: данные формы не прошли проверку."
    ),
}

#: Сообщение для повтора, который **не** ушёл в сеть: задание уже применено.
#:
#: Отличается от `DUPLICATE` (ответ СОД `200 duplicate`): здесь новой записи
#: нет ни в СОД, ни в ГИП, потому что запроса не было вовсе.
ALREADY_APPLIED_MESSAGE = (
    "Это задание (то же значение и основание) уже применено в СОД ранее — "
    "повтор не отправлялся, новых записей нет."
)

#: Исход → HTTP-код ответа ГИП (роут отдаёт `JSONResponse`).
#:
#: `value_already_set` — это **409**, а не 5xx: расхождение факта, а не сбой.
#: `idempotency_conflict` — тоже 409: та же версия с другим хешем (§7.3).
#: `unexpected_response` — 502: вышестоящий сервер ответил так, что ответ
#: ГИП понять не может (иначе получился бы тихий успех).
OUTCOME_HTTP_STATUS: dict[AssignmentOutcome, int] = {
    AssignmentOutcome.APPLIED: 200,
    AssignmentOutcome.DUPLICATE: 200,
    AssignmentOutcome.VALUE_ALREADY_SET: 409,
    AssignmentOutcome.IDEMPOTENCY_CONFLICT: 409,
    AssignmentOutcome.REASON_REQUIRED: 422,
    AssignmentOutcome.REJECTED: 422,
    AssignmentOutcome.INVALID: 422,
    AssignmentOutcome.FORBIDDEN: 403,
    AssignmentOutcome.UNAUTHORIZED: 401,
    AssignmentOutcome.NOT_FOUND: 404,
    AssignmentOutcome.UNAVAILABLE: 503,
    AssignmentOutcome.UNEXPECTED: 502,
    AssignmentOutcome.SKIPPED: 503,
}


#: Исходы, которыми задание **закрыто**: только они гасят повтор.
#:
#: `200 {status:"applied"|"duplicate"}` — доказанный успех из ответа СОД
#: (§3.7 шаг 4). Любой другой исход (в т.ч. `unexpected_response` на `2xx` с
#: непонятным телом) закрытым не считается: повтор обязан уйти в сеть, иначе
#: получится тихий успех «уже применено», которого никто не подтверждал.
SETTLED_OUTCOMES: frozenset[AssignmentOutcome] = frozenset(
    {AssignmentOutcome.APPLIED, AssignmentOutcome.DUPLICATE}
)


def assignment_external_id(
    *,
    project_code: str,
    kind: AssignmentKind,
    value: str,
    name: str | None,
    reason: str,
) -> str:
    """`external_id` задания: `gip-assign-<hex16>` (§1.2, §3.7).

    Идентификатор выводится из **существа решения** (проект, вид, значение,
    наименование, основание) и потому:

    - присваивается один раз — от первого HTTP до конца жизни задания он не
      меняется, даже если запрос повторяют после сбоя;
    - не переиспользуется для другого решения: другое значение или другое
      основание дают другой идентификатор, и СОД видит новое задание, а не
      «ту же версию с другим хешем» (что дало бы `409 idempotency_conflict`);
    - сам по себе идемпотентности **не даёт**: СОД сравнивает ещё и
      `payload_hash`, а в факт входит `assigned_at`. Поэтому момент решения и
      груз замораживаются один раз в записи задания (`AssignmentFact`) и
      берутся оттуда при каждом повторе.

    Момент решения (`assigned_at`) и автор (`initiator_label`) в вывод не
    входят: повтор того же решения другим ГИПом — то же задание, а не новое.
    """
    raw = "|".join(
        [
            project_code,
            kind.value,
            value,
            name or "",
            " ".join(reason.split()),
        ]
    ).encode("utf-8")
    digest = hashlib.sha256(raw).hexdigest()[:ASSIGNMENT_EXTERNAL_ID_HEX_LEN]
    return f"{ASSIGNMENT_EXTERNAL_ID_PREFIX}{digest}"


@dataclass(frozen=True)
class AssignmentDecision:
    """Проверенное решение ГИПа, готовое к отправке (один объект, §3.7)."""

    project_code: str
    kind: AssignmentKind
    value: str
    reason: str
    initiator_label: str
    name: str | None = None

    def payload(
        self, *, external_id: str, assigned_at_iso: str
    ) -> tuple[dict[str, object], str]:
        """Тело задания по §3.7 и версия сообщения `<schema>.<hash12>`.

        Один объект на вызов: в теле нет ни списков, ни состава проекта.
        `name` уходит только для `kind="section"` — для типа объекта поля нет
        вовсе (не `null`): так запись «обязательный для раздела» остаётся
        однозначной и на стороне приёмника.
        """
        body: dict[str, object] = {
            "external_id": external_id,
            "project_code": self.project_code,
            "kind": self.kind.value,
            "value": self.value,
            "reason": self.reason,
            "initiator_label": self.initiator_label,
            "assigned_at": assigned_at_iso,
            "payload_version": ASSIGNMENT_SCHEMA,
        }
        if self.kind == AssignmentKind.SECTION and self.name:
            body["name"] = self.name
        return body, message_payload_version(ASSIGNMENT_SCHEMA, body)


@dataclass
class AssignmentResult:
    """Итог задания для человека: исход, текст, `external_id` и код HTTP."""

    outcome: AssignmentOutcome
    external_id: str
    message: str = ""
    http_status: int | None = None
    applied_value: str | None = None
    payload_version: str | None = None
    sent: bool = False

    @property
    def ok(self) -> bool:
        """Успех — только `applied` и `duplicate` (§3.7)."""
        return self.outcome in (
            AssignmentOutcome.APPLIED,
            AssignmentOutcome.DUPLICATE,
        )
