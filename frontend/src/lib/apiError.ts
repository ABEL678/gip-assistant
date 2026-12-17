import axios from "axios"

/**
 * Единый разбор ошибки запроса (Спека §6.1, ТЗ §5.3–5.4).
 *
 * `detail` — человекочитаемый текст из тела ответа (или сетевая подсказка),
 * `fields` — ошибки полей из 422 `detail[]` (Pydantic), `status` — HTTP-код
 * (null для сети/неожиданной ошибки). `apiClient` не меняется.
 */
export interface ApiFieldError {
  field: string
  message: string
}

export interface ApiError {
  status: number | null
  detail: string | null
  fields: ApiFieldError[]
}

export const API_ERROR_MESSAGES = {
  network: "Сервер недоступен. Повторите попытку позже",
  forbidden: "Недостаточно прав для этой операции",
  notFound: "Объект не найден",
  validation: "Проверьте правильность заполнения полей",
  unknown: "Не удалось выполнить запрос",
} as const

interface PydanticIssue {
  loc?: unknown
  msg?: unknown
}

function isPydanticIssue(value: unknown): value is PydanticIssue {
  return Boolean(value) && typeof value === "object"
}

/** Имя поля из `loc` Pydantic: последний строковый сегмент (без `body`). */
function fieldFromLoc(loc: unknown): string {
  if (!Array.isArray(loc)) return ""
  const segments = loc.filter((segment): segment is string => typeof segment === "string")
  const field = segments[segments.length - 1]
  return field === "body" ? "" : (field ?? "")
}

function extractDetail(detail: unknown): string | null {
  if (typeof detail === "string" && detail.trim()) return detail
  if (Array.isArray(detail)) {
    const messages = detail
      .filter(isPydanticIssue)
      .map((issue) => (typeof issue.msg === "string" ? issue.msg : null))
      .filter((msg): msg is string => Boolean(msg))
    return messages.length > 0 ? messages.join("; ") : null
  }
  return null
}

function extractFields(detail: unknown): ApiFieldError[] {
  if (!Array.isArray(detail)) return []
  return detail
    .filter(isPydanticIssue)
    .map((issue) => ({
      field: fieldFromLoc(issue.loc),
      message: typeof issue.msg === "string" ? issue.msg : "",
    }))
    .filter((issue) => issue.field !== "" || issue.message !== "")
}

/**
 * Представление ошибки запроса для экрана/блока (ТЗ §5.3–5.4, Спека §10).
 *
 * 403 → «Нет доступа» (текст роли/операции — в диагностике), 404 → «Объект
 * не найден»; для 403/404 «Повторить» не предлагается. Остальное — заданный
 * экраном человеческий заголовок + кнопка повтора.
 */
export interface ApiErrorView {
  /** Человеческий заголовок состояния. */
  title: string
  /** Пояснение под заголовком (для 403 — текст роли/операции из `detail`). */
  hint?: string
  /** Техническая диагностика `Код N: detail` — для свёрнутого блока. */
  detail?: string
  /** Можно ли предлагать «Повторить» (для 403/404 — нет). */
  canRetry: boolean
  /** 404: экран предлагает выход на реестр проектов. */
  isNotFound: boolean
}

export function describeApiError(
  error: unknown,
  fallbackTitle: string,
): ApiErrorView {
  const apiErr = toApiError(error)
  const detail =
    [apiErr.status ? `Код ${apiErr.status}` : null, apiErr.detail]
      .filter(Boolean)
      .join(": ") || undefined

  if (apiErr.status === 403) {
    // ТЗ §5.4: блок «Нет доступа» с текстом роли/операции из detail — на виду,
    // а не только в свёрнутой диагностике.
    return {
      title: "Нет доступа",
      hint: apiErr.detail ?? undefined,
      detail: "Код 403",
      canRetry: false,
      isNotFound: false,
    }
  }
  if (apiErr.status === 404) {
    return {
      title: "Объект не найден",
      detail,
      canRetry: false,
      isNotFound: true,
    }
  }
  return { title: fallbackTitle, detail, canRetry: true, isNotFound: false }
}

export function toApiError(error: unknown): ApiError {
  if (!axios.isAxiosError(error)) {
    return { status: null, detail: null, fields: [] }
  }

  const status = error.response?.status ?? null
  if (status === null) {
    return { status: null, detail: API_ERROR_MESSAGES.network, fields: [] }
  }

  const data = error.response?.data as { detail?: unknown; message?: unknown } | undefined
  const detail =
    extractDetail(data?.detail) ??
    extractDetail(data?.message) ??
    (status === 403
      ? API_ERROR_MESSAGES.forbidden
      : status === 404
        ? API_ERROR_MESSAGES.notFound
        : null)

  return {
    status,
    detail,
    fields: status === 422 ? extractFields(data?.detail) : [],
  }
}
