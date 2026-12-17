import { AlertCircle } from "lucide-react"
import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"

export interface ErrorStateProps {
  /** Человеческое описание: что не получилось. */
  message: string
  /** Техническая деталь (код/detail) — в свёрнутой диагностике. */
  detail?: string
  onRetry?: () => void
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
  detail,
  onRetry,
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

      {detail ? (
        <details className="text-second">
          <summary className="w-fit cursor-pointer rounded-sm focus-visible:outline-none focus-visible:shadow-ring">
            Подробности
          </summary>
          <p className="mt-1 break-words text-muted-foreground">{detail}</p>
        </details>
      ) : null}

      {onRetry ? (
        <div>
          <Button variant="outline" size="sm" onClick={onRetry}>
            Повторить
          </Button>
        </div>
      ) : null}
    </div>
  )
}
