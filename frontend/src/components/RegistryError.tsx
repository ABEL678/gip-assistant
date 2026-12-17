import { Link } from "react-router-dom"
import { ErrorState } from "@/components/ErrorState"
import { buttonVariants } from "@/components/ui/button"
import { describeApiError } from "@/lib/apiError"

export interface RegistryErrorProps {
  /** Ошибка запроса (что угодно — разбирается через `toApiError`). */
  error: unknown
  /** Человеческий заголовок для сети/5xx: «Не удалось загрузить вводные». */
  fallbackTitle: string
  /** Повтор запроса — предлагается только для сети/5xx (Спека §10). */
  onRetry?: () => void
  className?: string
}

/**
 * Ошибочное состояние реестра/блока по ТЗ §5.4 и Спеце §10:
 * 403 → «Нет доступа», 404 → «Объект не найден» + выход на реестр проектов,
 * остальное → человеческий заголовок экрана + «Повторить».
 */
export function RegistryError({
  error,
  fallbackTitle,
  onRetry,
  className,
}: RegistryErrorProps) {
  const view = describeApiError(error, fallbackTitle)

  return (
    <ErrorState
      message={view.title}
      hint={view.hint}
      detail={view.detail}
      className={className}
      onRetry={view.canRetry ? onRetry : undefined}
      action={
        view.isNotFound ? (
          <Link
            to="/"
            className={buttonVariants({ variant: "outline", size: "sm" })}
          >
            К списку проектов
          </Link>
        ) : undefined
      }
    />
  )
}
