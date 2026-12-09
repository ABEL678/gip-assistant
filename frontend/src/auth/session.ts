import axios from "axios"
import { type TokenRead } from "@/api/authApi"

/**
 * Хранение сессии (план 6.1 §6.2–6.3).
 *
 * - access-токен живёт только в памяти модуля (не в localStorage);
 * - refresh-токен — в localStorage `gip_refresh_token`;
 * - старый ключ `gip_token` удаляется при старте (миграция клиента);
 * - `refreshSession()` — single-flight: один запрос на все параллельные 401
 *   и на StrictMode-двойной bootstrap.
 */

export const REFRESH_STORAGE_KEY = "gip_refresh_token"
export const LEGACY_TOKEN_STORAGE_KEY = "gip_token"

let accessToken: string | null = null

// Миграция клиента: старый access-токен из localStorage больше не используется.
if (typeof localStorage !== "undefined") {
  localStorage.removeItem(LEGACY_TOKEN_STORAGE_KEY)
}

export function getAccessToken(): string | null {
  return accessToken
}

export function setAccessToken(token: string | null): void {
  accessToken = token
}

export function getRefreshToken(): string | null {
  return localStorage.getItem(REFRESH_STORAGE_KEY)
}

export function setRefreshToken(token: string | null): void {
  if (token) {
    localStorage.setItem(REFRESH_STORAGE_KEY, token)
  } else {
    localStorage.removeItem(REFRESH_STORAGE_KEY)
  }
}

/** Полная локальная очистка сессии (access + refresh + legacy-ключ). */
export function clearSessionStorage(): void {
  accessToken = null
  localStorage.removeItem(REFRESH_STORAGE_KEY)
  localStorage.removeItem(LEGACY_TOKEN_STORAGE_KEY)
}

/** Сохранить сессию из ответа login/refresh/register. */
export function applyTokenRead(data: TokenRead): void {
  accessToken = data.access_token
  // Ответ без refresh_token не должен стирать уже сохранённый.
  if (data.refresh_token) {
    setRefreshToken(data.refresh_token)
  }
}

// Отдельный «голый» axios без интерсепторов client.ts — иначе цикл
// refresh → 401 → refresh. baseURL тот же: "/api".
const refreshClient = axios.create({
  baseURL: "/api",
  timeout: 30000,
})

let refreshPromise: Promise<TokenRead> | null = null

/**
 * Обновить access по refresh-токену (single-flight).
 * Промис общий для всех вызывающих; сбрасывается после завершения.
 */
export function refreshSession(): Promise<TokenRead> {
  if (refreshPromise) return refreshPromise

  const refreshToken = getRefreshToken()
  if (!refreshToken) {
    return Promise.reject(new Error("Нет refresh-токена: сессия отсутствует"))
  }

  refreshPromise = refreshClient
    .post<TokenRead>("/auth/refresh", { refresh_token: refreshToken })
    .then(({ data }) => {
      applyTokenRead(data)
      return data
    })
    .finally(() => {
      refreshPromise = null
    })

  return refreshPromise
}
