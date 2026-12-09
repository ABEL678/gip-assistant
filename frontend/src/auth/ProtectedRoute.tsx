import { Navigate, Outlet, useLocation } from "react-router-dom"
import { AUTH_LABELS } from "@/api/authDictionary"
import { useAuth } from "@/auth/AuthContext"

/**
 * Guard защищённых маршрутов (план 6.1 §6.2).
 *
 * Пока bootstrap не завершён — «Проверка сессии…», без редиректа:
 * иначе F5 даёт ложный уход на /login до ответа refresh.
 */
export function ProtectedRoute() {
  const { isAuthenticated, isBootstrapping } = useAuth()
  const location = useLocation()

  if (isBootstrapping) {
    return (
      <div className="flex min-h-screen items-center justify-center text-muted-foreground">
        {AUTH_LABELS.sessionCheck}
      </div>
    )
  }

  if (!isAuthenticated) {
    return (
      <Navigate
        to="/login"
        replace
        state={{ from: `${location.pathname}${location.search}` }}
      />
    )
  }

  return <Outlet />
}
