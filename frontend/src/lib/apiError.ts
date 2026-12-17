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
