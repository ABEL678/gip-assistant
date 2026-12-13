import { useState, type FormEvent } from "react"
import { Link, useSearchParams } from "react-router-dom"
import { useMutation } from "@tanstack/react-query"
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
import {
  AUTH_ERRORS,
  AUTH_LABELS,
  resolveAuthError,
} from "@/api/authDictionary"
import { resendVerification, verifyEmailCode } from "@/api/authApi"

/** Код из письма: ровно 6 цифр (тот же формат, что валидирует сервер). */
const CODE_PATTERN = /^\d{6}$/

/**
 * Подтверждение email кодом из письма (задача 6.1a, решение владельца
 * «меняй UX»: код вместо ссылки с токеном в URL).
 *
 * Ссылки с токеном больше нет: код вводится здесь и уходит телом POST.
 * Адрес предзаполняется из `?email=` (после регистрации), но остаётся
 * редактируемым — код проверяется только вместе с адресом, на который выдан.
 */
export function VerifyEmailPage() {
  const [searchParams] = useSearchParams()
  const [email, setEmail] = useState(searchParams.get("email") ?? "")
  const [code, setCode] = useState("")
  const [error, setError] = useState<string | null>(null)
  const [confirmed, setConfirmed] = useState(false)
  const [resent, setResent] = useState(false)

  const verify = useMutation({
    mutationFn: verifyEmailCode,
    onMutate: () => {
      setError(null)
      setResent(false)
    },
    onSuccess: () => setConfirmed(true),
    onError: (err) => setError(resolveAuthError(err)),
  })

  const resend = useMutation({
    mutationFn: resendVerification,
    onMutate: () => {
      setError(null)
      setResent(false)
    },
    onSuccess: () => setResent(true),
    onError: (err) => setError(resolveAuthError(err)),
  })

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault()
    const trimmedEmail = email.trim()
    const trimmedCode = code.trim()

    if (!trimmedEmail) {
      setError(AUTH_ERRORS.validation)
      return
    }
    if (!CODE_PATTERN.test(trimmedCode)) {
      setError(AUTH_ERRORS.codeFormat)
      return
    }
    verify.mutate({ email: trimmedEmail, code: trimmedCode })
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-background px-4 py-12">
      <Card className="w-full max-w-sm">
        <CardHeader>
          <CardTitle className="text-xl">{AUTH_LABELS.verifyTitle}</CardTitle>
          <CardDescription>
            {confirmed
              ? AUTH_LABELS.verifyDone
              : AUTH_LABELS.verifyHint}
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {confirmed ? (
            <>
              <Alert>
                <AlertDescription>
                  {AUTH_LABELS.verifySuccess}
                </AlertDescription>
              </Alert>
              <Button asChild className="w-full">
                <Link to="/login">{AUTH_LABELS.loginButton}</Link>
              </Button>
            </>
          ) : (
            <form className="space-y-4" onSubmit={handleSubmit} noValidate>
              <div className="space-y-1.5">
                <Label htmlFor="verify-email">{AUTH_LABELS.email}</Label>
                <Input
                  id="verify-email"
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="user@example.com"
                  autoComplete="email"
                  required
                />
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="verify-code">{AUTH_LABELS.code}</Label>
                <Input
                  id="verify-code"
                  value={code}
                  onChange={(e) =>
                    // Пропускаем только цифры: 6 цифр — формат сервера.
                    setCode(e.target.value.replace(/\D/g, "").slice(0, 6))
                  }
                  placeholder="123456"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  maxLength={6}
                  required
                />
              </div>

              {error && (
                <Alert variant="destructive">
                  <AlertDescription>{error}</AlertDescription>
                </Alert>
              )}
              {resent && (
                <Alert>
                  <AlertDescription>{AUTH_LABELS.resendDone}</AlertDescription>
                </Alert>
              )}

              <Button
                type="submit"
                className="w-full"
                disabled={verify.isPending}
              >
                {verify.isPending
                  ? AUTH_LABELS.verifyPending
                  : AUTH_LABELS.verifyButton}
              </Button>

              <Button
                type="button"
                variant="outline"
                className="w-full"
                disabled={resend.isPending || !email.trim()}
                onClick={() => resend.mutate(email.trim())}
              >
                {AUTH_LABELS.resendButton}
              </Button>

              <p className="text-center text-sm text-muted-foreground">
                <Link to="/login" className="underline">
                  {AUTH_LABELS.backToLogin}
                </Link>
              </p>
            </form>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
