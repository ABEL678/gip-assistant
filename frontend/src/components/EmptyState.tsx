import type { ReactNode } from "react"
import { cn } from "@/lib/utils"

export interface EmptyStateProps {
  title: string
  hint?: ReactNode
  action?: ReactNode
  icon?: ReactNode
  className?: string
}

/**
 * Пустое состояние реестра/блока (Спека §4.7, ТЗ §5.2).
 *
 * Заголовок + одно предложение, что здесь появится, + одна кнопка главного
 * действия. Данные не изобретаются.
 */
export function EmptyState({
  title,
  hint,
  action,
  icon,
  className,
}: EmptyStateProps) {
  return (
    <div
      data-slot="empty-state"
      className={cn(
        "flex flex-col items-center justify-center gap-3 rounded-lg border border-dashed border-line bg-surface px-6 py-10 text-center",
        className,
      )}
    >
      {icon ? (
        <div
          aria-hidden="true"
          className="text-muted-foreground [&>svg]:size-8"
        >
          {icon}
        </div>
      ) : null}
      <div className="space-y-1">
        <h2 className="text-heading">{title}</h2>
        {hint ? (
          <p className="text-body text-muted-foreground">{hint}</p>
        ) : null}
      </div>
      {action ? <div>{action}</div> : null}
    </div>
  )
}
