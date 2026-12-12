"""Отправка задания сверху в СОД (пакет Г11, контракт ред. 2.5 §3.7).

**Что это.** Единственный исходящий поток, в котором ГИП меняет данные
проекта, являющиеся правдой СОД: разовое задание типа объекта (когда в СОД
пусто) либо раздела/марки вне набора. Это **исключение**, а не режим (§1.4):
- один вызов — ровно один объект, пакетной отправки нет (§3.7);
- ГИП ничего не ждёт от СОД: после применения значение живёт по правилам СОД
  и возвращается обычным pull'ом, а не «следующим заданием»;
- очередь повторов (outbox) не используется намеренно: задание — решение
  человека с обоснованием, а не поток состояния. Недоставленное задание
  показывается человеку как недоставленное, повтор — его осознанное действие.

**Каждый ответ разбирается в понятный человеку исход** (`AssignmentOutcome`).
Ни один ответ не приводит ни к падению, ни к тихому успеху: неизвестный
`200` — `unexpected_response`, `409` — расхождение факта (не сбой сети),
`403` — нет scope `project:assign`, `422` — причина отказа.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from datetime import UTC, datetime

from backend.src.domain.ports.repositories import SpineCallLogRepository
from backend.src.domain.ports.spine_port import (
    SpineAuthError,
    SpineNotFoundError,
    SpinePayloadConflictError,
    SpinePayloadRejectedError,
    SpineRequest,
    SpineResponse,
    SpineScopeError,
    SpineUnavailableError,
)
from backend.src.domain.services.spine_call_service import SpineCallService
from backend.src.domain.value_objects.enums import (
    ObjectType,
    SpineCallStatus,
    SpineContract,
)
from backend.src.domain.value_objects.spine import call_key_for
from backend.src.domain.value_objects.spine_assignment import (
    ALREADY_APPLIED_MESSAGE,
    ASSIGNMENT_PATH_TEMPLATE,
    ASSIGNMENT_SCHEMA,
    HUMAN_MESSAGES,
    MAX_LABEL_LEN,
    MAX_NAME_LEN,
    MAX_REASON_LEN,
    MAX_SECTION_CODE_LEN,
    SECTION_CODE_RE,
    AssignmentDecision,
    AssignmentKind,
    AssignmentOutcome,
    AssignmentResult,
    assignment_external_id,
)

logger = logging.getLogger(__name__)

#: Значения, которые СОД принимает в `kind="object_type"` (§3.7).
_OBJECT_TYPES: frozenset[str] = frozenset(t.value for t in ObjectType)

#: Признак отказа «нет основания» в тексте СОД (§2.3: `reason_required`).
_REASON_MARKER = "reason"

#: Причина записи в журнале, когда повтор не уходит в сеть.
_SKIP_REASON = "assignment already applied"


class SpineAssignmentService:
    """Готовит одно задание по §3.7, отправляет и разбирает ответ СОД."""

    def __init__(
        self,
        *,
        log_repo: SpineCallLogRepository,
        call_service: SpineCallService,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self._log_repo = log_repo
        self._call_service = call_service
        self._now = now or (lambda: datetime.now(UTC))

    async def send(
        self,
        *,
        project_code: str,
        kind: AssignmentKind | str,
        value: str,
        reason: str,
        initiator_label: str,
        name: str | None = None,
    ) -> AssignmentResult:
        """Отправить **одно** задание и вернуть исход для человека.

        Исключений не поднимает: любой отказ (валидация, сеть, отказ СОД)
        возвращается как `AssignmentResult` с человеческим сообщением —
        «тихий успех» и «упало всё» одинаково недоступны.
        """
        decision, failure = self._validate(
            project_code=project_code,
            kind=kind,
            value=value,
            reason=reason,
            initiator_label=initiator_label,
            name=name,
        )
        if failure is not None:
            return failure
        if decision is None:  # pragma: no cover - защита типов
            return self._invalid("не удалось собрать задание")

        external_id = assignment_external_id(
            project_code=decision.project_code,
            kind=decision.kind,
            value=decision.value,
            name=decision.name,
            reason=decision.reason,
        )
        body, version = decision.payload(
            external_id=external_id, assigned_at_iso=self._assigned_at_iso()
        )
        request = SpineRequest(
            contract=SpineContract.K6,
            path=ASSIGNMENT_PATH_TEMPLATE.format(
                project_code=decision.project_code
            ),
            payload=body,
            payload_version=version,
            call_key=call_key_for(
                decision.project_code, external_id, ASSIGNMENT_SCHEMA, body
            ),
            external_ids=[external_id],
            request_id=uuid.uuid4().hex,
        )

        # Повтор того же решения: в СОД это задание уже применено, второй
        # записи быть не должно (§3.7 «Повтор и идемпотентность»).
        last_ok = await self._log_repo.last_ok(SpineContract.K6, external_id)
        if last_ok is not None:
            await self._call_service.record_skipped(
                contract=SpineContract.K6,
                external_ids=[external_id],
                payload_version=version,
                request_id=request.request_id,
                reason=_SKIP_REASON,
            )
            return AssignmentResult(
                outcome=AssignmentOutcome.DUPLICATE,
                external_id=external_id,
                message=ALREADY_APPLIED_MESSAGE,
                http_status=last_ok.http_status,
                applied_value=decision.value,
                payload_version=version,
                sent=False,
            )

        try:
            response = await self._call_service.execute(request)
        except SpineScopeError:
            return self._fail(
                AssignmentOutcome.FORBIDDEN, external_id, version, 403
            )
        except SpineAuthError:
            return self._fail(
                AssignmentOutcome.UNAUTHORIZED, external_id, version, 401
            )
        except SpineNotFoundError:
            return self._fail(
                AssignmentOutcome.NOT_FOUND, external_id, version, 404
            )
        except SpinePayloadConflictError:
            # 409: в СОД уже задано другое значение — расхождение факта,
            # а не сбой сети. Человеку — «разберите расхождение».
            return self._fail(
                AssignmentOutcome.VALUE_ALREADY_SET, external_id, version, 409
            )
        except SpinePayloadRejectedError as err:
            return self._rejected(err, external_id, version)
        except SpineUnavailableError:
            return self._fail(
                AssignmentOutcome.UNAVAILABLE, external_id, version
            )

        if response.final_status == SpineCallStatus.SKIPPED:
            return self._fail(
                AssignmentOutcome.SKIPPED, external_id, version
            )
        return self._parse_success(
            response.body, external_id, version, decision.value, response
        )

    # ------------------------------------------------------------------
    # Разбор ответа
    # ------------------------------------------------------------------

    def _parse_success(
        self,
        body: dict | None,
        external_id: str,
        version: str,
        value: str,
        response: SpineResponse,
    ) -> AssignmentResult:
        """`200 {status:"applied"|"duplicate"}` (§3.7); иное — не успех."""
        status_value = (body or {}).get("status")
        if status_value == "applied":
            return AssignmentResult(
                outcome=AssignmentOutcome.APPLIED,
                external_id=external_id,
                message=HUMAN_MESSAGES[AssignmentOutcome.APPLIED],
                http_status=response.http_status,
                applied_value=str(
                    (body or {}).get("applied_value") or value
                ),
                payload_version=version,
                sent=True,
            )
        if status_value == "duplicate":
            return AssignmentResult(
                outcome=AssignmentOutcome.DUPLICATE,
                external_id=external_id,
                message=HUMAN_MESSAGES[AssignmentOutcome.DUPLICATE],
                http_status=response.http_status,
                applied_value=value,
                payload_version=version,
                sent=True,
            )
        # Успех без понятного статуса — не успех: иначе «применено» и
        # «СОД ответил что-то своё» выглядели бы одинаково.
        return AssignmentResult(
            outcome=AssignmentOutcome.UNEXPECTED,
            external_id=external_id,
            message=HUMAN_MESSAGES[AssignmentOutcome.UNEXPECTED],
            http_status=response.http_status,
            payload_version=version,
            sent=True,
        )

    def _rejected(
        self, err: SpinePayloadRejectedError, external_id: str, version: str
    ) -> AssignmentResult:
        """422: нет основания (`reason_required`) либо иная причина отказа."""
        detail = str(err).strip()
        outcome = (
            AssignmentOutcome.REASON_REQUIRED
            if _REASON_MARKER in detail.lower()
            else AssignmentOutcome.REJECTED
        )
        message = HUMAN_MESSAGES[outcome]
        if outcome == AssignmentOutcome.REJECTED and detail:
            # Причина от СОД — человеческий текст конверта §2.2; показываем
            # её как пояснение, но не вместо объяснения ГИПу.
            message = f"{message} Причина: {detail}"
        logger.info(
            "задание отклонено СОД (%s): %s", external_id, detail or "без текста"
        )
        return AssignmentResult(
            outcome=outcome,
            external_id=external_id,
            message=message,
            http_status=422,
            payload_version=version,
            sent=True,
        )

    @staticmethod
    def _fail(
        outcome: AssignmentOutcome,
        external_id: str,
        version: str,
        http_status: int | None = None,
    ) -> AssignmentResult:
        return AssignmentResult(
            outcome=outcome,
            external_id=external_id,
            message=HUMAN_MESSAGES[outcome],
            http_status=http_status,
            payload_version=version,
            sent=True,
        )

    # ------------------------------------------------------------------
    # Проверка формы (§3.7 «Атрибуты задания»)
    # ------------------------------------------------------------------

    def _validate(
        self,
        *,
        project_code: str,
        kind: AssignmentKind | str,
        value: str,
        reason: str,
        initiator_label: str,
        name: str | None,
    ) -> tuple[AssignmentDecision | None, AssignmentResult | None]:
        """Доменные правила формы: `(решение, None)` либо `(None, отказ)`."""
        code = (project_code or "").strip()
        if not code:
            return None, self._invalid("не указан код проекта")

        try:
            kind_enum = AssignmentKind(kind)
        except ValueError:
            return None, self._invalid(
                "вид задания может быть только object_type или section"
            )

        # Основание обязательно (§3.7): без него задание неотличимо от
        # штатной синхронизации. Пустое основание — `reason_required` (§2.3).
        reason_text = " ".join((reason or "").split())
        if not reason_text:
            return None, self._invalid(
                "укажите основание задания",
                AssignmentOutcome.REASON_REQUIRED,
            )
        if len(reason_text) > MAX_REASON_LEN:
            return None, self._invalid(
                f"основание длиннее {MAX_REASON_LEN} символов"
            )

        value_text = (value or "").strip()
        if not value_text:
            return None, self._invalid("не указано значение задания")

        name_text: str | None = None
        if kind_enum == AssignmentKind.OBJECT_TYPE:
            if value_text not in _OBJECT_TYPES:
                return None, self._invalid(
                    "тип объекта может быть только "
                    + ", ".join(sorted(_OBJECT_TYPES))
                    + " (перечень СОД)"
                )
            if name is not None and name.strip():
                return None, self._invalid(
                    "для задания типа объекта наименование не задаётся"
                )
        else:
            if len(value_text) > MAX_SECTION_CODE_LEN:
                return None, self._invalid(
                    f"код раздела длиннее {MAX_SECTION_CODE_LEN} символов"
                )
            if not SECTION_CODE_RE.match(value_text):
                return None, self._invalid(
                    "код раздела: только буквы, цифры, «_» и «-»"
                )
            name_text = " ".join((name or "").split())
            if not name_text:
                return None, self._invalid(
                    "для раздела нужно наименование по нормативу"
                )
            if len(name_text) > MAX_NAME_LEN:
                return None, self._invalid(
                    f"наименование длиннее {MAX_NAME_LEN} символов"
                )

        # `initiator_label` — отображаемое имя (§3.7), никогда не UUID.
        label = " ".join((initiator_label or "").split())
        if not label:
            return None, self._invalid(
                "не удалось определить автора задания — обновите страницу и "
                "войдите снова"
            )
        if len(label) > MAX_LABEL_LEN:
            return None, self._invalid(
                f"имя автора длиннее {MAX_LABEL_LEN} символов"
            )

        return (
            AssignmentDecision(
                project_code=code,
                kind=kind_enum,
                value=value_text,
                reason=reason_text,
                initiator_label=label,
                name=name_text,
            ),
            None,
        )

    @staticmethod
    def _invalid(
        why: str, outcome: AssignmentOutcome = AssignmentOutcome.INVALID
    ) -> AssignmentResult:
        message = HUMAN_MESSAGES[outcome]
        if why:
            message = f"{message} Причина: {why}."
        return AssignmentResult(
            outcome=outcome,
            external_id="",
            message=message,
            sent=False,
        )

    def _assigned_at_iso(self) -> str:
        """Момент решения в ГИП: ISO-8601 UTC с `Z` (§2 «Время и числа»)."""
        moment = self._now()
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=UTC)
        return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
