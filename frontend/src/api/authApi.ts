import { apiClient } from "./client"

// ====== Типы ======

export interface AuthUser {
  id: string
  name: string
  email: string | null
  role: string
  is_admin: boolean
}

export interface TokenRead {
  access_token: string
  refresh_token: string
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
// `auth/session.ts` (access — в памяти, refresh — в localStorage).

/** Регистрация. Возвращает созданного пользователя (201). */
export async function register(payload: RegisterPayload): Promise<AuthUser> {
  const { data } = await apiClient.post<AuthUser>("/auth/register", payload)
  return data
}

/** Вход по email и паролю. */
export async function login(email: string, password: string): Promise<TokenRead> {
  const { data } = await apiClient.post<TokenRead>("/auth/login", {
    email,
    password,
  })
  return data
}

/**
 * Обновление пары токенов. Refresh одноразовый (ротация на сервере),
 * поэтому вызывать только через single-flight `refreshSession()`.
 */
export async function refresh(refreshToken: string): Promise<TokenRead> {
  const { data } = await apiClient.post<TokenRead>("/auth/refresh", {
    refresh_token: refreshToken,
  })
  return data
}

/** Logout с ревокацией refresh-токена (204). */
export async function logout(refreshToken: string): Promise<void> {
  await apiClient.post("/auth/logout", { refresh_token: refreshToken })
}
