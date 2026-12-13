import { useState, type FormEvent } from "react"
import { Navigate, Link, useLocation, useNavigate } from "react-router-dom"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { AUTH_ERRORS, AUTH_LABELS, resolveAuthError } from "@/api/authDictionary"
import { useAuth } from "@/auth/AuthContext"

type Mode = "login" | "register"

interface LoginLocationState {
  from?: string
}

/**
 * Единая страница входа и регистрации (план 6.1 §6.4).
 * После входа/регистрации — переход на `from ?? "/"`.
 */
export function LoginPage() {
  const { login, register, isAuthenticated, isBootstrapping } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const from = (location.state as LoginLocationState | null)?.from ?? "/"

  const [mode, setMode] = useState<Mode>("login")
  const [name, setName] = useState("")
  const [email, setEmail] = useState("")
  const [password, setPassword] = useState("")
  const [error, setError] = useState<string | null>(null)
  const [isPending, setIsPending] = useState(false)

  if (isBootstrapping) {
    return (
      <div className="flex min-h-screen items-center justify-center text-muted-foreground">
        {AUTH_LABELS.sessionCheck}
      </div>
    )
  }

  if (isAuthenticated) {
    return <Navigate to="/" replace />
  }

  const switchMode = (next: Mode) => {
    setMode(next)
    setError(null)
  }

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault()
    setError(null)

    const trimmedEmail = email.trim()
    const trimmedName = name.trim()

    if (!trimmedEmail || !password) {
      setError(AUTH_ERRORS.validation)
      return
    }
    if (mode === "register" && !trimmedName) {
      setError(AUTH_ERRORS.validation)
      return
    }
    if (mode === "register" && password.length < 8) {
      setError(AUTH_LABELS.passwordMinLength)
      return
    }

    setIsPending(true)
    try {
      if (mode === "register") {
        await register(trimmedName, trimmedEmail, password)
      } else {
        await login(trimmedEmail, password)
      }
      navigate(from, { replace: true })
    } catch (err) {
      setError(resolveAuthError(err))
    } finally {
      setIsPending(false)
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-background px-4 py-12">
      <Card className="w-full max-w-sm">
        <CardHeader>
          <CardTitle className="text-xl">ГИП-Ассистент</CardTitle>
          <CardDescription>
            {mode === "login"
              ? AUTH_LABELS.authRequired
              : "Создайте аккаунт для работы с проектами"}
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid grid-cols-2 gap-2">
            <Button
              type="button"
              variant={mode === "login" ? "default" : "outline"}
              size="sm"
              onClick={() => switchMode("login")}
            >
              {AUTH_LABELS.loginTab}
            </Button>
            <Button
              type="button"
              variant={mode === "register" ? "default" : "outline"}
              size="sm"
              onClick={() => switchMode("register")}
            >
              {AUTH_LABELS.registerTab}
            </Button>
          </div>

          <form className="space-y-4" onSubmit={handleSubmit} noValidate>
            {mode === "register" && (
              <div className="space-y-1.5">
                <Label htmlFor="auth-name">{AUTH_LABELS.name}</Label>
                <Input
                  id="auth-name"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Иван Иванов"
                  autoComplete="name"
                />
              </div>
            )}

            <div className="space-y-1.5">
              <Label htmlFor="auth-email">{AUTH_LABELS.email}</Label>
              <Input
                id="auth-email"
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="user@example.com"
                autoComplete="username"
                required
              />
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="auth-password">{AUTH_LABELS.password}</Label>
              <Input
                id="auth-password"
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder={mode === "register" ? "не короче 8 символов" : ""}
                autoComplete={
                  mode === "register" ? "new-password" : "current-password"
                }
                required
              />
            </div>

            {error && (
              <Alert variant="destructive">
                <AlertDescription>{error}</AlertDescription>
              </Alert>
            )}

            <Button type="submit" className="w-full" disabled={isPending}>
              {isPending
                ? "Отправка..."
                : mode === "login"
                  ? AUTH_LABELS.loginButton
                  : AUTH_LABELS.registerButton}
            </Button>

            {/* Код из письма вводят тут: ссылки с токеном в письме больше нет. */}
            <p className="text-center text-sm text-muted-foreground">
              <Link to="/verify-email" className="underline">
                {AUTH_LABELS.verifyLink}
              </Link>
            </p>
          </form>
        </CardContent>
      </Card>
    </div>
  )
}
