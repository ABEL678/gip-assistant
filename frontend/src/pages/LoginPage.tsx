import { useRef, useState } from "react"
import { Navigate, Link, useLocation, useNavigate } from "react-router-dom"
import { useForm, useWatch } from "react-hook-form"
import { zodResolver } from "@hookform/resolvers/zod"
import { z } from "zod"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
} from "@/components/ui/card"
import {
  Form,
  FormControl,
  FormDescription,
  FormField,
  FormItem,
  FormLabel,
  FormMessage,
} from "@/components/ui/form"
import { Input } from "@/components/ui/input"
import { AUTH_ERRORS, AUTH_LABELS, resolveAuthError } from "@/api/authDictionary"
import { useAuth } from "@/auth/AuthContext"
import { toApiError } from "@/lib/apiError"

const AUTH_MODES = ["login", "register"] as const

type Mode = (typeof AUTH_MODES)[number]

interface LoginLocationState {
  from?: string
}

/** Поля, у которых возможны 422-ошибки Pydantic (имена совпадают с DTO). */
type AuthField = "name" | "email" | "password"

const AUTH_FIELDS: readonly AuthField[] = ["name", "email", "password"]

function isAuthField(field: string): field is AuthField {
  return (AUTH_FIELDS as readonly string[]).includes(field)
}

/**
 * Схема формы входа/регистрации: те же правила, что и в ручной проверке
 * (непустые email/пароль; для регистрации — имя и пароль не короче 8
 * символов, `authDictionary.ts`). Режим — поле формы, чтобы правила
 * пересчитывались без синхронизации значений эффектом.
 */
const authFormSchema = z
  .object({
    mode: z.enum(AUTH_MODES),
    name: z.string(),
    email: z.string(),
    password: z.string(),
  })
  .superRefine((values, ctx) => {
    if (!values.email.trim()) {
      ctx.addIssue({
        code: "custom",
        path: ["email"],
        message: AUTH_ERRORS.validation,
      })
    }
    if (!values.password) {
      ctx.addIssue({
        code: "custom",
        path: ["password"],
        message: AUTH_ERRORS.validation,
      })
    }
    if (values.mode !== "register") return
    if (!values.name.trim()) {
      ctx.addIssue({
        code: "custom",
        path: ["name"],
        message: AUTH_ERRORS.validation,
      })
    }
    if (values.password && values.password.length < 8) {
      ctx.addIssue({
        code: "custom",
        path: ["password"],
        message: AUTH_LABELS.passwordMinLength,
      })
    }
  })

type AuthFormValues = z.infer<typeof authFormSchema>

/**
 * Единая страница входа и регистрации (план 6.1 §6.4, ТЗ §6.1).
 * После входа/регистрации — переход на `from ?? "/"`.
 *
 * Форма — RHF+zod через `ui/form`: ошибки полей под полем (в т.ч. 422
 * `detail[]` Pydantic), ошибка запроса — баннером, двойной submit
 * заблокирован. Публичный экран — на токенах, светлая карточка по центру.
 */
export function LoginPage() {
  const { login, register, isAuthenticated, isBootstrapping } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const from = (location.state as LoginLocationState | null)?.from ?? "/"

  const [serverError, setServerError] = useState<string | null>(null)
  const submitLock = useRef(false)

  const form = useForm<AuthFormValues>({
    resolver: zodResolver(authFormSchema),
    defaultValues: { mode: "login", name: "", email: "", password: "" },
  })
  const mode = useWatch({ control: form.control, name: "mode" })
  const busy = form.formState.isSubmitting

  if (isBootstrapping) {
    return (
      <div
        role="status"
        aria-busy="true"
        className="flex min-h-screen items-center justify-center bg-background text-body text-muted-foreground"
      >
        {AUTH_LABELS.sessionCheck}
      </div>
    )
  }

  if (isAuthenticated) {
    return <Navigate to="/" replace />
  }

  const switchMode = (next: Mode) => {
    // Меняем только режим и сбрасываем ошибки — введённые данные сохраняются.
    form.setValue("mode", next)
    form.clearErrors()
    setServerError(null)
  }

  const handleSubmit = async (values: AuthFormValues) => {
    // RHF выставляет `formState.isSubmitting` до вызова onValid, поэтому
    // проверять его здесь нельзя — вход завершался бы молча. Повторную
    // отправку отсекает собственный ref-лок; кнопка дополнительно disabled.
    if (submitLock.current) return
    submitLock.current = true
    setServerError(null)

    try {
      if (values.mode === "register") {
        await register(values.name.trim(), values.email.trim(), values.password)
      } else {
        await login(values.email.trim(), values.password)
      }
      navigate(from, { replace: true })
    } catch (err) {
      // 422 `detail[]` — ошибки полей по имени (Спека §4.3, §6.1).
      for (const item of toApiError(err).fields) {
        if (isAuthField(item.field)) {
          form.setError(item.field, { type: "server", message: item.message })
        }
      }
      setServerError(resolveAuthError(err))
    } finally {
      submitLock.current = false
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-background px-4 py-12">
      <main className="w-full max-w-sm">
        <Card>
          <CardHeader>
            <h1 className="text-display">ГИП-Ассистент</h1>
            <CardDescription className="text-body">
              {mode === "login"
                ? AUTH_LABELS.authRequired
                : "Создайте аккаунт для работы с проектами"}
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div
              role="group"
              aria-label="Режим формы: вход или регистрация"
              className="grid grid-cols-2 gap-2"
            >
              <Button
                type="button"
                variant={mode === "login" ? "default" : "outline"}
                size="sm"
                aria-pressed={mode === "login"}
                onClick={() => switchMode("login")}
              >
                {AUTH_LABELS.loginTab}
              </Button>
              <Button
                type="button"
                variant={mode === "register" ? "default" : "outline"}
                size="sm"
                aria-pressed={mode === "register"}
                onClick={() => switchMode("register")}
              >
                {AUTH_LABELS.registerTab}
              </Button>
            </div>

            <Form {...form}>
              <form
                className="space-y-4"
                onSubmit={form.handleSubmit(handleSubmit)}
                noValidate
              >
                {mode === "register" ? (
                  <FormField
                    control={form.control}
                    name="name"
                    render={({ field }) => (
                      <FormItem>
                        <FormLabel>{AUTH_LABELS.name} (обязательно)</FormLabel>
                        <FormControl>
                          <Input
                            autoComplete="name"
                            placeholder="Иван Иванов"
                            {...field}
                          />
                        </FormControl>
                        <FormMessage />
                      </FormItem>
                    )}
                  />
                ) : null}

                <FormField
                  control={form.control}
                  name="email"
                  render={({ field }) => (
                    <FormItem>
                      <FormLabel>{AUTH_LABELS.email} (обязательно)</FormLabel>
                      <FormControl>
                        <Input
                          type="email"
                          autoComplete="username"
                          placeholder="user@example.com"
                          {...field}
                        />
                      </FormControl>
                      <FormMessage />
                    </FormItem>
                  )}
                />

                <FormField
                  control={form.control}
                  name="password"
                  render={({ field }) => (
                    <FormItem>
                      <FormLabel>
                        {AUTH_LABELS.password} (обязательно)
                      </FormLabel>
                      <FormControl>
                        <Input
                          type="password"
                          autoComplete={
                            mode === "register"
                              ? "new-password"
                              : "current-password"
                          }
                          placeholder={
                            mode === "register" ? "не короче 8 символов" : ""
                          }
                          {...field}
                        />
                      </FormControl>
                      {mode === "register" ? (
                        <FormDescription>
                          Не короче 8 символов.
                        </FormDescription>
                      ) : null}
                      <FormMessage />
                    </FormItem>
                  )}
                />

                {serverError ? (
                  <Alert variant="destructive">
                    <AlertDescription>{serverError}</AlertDescription>
                  </Alert>
                ) : null}

                <Button type="submit" className="w-full" disabled={busy}>
                  {busy
                    ? "Отправка…"
                    : mode === "login"
                      ? AUTH_LABELS.loginButton
                      : AUTH_LABELS.registerButton}
                </Button>

                {/* Код из письма вводят тут: ссылки с токеном в письме больше нет. */}
                <p className="text-center text-body text-muted-foreground">
                  <Link
                    to="/verify-email"
                    className="rounded-sm underline underline-offset-4 focus-visible:outline-none focus-visible:shadow-ring"
                  >
                    {AUTH_LABELS.verifyLink}
                  </Link>
                </p>
              </form>
            </Form>
          </CardContent>
        </Card>
      </main>
    </div>
  )
}
