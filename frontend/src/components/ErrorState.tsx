import type { ReactNode } from "react"
import { AlertCircle } from "lucide-react"
import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"

export interface ErrorStateProps {
  /** Человеческое описание: что не получилось. */
  message: string
  /** Пояснение под заголовком (например, текст роли/операции при 403). */
  hint?: ReactNode
  /** Техническая деталь (код/detail) — в свёрнутой диагностике. */
  detail?: string
  onRetry?: () => void
  /** Дополнительное действие (например, выход на реестр проектов при 404). */
  action?: ReactNode
  className?: string
}

/**
 * Ошибочное состояние экрана/блока (Спека §4.7, ТЗ §5.3).
 *
 * Текст — человеческий; код и `detail` — в свёрнутой диагностике; кнопка
 * «Повторить» вызывает повтор запроса.
 */
export function ErrorState({
  message,
  hint,
  detail,
  onRetry,
  action,
  className,
}: ErrorStateProps) {
  return (
    <div
      data-slot="error-state"
      role="alert"
      className={cn(
        "flex flex-col gap-3 rounded-lg border border-status-attention bg-status-attention-subtle p-4 text-status-attention-on",
        className,
      )}
    >
      <div className="flex items-start gap-2">
        <AlertCircle
          aria-hidden="true"
          className="mt-0.5 size-4 shrink-0 text-status-attention"
        />
        <p className="text-body font-medium">{message}</p>
      </div>

      {hint ? <p className="text-body text-foreground">{hint}</p> : null}

      {detail ? (
        <details className="text-second">
          <summary className="w-fit cursor-pointer rounded-sm focus-visible:outline-none focus-visible:shadow-ring">
            Подробности
          </summary>
          {/* muted на attention-subtle даёт 4,24:1 — ниже 4,5:1 (ТЗ §8.1.1). */}
          <p className="mt-1 break-words text-status-attention-on">{detail}</p>
        </details>
      ) : null}

      {onRetry || action ? (
        <div className="flex flex-wrap items-center gap-2">
          {onRetry ? (
            <Button variant="outline" size="sm" onClick={onRetry}>
              Повторить
            </Button>
          ) : null}
          {action}
        </div>
      ) : null}
    </div>
  )
}
