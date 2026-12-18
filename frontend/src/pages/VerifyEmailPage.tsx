import { useEffect, useState } from "react"
import { Link, useSearchParams } from "react-router-dom"
import { useMutation } from "@tanstack/react-query"
import { useForm, useWatch } from "react-hook-form"
import { zodResolver } from "@hookform/resolvers/zod"
import { z } from "zod"
import { CircleCheck } from "lucide-react"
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
import {
  AUTH_ERRORS,
  AUTH_LABELS,
  resolveAuthError,
} from "@/api/authDictionary"
import { resendVerification, verifyEmailCode } from "@/api/authApi"
import { toApiError } from "@/lib/apiError"

/** Код из письма: ровно 6 цифр (тот же формат, что валидирует сервер). */
const CODE_PATTERN = /^\d{6}$/

/** Кулдаун повторной отправки письма (ТЗ §6.1: кнопка с кулдауном). */
const RESEND_COOLDOWN_SECONDS = 60

type VerifyField = "email" | "code"

const VERIFY_FIELDS: readonly VerifyField[] = ["email", "code"]

function isVerifyField(field: string): field is VerifyField {
  return (VERIFY_FIELDS as readonly string[]).includes(field)
}

/** Схема формы: адрес обязателен (редактируемый), код — 6 цифр. */
const verifyFormSchema = z.object({
  email: z
    .string()
    .refine((value) => value.trim().length > 0, {
      message: AUTH_ERRORS.validation,
    }),
  code: z
    .string()
    .refine((value) => CODE_PATTERN.test(value.trim()), {
      message: AUTH_ERRORS.codeFormat,
    }),
})

type VerifyFormValues = z.infer<typeof verifyFormSchema>

/**
 * Подтверждение email кодом из письма (задача 6.1a, решение владельца
 * «меняй UX»: код вместо ссылки с токеном в URL).
 *
 * Ссылки с токеном больше нет: код вводится здесь и уходит телом POST.
 * Адрес предзаполняется из `?email=` (после регистрации), но остаётся
 * редактируемым — код проверяется только вместе с адресом, на который выдан.
 * Состояния: отправка (кнопки disabled + текст), успех, ошибка (400/410 —
 * текст сервера с подсказкой запросить новое письмо), повторная отправка.
 */
export function VerifyEmailPage() {
  const [searchParams] = useSearchParams()
  const [error, setError] = useState<string | null>(null)
  const [confirmed, setConfirmed] = useState(false)
  const [resent, setResent] = useState(false)
  const [cooldown, setCooldown] = useState(0)

  const form = useForm<VerifyFormValues>({
    resolver: zodResolver(verifyFormSchema),
    defaultValues: {
      email: searchParams.get("email") ?? "",
      code: "",
    },
  })
  const emailValue = useWatch({ control: form.control, name: "email" })

  const verify = useMutation({ mutationFn: verifyEmailCode })
  const resend = useMutation({ mutationFn: resendVerification })

  // Обратный отсчёт кулдауна: один таймер на тик, снимается при размонтировании.
  useEffect(() => {
    if (cooldown <= 0) return
    const timer = setTimeout(() => setCooldown((seconds) => seconds - 1), 1000)
    return () => clearTimeout(timer)
  }, [cooldown])

  const handleSubmit = async (values: VerifyFormValues) => {
    // Двойной submit исключён: кнопка disabled на время запроса.
    if (verify.isPending) return
    setError(null)
    setResent(false)
    try {
      await verify.mutateAsync({
        email: values.email.trim(),
        code: values.code.trim(),
      })
      setConfirmed(true)
    } catch (err) {
      // 422 `detail[]` — ошибки полей по имени (Спека §4.3).
      for (const item of toApiError(err).fields) {
        if (isVerifyField(item.field)) {
          form.setError(item.field, { type: "server", message: item.message })
        }
      }
      setError(resolveAuthError(err))
    }
  }

  const handleResend = async () => {
    const email = form.getValues("email").trim()
    if (resend.isPending || cooldown > 0 || !email) return
    setError(null)
    setResent(false)
    try {
      // Ответ всегда 202 (анти-оракул): «отправлено» — не подтверждение адреса.
      await resend.mutateAsync(email)
      setResent(true)
      setCooldown(RESEND_COOLDOWN_SECONDS)
    } catch (err) {
      setError(resolveAuthError(err))
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-background px-4 py-12">
      <main className="w-full max-w-sm">
        <Card>
          <CardHeader>
            <h1 className="text-display">{AUTH_LABELS.verifyTitle}</h1>
            <CardDescription className="text-body">
              {confirmed ? AUTH_LABELS.verifyDone : AUTH_LABELS.verifyHint}
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {confirmed ? (
              <>
                <Alert>
                  <CircleCheck
                    aria-hidden="true"
                    className="text-status-done"
                  />
                  <AlertDescription>{AUTH_LABELS.verifySuccess}</AlertDescription>
                </Alert>
                <Button asChild className="w-full">
                  <Link to="/login">{AUTH_LABELS.loginButton}</Link>
                </Button>
              </>
            ) : (
              <>
                <Form {...form}>
                  <form
                    className="space-y-4"
                    onSubmit={form.handleSubmit(handleSubmit)}
                    noValidate
                  >
                    <FormField
                      control={form.control}
                      name="email"
                      render={({ field }) => (
                        <FormItem>
                          <FormLabel>
                            {AUTH_LABELS.email} (обязательно)
                          </FormLabel>
                          <FormControl>
                            <Input
                              type="email"
                              placeholder="user@example.com"
                              autoComplete="email"
                              {...field}
                            />
                          </FormControl>
                          <FormDescription>
                            Адрес, на который пришло письмо; можно изменить.
                          </FormDescription>
                          <FormMessage />
                        </FormItem>
                      )}
                    />

                    <FormField
                      control={form.control}
                      name="code"
                      render={({ field }) => (
                        <FormItem>
                          <FormLabel>
                            {AUTH_LABELS.code} (обязательно)
                          </FormLabel>
                          <FormControl>
                            <Input
                              placeholder="123456"
                              inputMode="numeric"
                              autoComplete="one-time-code"
                              maxLength={6}
                              {...field}
                              onChange={(event) =>
                                // Пропускаем только цифры: 6 цифр — формат сервера.
                                field.onChange(
                                  event.target.value
                                    .replace(/\D/g, "")
                                    .slice(0, 6),
                                )
                              }
                            />
                          </FormControl>
                          <FormDescription>
                            Шесть цифр из письма. Код одноразовый.
                          </FormDescription>
                          <FormMessage />
                        </FormItem>
                      )}
                    />

                    {error ? (
                      <Alert variant="destructive">
                        <AlertDescription>{error}</AlertDescription>
                      </Alert>
                    ) : null}
                    {resent ? (
                      <Alert>
                        <AlertDescription>{AUTH_LABELS.resendDone}</AlertDescription>
                      </Alert>
                    ) : null}

                    <Button
                      type="submit"
                      className="w-full"
                      disabled={verify.isPending || form.formState.isSubmitting}
                    >
                      {verify.isPending
                        ? AUTH_LABELS.verifyPending
                        : AUTH_LABELS.verifyButton}
                    </Button>

                    <Button
                      type="button"
                      variant="outline"
                      className="w-full"
                      disabled={
                        resend.isPending || cooldown > 0 || !emailValue.trim()
                      }
                      onClick={() => {
                        void handleResend()
                      }}
                    >
                      {cooldown > 0
                        ? `${AUTH_LABELS.resendButton} (через ${cooldown} с)`
                        : resend.isPending
                          ? "Отправка…"
                          : AUTH_LABELS.resendButton}
                    </Button>

                    <p className="text-center text-body text-muted-foreground">
                      <Link
                        to="/login"
                        className="rounded-sm underline underline-offset-4 focus-visible:outline-none focus-visible:shadow-ring"
                      >
                        {AUTH_LABELS.backToLogin}
                      </Link>
                    </p>
                  </form>
                </Form>
              </>
            )}
          </CardContent>
        </Card>
      </main>
    </div>
  )
}
