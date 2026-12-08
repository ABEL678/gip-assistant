import { apiClient, setStoredToken } from "./client"

// ====== Типы ======

export interface AuthUser {
  id: string
  name: string
  email: string | null
  role: string
}

export interface TokenRead {
  access_token: string
  token_type: string
  user: AuthUser
}

// ====== API-клиент ======

/**
 * Вход по email и паролю. Access-токен сохраняется в localStorage
 * (`gip_token`) — до появления полноценного UI логина (веха 6).
 */
export async function login(email: string, password: string): Promise<TokenRead> {
  const { data } = await apiClient.post<TokenRead>("/auth/login", {
    email,
    password,
  })
  setStoredToken(data.access_token)
  return data
}
