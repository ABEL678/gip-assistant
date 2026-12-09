import axios from "axios"

/**
 * Словарь ролей и подписей auth-контура (план 6.1 §6.4).
 *
 * Термины ролей — по словарю комплекса (DOMAIN.md), не выдумывать:
 * GIP → ГИП, DESIGNER → Проектировщик, OBSERVER → Наблюдатель.
 */

export type UserRoleCode = "GIP" | "DESIGNER" | "OBSERVER"

export const ROLE_LABELS: Record<UserRoleCode, string> = {
  GIP: "ГИП",
  DESIGNER: "Проектировщик",
  OBSERVER: "Наблюдатель",
}

/** Человеческая подпись роли; неизвестный код возвращается как есть. */
export function getRoleLabel(role: string | null | undefined): string {
  if (!role) return ""
  return ROLE_LABELS[role as UserRoleCode] ?? role
}

export const AUTH_LABELS = {
  loginTitle: "Вход",
  registerTitle: "Регистрация",
  loginTab: "Вход",
  registerTab: "Регистрация",
  name: "Имя",
  email: "Email",
  password: "Пароль",
  loginButton: "Войти",
  registerButton: "Создать аккаунт",
  logout: "Выйти",
  sessionCheck: "Проверка сессии…",
  adminLink: "Админка LLM",
  authRequired: "Требуется авторизация",
  adminRequired: "Нет доступа: раздел доступен только администратору",
  passwordMinLength: "Пароль должен быть не короче 8 символов",
} as const

export const AUTH_ERRORS = {
  invalidCredentials: "Неверный email или пароль",
  emailTaken: "Пользователь с таким email уже зарегистрирован",
  validation: "Проверьте правильность заполнения полей",
  network: "Сервер недоступен. Повторите попытку позже",
  forbidden: "Нет доступа",
  unknown: "Не удалось выполнить запрос",
} as const

/** Сообщение валидации FastAPI: `detail` — строка или список ошибок полей. */
function extractDetail(detail: unknown): string | null {
  if (typeof detail === "string" && detail.trim()) return detail
  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) =>
        item && typeof item === "object" && "msg" in item
          ? String((item as { msg: unknown }).msg)
          : null,
      )
      .filter((msg): msg is string => Boolean(msg))
    return messages.length > 0 ? messages.join("; ") : null
  }
  return null
}

/** Человеческое сообщение по ошибке auth-запроса (401/409/422/сеть). */
export function resolveAuthError(error: unknown): string {
  if (!axios.isAxiosError(error)) return AUTH_ERRORS.unknown

  const status = error.response?.status
  if (status === 401) return AUTH_ERRORS.invalidCredentials
  if (status === 409) return AUTH_ERRORS.emailTaken
  if (status === 422) {
    return extractDetail(error.response?.data?.detail) ?? AUTH_ERRORS.validation
  }
  if (status === 403) return AUTH_ERRORS.forbidden
  if (!error.response) return AUTH_ERRORS.network

  return (
    extractDetail(error.response.data?.detail) ??
    extractDetail(error.response.data?.message) ??
    AUTH_ERRORS.unknown
  )
}
