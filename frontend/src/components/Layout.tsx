import { Link, Outlet, useLocation, useNavigate } from "react-router-dom"
import { Building2 } from "lucide-react"
import { Button } from "@/components/ui/button"
import { AUTH_LABELS, getRoleLabel } from "@/api/authDictionary"
import { useAuth } from "@/auth/AuthContext"

export function Layout() {
  const location = useLocation()
  const navigate = useNavigate()
  const { user, isAdmin, logout } = useAuth()

  const navItems = [
    { to: "/", label: "Проекты" },
    ...(isAdmin ? [{ to: "/admin/llm", label: AUTH_LABELS.adminLink }] : []),
  ]

  const handleLogout = async () => {
    await logout()
    navigate("/login", { replace: true })
  }

  return (
    <div className="min-h-screen bg-background">
      <header className="border-b">
        <div className="container mx-auto flex h-14 items-center gap-6 px-4">
          <Link to="/" className="flex items-center gap-2 font-semibold">
            <Building2 className="h-5 w-5" />
            <span>ГИП-Ассистент</span>
          </Link>
          <nav className="flex items-center gap-4 text-sm">
            {navItems.map((item) => {
              const isActive =
                item.to === "/"
                  ? location.pathname === "/"
                  : location.pathname.startsWith(item.to)
              return (
                <Link
                  key={item.to}
                  to={item.to}
                  className={
                    isActive
                      ? "text-foreground font-medium"
                      : "text-muted-foreground hover:text-foreground transition-colors"
                  }
                >
                  {item.label}
                </Link>
              )
            })}
          </nav>
          <div className="ml-auto flex items-center gap-3 text-sm">
            {user && (
              <span className="text-muted-foreground">
                <span className="text-foreground">{user.name}</span>
                {" · "}
                {getRoleLabel(user.role)}
              </span>
            )}
            <Button variant="outline" size="sm" onClick={handleLogout}>
              {AUTH_LABELS.logout}
            </Button>
          </div>
        </div>
      </header>
      <main className="container mx-auto px-4 py-6">
        <Outlet />
      </main>
    </div>
  )
}
