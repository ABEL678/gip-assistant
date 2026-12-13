import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react"
import {
  login as loginRequest,
  logout as logoutRequest,
  register as registerRequest,
  type AuthUser,
} from "@/api/authApi"
import {
  applyAccessToken,
  clearSessionStorage,
  refreshSession,
} from "@/auth/session"
import { queryClient } from "@/lib/queryClient"

/**
 * Глобальная сессия пользователя (план 6.1 §6.2).
 *
 * access — в памяти (session.ts), refresh — в httpOnly-cookie: из JS его
 * наличие не видно, поэтому при загрузке страницы делается один пробный
 * refresh (single-flight, он же гасит StrictMode-двойной эффект).
 * `queryClient.clear()` при login/logout: данные предыдущего пользователя
 * не должны оставаться в кэше TanStack Query.
 */

interface AuthContextValue {
  user: AuthUser | null
  isAuthenticated: boolean
  isAdmin: boolean
  isBootstrapping: boolean
  login: (email: string, password: string) => Promise<void>
  register: (name: string, email: string, password: string) => Promise<void>
  logout: () => Promise<void>
}

const AuthContext = createContext<AuthContextValue | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null)
  // Признак сессии живёт в httpOnly-cookie: пока не попробовали refresh,
  // неизвестно, восстановится сессия или нет — формы не мигают.
  const [isBootstrapping, setIsBootstrapping] = useState(true)

  const login = useCallback(async (email: string, password: string) => {
    const data = await loginRequest(email, password)
    applyAccessToken(data)
    queryClient.clear()
    setUser(data.user)
  }, [])

  const register = useCallback(
    async (name: string, email: string, password: string) => {
      await registerRequest({ name, email, password })
      // После регистрации — авто-login (план §6.4).
      await login(email, password)
    },
    [login],
  )

  const logout = useCallback(async () => {
    // Локальную сессию чистим сразу, чтобы UI не зависел от сети.
    clearSessionStorage()
    setUser(null)
    queryClient.clear()

    try {
      // Сервер гасит cookie и запись refresh — JS cookie не видит и не чистит.
      await logoutRequest()
    } catch {
      // Сервер недоступен — локального выхода достаточно; cookie истечёт по TTL.
    }
  }, [])

  // Bootstrap: восстановление сессии после F5 по refresh-cookie (ротация).
  // single-flight в session.ts обязателен: StrictMode запускает эффект дважды.
  useEffect(() => {
    let cancelled = false

    refreshSession()
      .then((data) => {
        if (cancelled) return
        applyAccessToken(data)
        setUser(data.user)
      })
      .catch(() => {
        if (cancelled) return
        // Cookie нет или она недействительна — обычное состояние «гость».
        clearSessionStorage()
        setUser(null)
      })
      .finally(() => {
        if (!cancelled) setIsBootstrapping(false)
      })

    return () => {
      cancelled = true
    }
  }, [])

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      isAuthenticated: Boolean(user),
      isAdmin: Boolean(user?.is_admin),
      isBootstrapping,
      login,
      register,
      logout,
    }),
    [user, isBootstrapping, login, register, logout],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext)
  if (!context) {
    throw new Error("useAuth must be used within AuthProvider")
  }
  return context
}
