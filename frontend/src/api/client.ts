import axios from "axios"

/** Ключ токена в localStorage (каркас Auth, веха 6). */
export const TOKEN_STORAGE_KEY = "gip_token"

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_STORAGE_KEY)
}

export function setStoredToken(token: string): void {
  localStorage.setItem(TOKEN_STORAGE_KEY, token)
}

export function clearStoredToken(): void {
  localStorage.removeItem(TOKEN_STORAGE_KEY)
}

export const apiClient = axios.create({
  baseURL: "/api",
  timeout: 30000,
  // ⚠️ НЕ задаём Content-Type здесь!
  // Axios сам подставит:
  //   - application/json для обычных объектов
  //   - multipart/form-data с boundary для FormData
})

// Request: Bearer-токен из localStorage, если он есть.
apiClient.interceptors.request.use((config) => {
  const token = getStoredToken()
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

// Response: лог ошибок + сброс протухшего токена на 401.
apiClient.interceptors.response.use(
  (response) => response,
  (error) => {
    console.error(
      "[API Error]",
      error.config?.method?.toUpperCase(),
      error.config?.url,
      error.response?.status,
      error.response?.data,
      error.message,
    )

    if (error.response?.status === 401) {
      clearStoredToken()
    }

    return Promise.reject(error)
  },
)
