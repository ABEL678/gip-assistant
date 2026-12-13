import axios from "axios"
import { type AccessTokenRead } from "@/api/authApi"

/**
 * Хранение сессии (задача «Refresh в httpOnly-cookie»).
 *
 * - access-токен живёт только в памяти модуля (не в localStorage);
 * - refresh-токен JS не видит вообще: он в httpOnly-cookie, поэтому запросы
 *   идут с `withCredentials: true`, а «есть ли сессия» из JS определить
 *   нельзя — при загрузке страницы делается один пробный refresh;
 * - старые ключи `gip_refresh_token` / `gip_token` вычищаются при старте:
 *   после обновления клиента в localStorage остаётся мёртвый токен;
 * - `refreshSession()` — single-flight: один запрос на все параллельные 401
 *   и на StrictMode-двойной bootstrap.
 */

export const LEGACY_REFRESH_STORAGE_KEY = "gip_refresh_token"
export const LEGACY_TOKEN_STORAGE_KEY = "gip_token"

let accessToken: string | null = null

// Миграция клиента: refresh больше не хранится в JS-доступном месте.
if (typeof localStorage !== "undefined") {
  localStorage.removeItem(LEGACY_REFRESH_STORAGE_KEY)
  localStorage.removeItem(LEGACY_TOKEN_STORAGE_KEY)
}

export function getAccessToken(): string | null {
  return accessToken
}

export function setAccessToken(token: string | null): void {
  accessToken = token
}

/** Полная локальная очистка сессии (access в памяти + старые ключи). */
export function clearSessionStorage(): void {
  accessToken = null
  if (typeof localStorage === "undefined") return
  localStorage.removeItem(LEGACY_REFRESH_STORAGE_KEY)
  localStorage.removeItem(LEGACY_TOKEN_STORAGE_KEY)
}

/** Применить ответ login/refresh: access остаётся в памяти. */
export function applyAccessToken(data: AccessTokenRead): void {
  accessToken = data.access_token
}

// Отдельный «голый» axios без интерсепторов client.ts — иначе цикл
// refresh → 401 → refresh. baseURL тот же: "/api".
// `withCredentials` обязателен: без него браузер не отправит refresh-cookie.
const refreshClient = axios.create({
  baseURL: "/api",
  timeout: 30000,
  withCredentials: true,
})

let refreshPromise: Promise<AccessTokenRead> | null = null

/**
 * Обновить access по refresh-cookie (single-flight).
 * Промис общий для всех вызывающих; сбрасывается после завершения.
 * Cookie браузер подставляет сам — тела у запроса нет.
 */
export function refreshSession(): Promise<AccessTokenRead> {
  if (refreshPromise) return refreshPromise

  refreshPromise = refreshClient
    .post<AccessTokenRead>("/auth/refresh")
    .then(({ data }) => {
      applyAccessToken(data)
      return data
    })
    .finally(() => {
      refreshPromise = null
    })

  return refreshPromise
}
