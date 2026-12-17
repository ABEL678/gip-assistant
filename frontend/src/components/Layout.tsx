import { Link, Outlet, useLocation, useNavigate } from "react-router-dom"
import { Building2 } from "lucide-react"
import { AUTH_LABELS, getRoleLabel } from "@/api/authDictionary"
import { useAuth } from "@/auth/AuthContext"
import { ProjectSectionNav } from "@/components/ProjectSectionNav"

export function Layout() {
  const location = useLocation()
  const navigate = useNavigate()
  const { user, isAdmin, logout } = useAuth()

  const navItems = [
    { to: "/", label: "Проекты" },
    ...(isAdmin ? [{ to: "/admin/llm", label: AUTH_LABELS.adminLink }] : []),
  ]

  const isNavActive = (to: string) => {
    if (to === "/") {
      return (
        location.pathname === "/" ||
        location.pathname === "/projects" ||
        location.pathname.startsWith("/projects/")
      )
    }
    return (
      location.pathname === to || location.pathname.startsWith(`${to}/`)
    )
  }

  const handleLogout = async () => {
    await logout()
    navigate("/login", { replace: true })
  }

  return (
    <div className="min-h-screen bg-background">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-[100] focus:rounded-md focus:bg-primary focus:px-3 focus:py-2 focus:text-body focus:font-medium focus:text-primary-foreground focus:outline-none focus-visible:shadow-ring"
      >
        Перейти к содержимому
      </a>

      <header
        className="sticky top-0 z-50 h-row-comfort border-b border-[color:var(--c-border-header)] bg-header text-[color:var(--c-text-on-dark)] [--focus-ring:0_0_0_2px_var(--c-bg-header),0_0_0_4px_var(--c-accent-on-header)]"
      >
        <div className="container mx-auto flex h-full items-center gap-4 px-4 sm:gap-6">
          <Link
            to="/"
            className="flex shrink-0 items-center gap-2 rounded-md px-1 py-1 text-body font-semibold text-[color:var(--c-text-on-dark)] transition-colors hover:bg-[var(--c-bg-header-hover)] focus-visible:outline-none focus-visible:shadow-ring"
          >
            <Building2 className="h-5 w-5" aria-hidden="true" />
            <span>ГИП-Ассистент</span>
          </Link>

          <nav
            aria-label="Основная навигация"
            className="flex items-center gap-1 text-body"
          >
            {navItems.map((item) => {
              const isActive = isNavActive(item.to)
              return (
                <Link
                  key={item.to}
                  to={item.to}
                  aria-current={isActive ? "page" : undefined}
                  className={
                    isActive
                      ? "inline-flex h-8 items-center rounded-md bg-[var(--c-bg-header-hover)] px-2.5 font-medium text-[color:var(--c-text-on-dark)] focus-visible:outline-none focus-visible:shadow-ring"
                      : "inline-flex h-8 items-center rounded-md px-2.5 text-[color:var(--c-text-on-dark-muted)] transition-colors hover:bg-[var(--c-bg-header-hover)] hover:text-[color:var(--c-text-on-dark)] focus-visible:outline-none focus-visible:shadow-ring"
                  }
                >
                  {item.label}
                </Link>
              )
            })}
          </nav>

          <div className="ml-auto flex min-w-0 items-center gap-2 text-second sm:gap-3">
            {user && (
              <span className="flex min-w-0 items-center gap-1 text-[color:var(--c-text-on-dark-muted)]">
                <span className="hidden truncate text-[color:var(--c-text-on-dark)] sm:inline">
                  {user.name}
                </span>
                <span aria-hidden="true" className="hidden sm:inline">
                  ·
                </span>
                <span className="min-w-0 truncate">
                  {getRoleLabel(user.role)}
                </span>
              </span>
            )}
            <button
              type="button"
              onClick={handleLogout}
              className="inline-flex h-8 shrink-0 items-center rounded-md px-2.5 text-body font-medium text-[color:var(--c-text-on-dark)] transition-colors hover:bg-[var(--c-bg-header-hover)] focus-visible:outline-none focus-visible:shadow-ring"
            >
              {AUTH_LABELS.logout}
            </button>
          </div>
        </div>
      </header>

      <ProjectSectionNav />

      <main
        id="main-content"
        tabIndex={-1}
        className="container mx-auto px-4 py-6 outline-none"
      >
        <Outlet />
      </main>

      <div aria-live="polite" aria-atomic="true" className="sr-only" />
    </div>
  )
}
