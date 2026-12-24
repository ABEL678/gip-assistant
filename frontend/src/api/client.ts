import axios, { type InternalAxiosRequestConfig } from "axios"
import {
  clearSessionStorage,
  getAccessToken,
  refreshSession,
} from "@/auth/session"
import { formatErrorForLog } from "@/lib/errorLog"

/**
 * HTTP-клиент приложения (план 6.1 §6.3).
 *
 * - request: Bearer access-токен из памяти (не из localStorage);
 * - `withCredentials: true`: refresh-токен живёт в httpOnly-cookie, без этого
 *   флага браузер её не отправит и не сохранит;
 * - response 401: single-flight refresh и **один** повтор исходного запроса;
 *   если refresh не удался — очистка сессии и переход на /login.
 * - 403 не редиректит: страницы показывают «Нет доступа».
 */

const AUTH_ENDPOINTS = ["/auth/login", "/auth/register", "/auth/refresh", "/auth/logout"]

interface RetriableRequestConfig extends InternalAxiosRequestConfig {
  _retry?: boolean
}

function isAuthEndpoint(url: string | undefined): boolean {
  if (!url) return false
  const path = url.split("?")[0]
  return AUTH_ENDPOINTS.some((endpoint) => path.startsWith(endpoint))
}

let redirectingToLogin = false

/** Локальная очистка + переход на /login (если уже не там). */
function handleSessionExpired(): void {
  clearSessionStorage()
  if (redirectingToLogin) return
  if (window.location.pathname === "/login") return
  redirectingToLogin = true
  window.location.assign("/login")
}

export const apiClient = axios.create({
  baseURL: "/api",
  timeout: 30000,
  // Refresh-токен — httpOnly-cookie: без credentials браузер её не приложит.
  withCredentials: true,
  // ⚠️ НЕ задаём Content-Type здесь!
  // Axios сам подставит:
  //   - application/json для обычных объектов
  //   - multipart/form-data с boundary для FormData
})

// Request: Bearer access-токен из памяти, если он есть.
apiClient.interceptors.request.use((config) => {
  const token = getAccessToken()
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

// Response: лог ошибок, refresh + повтор на 401, иначе — выход на /login.
apiClient.interceptors.response.use(
  (response) => response,
  async (error) => {
    // G-F08 / P2-02: в консоль — только метод, путь без query/fragment,
    // статус и транспортный код. Тело ответа, заголовки/токены, конфиг
    // запроса и message ошибки (провайдер/LLM/ПД) не логируются.
    console.error("[API Error]", formatErrorForLog(error))

    const config = error.config as RetriableRequestConfig | undefined
    const status = error.response?.status

    if (status !== 401 || !config || isAuthEndpoint(config.url)) {
      return Promise.reject(error)
    }

    // Один повтор на запрос (`_retry`): рекурсии «401 → refresh → 401» нет.
    // Наличие refresh-токена из JS не проверить (httpOnly-cookie) — попытка
    // обновления делается всегда и один раз; не вышло — сессия истекла.
    if (!config._retry) {
      config._retry = true
      try {
        const data = await refreshSession()
        config.headers.Authorization = `Bearer ${data.access_token}`
        return await apiClient(config)
      } catch {
        // refresh не удался — сессия недействительна.
      }
    }

    handleSessionExpired()
    return Promise.reject(error)
  },
)
