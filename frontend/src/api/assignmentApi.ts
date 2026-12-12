/**
 * Задание сверху ГИП → СОД (пакет Г11, контракт спайна ред. 2.5 §3.7).
 *
 * Единственный **исходящий** поток, в котором ГИП меняет данные проекта,
 * являющиеся правдой СОД: разовое задание пустого типа объекта либо раздела/
 * марки вне набора. Это исключение (§1.4), а не поток: один вызов — один
 * объект, обязательно основание.
 *
 * Разбор ответа важен не меньше отправки:
 * - `applied` / `duplicate` — успех (повтор новой записи не создаёт);
 * - `value_already_set` — в СОД уже другое значение: **расхождение**, которое
 *   разбирает человек, а не сбой сети;
 * - `idempotency_conflict` — это задание уже отправлялось, ответ не дошёл:
 *   тоже 409, но **другой** смысл (сверить состав проекта, а не «разбирать
 *   расхождение значений»);
 * - `forbidden` — у токена спайна нет scope `project:assign`;
 * - `not_found` — проекта нет в СОД;
 * - `reason_required` / `rejected` — причина отказа (текст от СОД).
 *
 * Отказы приходят HTTP-кодом (409/422/403/404/5xx) с телом того же вида, что
 * и успех, поэтому `send` возвращает **один** тип для обоих случаев: UI не
 * разбирает axios-ошибки и не показывает «ошибка запроса» вместо причины.
 */
import { apiClient } from "./client"

export type AssignmentKind = "object_type" | "section"

export type AssignmentOutcome =
  | "applied"
  | "duplicate"
  | "value_already_set"
  | "idempotency_conflict"
  | "reason_required"
  | "rejected"
  | "forbidden"
  | "unauthorized"
  | "not_found"
  | "unavailable"
  | "unexpected_response"
  | "skipped"
  | "invalid_assignment"

export interface AssignmentRequest {
  kind: AssignmentKind
  value: string
  name?: string | null
  reason: string
}

export interface AssignmentResult {
  outcome: AssignmentOutcome
  ok: boolean
  message: string
  external_id: string
  http_status: number | null
  applied_value: string | null
  payload_version: string | null
  /** `false` — запрос не уходил в СОД (повтор уже применённого/отказ формы). */
  sent: boolean
}

/** Подписи исходов: короткая строка для бейджа рядом с сообщением. */
export const ASSIGNMENT_OUTCOME_LABELS: Record<AssignmentOutcome, string> = {
  applied: "Применено в СОД",
  duplicate: "Уже задано",
  value_already_set: "Расхождение с СОД",
  idempotency_conflict: "Версия уже приходила",
  reason_required: "Нужно основание",
  rejected: "Отклонено СОД",
  forbidden: "Нет права",
  unauthorized: "Токен не принят",
  not_found: "Проект не найден",
  unavailable: "СОД недоступен",
  unexpected_response: "Непонятный ответ",
  skipped: "Не отправлено",
  invalid_assignment: "Проверьте форму",
}

/** Тон исхода: успех — зелёный, расхождение — предупреждение, отказ — красный. */
export type AssignmentTone = "success" | "warning" | "danger" | "muted"

export const ASSIGNMENT_OUTCOME_TONE: Record<AssignmentOutcome, AssignmentTone> = {
  applied: "success",
  duplicate: "muted",
  value_already_set: "warning",
  idempotency_conflict: "warning",
  reason_required: "danger",
  rejected: "danger",
  forbidden: "danger",
  unauthorized: "danger",
  not_found: "danger",
  unavailable: "danger",
  unexpected_response: "warning",
  skipped: "muted",
  invalid_assignment: "danger",
}

/**
 * Тип объекта проекта — перечень СОД (§3.7: `OBJECT_TYPE_CHOICES`).
 * Свой перечень ГИП не выдумывает: значения приходят из контракта.
 */
export const OBJECT_TYPE_OPTIONS: { value: string; label: string }[] = [
  { value: "residential", label: "Жилое" },
  { value: "public", label: "Общественное" },
  { value: "industrial", label: "Производственное" },
  { value: "linear", label: "Линейный объект" },
]

function asAssignmentResult(data: unknown): AssignmentResult | null {
  if (typeof data !== "object" || data === null) return null
  const candidate = data as Partial<AssignmentResult>
  if (typeof candidate.outcome !== "string") return null
  if (typeof candidate.message !== "string") return null
  return {
    outcome: candidate.outcome as AssignmentOutcome,
    ok: candidate.ok === true,
    message: candidate.message,
    external_id: candidate.external_id ?? "",
    http_status: candidate.http_status ?? null,
    applied_value: candidate.applied_value ?? null,
    payload_version: candidate.payload_version ?? null,
    sent: candidate.sent === true,
  }
}

/** Текст для случая, когда тело ответа разобрать не удалось (сеть, прокси). */
export function describeAssignmentError(error: unknown): string {
  if (
    typeof error === "object" &&
    error !== null &&
    "response" in error &&
    typeof (error as { response?: unknown }).response === "object"
  ) {
    const response = (
      error as { response?: { status?: number } }
    ).response
    if (response?.status === 401) return "Требуется авторизация"
    if (response?.status === 403) return "Действие доступно только ГИПу"
    if (response?.status) {
      return `СОД не ответил понятным телом (HTTP ${response.status})`
    }
  }
  if (error instanceof Error && error.message) {
    return `Сбой связи с ГИП/СОД: ${error.message}`
  }
  return "Неизвестная ошибка запроса"
}

export const assignmentApi = {
  /**
   * Отправить одно задание в СОД.
   *
   * Отказ по факту (409/422/403/404/5xx) приходит как обычный результат с
   * `ok: false` и человеческим `message`: это ответ СОД, а не сбой клиента.
   */
  send: async (
    projectCode: string,
    body: AssignmentRequest,
  ): Promise<AssignmentResult> => {
    try {
      const response = await apiClient.post<AssignmentResult>(
        `/spine/projects/${encodeURIComponent(projectCode)}/assignments`,
        body,
      )
      const parsed = asAssignmentResult(response.data)
      if (parsed) return parsed
      return {
        outcome: "unexpected_response",
        ok: false,
        message:
          "ГИП ответил без понятного статуса задания — проверьте журнал вызовов спайна.",
        external_id: "",
        http_status: response.status,
        applied_value: null,
        payload_version: null,
        sent: true,
      }
    } catch (error) {
      const response = (
        error as { response?: { data?: unknown; status?: number } }
      ).response
      const parsed = asAssignmentResult(response?.data)
      if (parsed) return parsed
      return {
        outcome: "unavailable",
        ok: false,
        message: describeAssignmentError(error),
        external_id: "",
        http_status: response?.status ?? null,
        applied_value: null,
        payload_version: null,
        sent: false,
      }
    }
  },
}
