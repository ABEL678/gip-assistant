/**
 * Безопасное представление ошибки запроса для консоли (G-F08 / P2-02).
 *
 * В лог попадают только технические поля: HTTP-метод, путь без query/fragment
 * (без схемы, хоста и userinfo), статус ответа и транспортный код ошибки
 * (`ERR_NETWORK`, `ERR_BAD_RESPONSE`, ...). Тело ответа, заголовки, токены,
 * конфиг запроса, `message`/`stack` ошибки и сам исходный объект ошибки
 * в лог не попадают.
 *
 * Модуль намеренно не зависит от axios/DOM: его импортирует `api/client.ts`
 * и проверяет unit-тест через `node --test`.
 */

export interface SafeErrorLogFields {
  /** HTTP-метод из стандартного набора или null. */
  method: string | null
  /** Только путь URL (нормализованный, без query/fragment/origin) или null. */
  path: string | null
  /** HTTP-статус ответа (100–599) или null, если ответа не было. */
  status: number | null
  /** Транспортный код ошибки (Axios/Node) или null, если он небезопасен. */
  code: string | null
}

const HTTP_METHODS: ReadonlySet<string> = new Set([
  "GET",
  "HEAD",
  "POST",
  "PUT",
  "PATCH",
  "DELETE",
  "OPTIONS",
])

const MAX_PATH_LENGTH = 300
const SAFE_CODE_PATTERN = /^[A-Z][A-Z0-9_]{0,63}$/
// База нужна только для разбора относительных URL; в результат не попадает.
const URL_PARSE_BASE = "http://redacted.invalid"

function asRecord(value: unknown): Record<string, unknown> | null {
  return typeof value === "object" && value !== null
    ? (value as Record<string, unknown>)
    : null
}

function truncatePath(path: string): string {
  return path.length > MAX_PATH_LENGTH ? `${path.slice(0, MAX_PATH_LENGTH)}…` : path
}

/** Убирает ASCII-управляющие символы (включая CR/LF/TAB) из fallback-пути. */
function stripControlChars(value: string): string {
  let result = ""
  for (let index = 0; index < value.length; index += 1) {
    const code = value.charCodeAt(index)
    if (code > 0x1f && code !== 0x7f) result += value[index]
  }
  return result
}

/**
 * Оставляет от URL только путь. Схема, хост, userinfo, query и fragment
 * отбрасываются; управляющие символы не попадают в результат.
 */
export function sanitizeUrlForLog(url: unknown): string | null {
  if (typeof url !== "string") return null
  const raw = url.trim()
  if (!raw) return null

  try {
    const parsed = new URL(raw, URL_PARSE_BASE)
    return truncatePath(parsed.pathname || "/")
  } catch {
    // Битый/экзотический URL: режем query/fragment, схему с authority и
    // управляющие символы вручную.
    let path = raw.split(/[?#]/, 1)[0]
    path = path.replace(/^[a-zA-Z][a-zA-Z0-9+.-]*:\/\/[^/]*/, "")
    path = path.replace(/^\/\/[^/]*/, "")
    path = stripControlChars(path)
    if (!path) return null
    return truncatePath(path.startsWith("/") ? path : `/${path}`)
  }
}

/**
 * Извлекает из ошибки только разрешённые к логированию поля.
 * Любое поле, не прошедшее проверку формата, заменяется на null.
 */
export function safeErrorLogFields(error: unknown): SafeErrorLogFields {
  const record = asRecord(error)
  const config = asRecord(record?.config)
  const response = asRecord(record?.response)

  const rawMethod =
    typeof config?.method === "string" ? config.method.toUpperCase() : null
  const method = rawMethod && HTTP_METHODS.has(rawMethod) ? rawMethod : null

  const path = sanitizeUrlForLog(config?.url)

  const rawStatus = response?.status
  const status =
    typeof rawStatus === "number" &&
    Number.isInteger(rawStatus) &&
    rawStatus >= 100 &&
    rawStatus <= 599
      ? rawStatus
      : null

  const rawCode = record?.code
  const code =
    typeof rawCode === "string" && SAFE_CODE_PATTERN.test(rawCode) ? rawCode : null

  return { method, path, status, code }
}

/**
 * Строка для `console.error`: `"GET /projects/42 status=404 code=ERR_BAD_REQUEST"`.
 * Отсутствующее поле печатается как `-`. Никакие другие данные ошибки
 * (body, headers, message, stack, config) не сериализуются.
 */
export function formatErrorForLog(error: unknown): string {
  const { method, path, status, code } = safeErrorLogFields(error)
  return `${method ?? "-"} ${path ?? "-"} status=${status ?? "-"} code=${code ?? "-"}`
}
