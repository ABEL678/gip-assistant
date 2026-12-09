import { Navigate, Outlet } from "react-router-dom"
import { useAuth } from "@/auth/AuthContext"

/**
 * Guard админских маршрутов (план 6.1 §6.2): только `is_admin`.
 * 403 не редиректит на /login — просто возвращаем на главную.
 */
export function AdminRoute() {
  const { isAdmin } = useAuth()

  if (!isAdmin) {
    return <Navigate to="/" replace />
  }

  return <Outlet />
}
