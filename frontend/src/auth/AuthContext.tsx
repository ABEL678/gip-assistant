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
  applyTokenRead,
  clearSessionStorage,
  getRefreshToken,
  refreshSession,
} from "@/auth/session"
import { queryClient } from "@/lib/queryClient"

/**
 * Глобальная сессия пользователя (план 6.1 §6.2).
 *
 * access — в памяти (session.ts), refresh — в localStorage.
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
  // Если refresh-токена нет — проверять нечего, формы не мигают.
  const [isBootstrapping, setIsBootstrapping] = useState(() =>
    Boolean(getRefreshToken()),
  )

  const login = useCallback(async (email: string, password: string) => {
    const data = await loginRequest(email, password)
    applyTokenRead(data)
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
    const refreshToken = getRefreshToken()
    // Локальную сессию чистим сразу, чтобы UI не зависел от сети.
    clearSessionStorage()
    setUser(null)
    queryClient.clear()

    if (!refreshToken) return
    try {
      await logoutRequest(refreshToken)
    } catch {
      // Сервер недоступен — локального выхода достаточно; токен истечёт по TTL.
    }
  }, [])

  // Bootstrap: восстановление сессии после F5 (refresh-токен ротируется).
  // single-flight в session.ts обязателен: StrictMode запускает эффект дважды.
  useEffect(() => {
    let cancelled = false

    // Нет refresh-токена — восстанавливать нечего; isBootstrapping уже false
    // (начальное состояние вычислено из наличия токена).
    if (!getRefreshToken()) return

    refreshSession()
      .then((data) => {
        if (cancelled) return
        applyTokenRead(data)
        setUser(data.user)
      })
      .catch(() => {
        if (cancelled) return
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
