import { apiClient } from "./client"

// ====== Типы ======

export interface AuthUser {
  id: string
  name: string
  email: string | null
  role: string
  is_admin: boolean
}

/**
 * Ответ login/refresh. `refresh_token` здесь нет намеренно: он уходит только
 * в httpOnly-cookie (`Set-Cookie`), JS его не видит.
 */
export interface AccessTokenRead {
  access_token: string
  token_type: string
  user: AuthUser
}

export interface RegisterPayload {
  name: string
  email: string
  password: string
}

// ====== API-клиент ======
//
// Токены здесь не сохраняются: сессией владеет AuthContext через
// `auth/session.ts` (access — в памяти, refresh — в httpOnly-cookie).

/** Регистрация. Возвращает созданного пользователя (201). */
export async function register(payload: RegisterPayload): Promise<AuthUser> {
  const { data } = await apiClient.post<AuthUser>("/auth/register", payload)
  return data
}

/** Вход по email и паролю: access в теле, refresh — в cookie. */
export async function login(email: string, password: string): Promise<AccessTokenRead> {
  const { data } = await apiClient.post<AccessTokenRead>("/auth/login", {
    email,
    password,
  })
  return data
}

/**
 * Обновление access по refresh-cookie. Тела нет, cookie уходит автоматически
 * (`withCredentials`). Refresh одноразовый (ротация на сервере), поэтому
 * вызывать только через single-flight `refreshSession()`.
 */
export async function refresh(): Promise<AccessTokenRead> {
  const { data } = await apiClient.post<AccessTokenRead>("/auth/refresh")
  return data
}

/** Logout: сервер гасит refresh-cookie и запись токена (204). */
export async function logout(): Promise<void> {
  await apiClient.post("/auth/logout")
}
