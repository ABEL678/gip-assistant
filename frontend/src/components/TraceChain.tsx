import { Link } from "react-router-dom"
import {
  type TraceStep,
  formatTraceDate,
  traceStatusLabel,
} from "@/lib/traceRoutes"
import { cn } from "@/lib/utils"

interface TraceChainProps {
  steps: TraceStep[]
  className?: string
}

/**
 * G-F05: сквозной след «цель → решение → план реализации → задача → действие»
 * на карточке. Звенья с реальными данными — ссылки на существующие карточки
 * или экраны; пустые звенья честно показывают «связь не указана» / «нет данных»
 * (причина — в `title` и в отчёте G-F05).
 */
export function TraceChain({ steps, className }: TraceChainProps) {
  return (
    <section
      aria-label="Сквозной след: цель → решение → план реализации → задача → действие"
      className={cn(
        "rounded-md border border-line bg-surface-sunken px-3 py-2 text-caption text-foreground",
        className,
      )}
    >
      <h3 className="mb-1.5 font-medium text-muted-foreground">Сквозной след</h3>
      <ol className="space-y-1.5">
        {steps.map((step) => (
          <li
            key={step.key}
            className="grid grid-cols-[7.25rem_minmax(0,1fr)] gap-x-2 gap-y-0.5"
          >
            <span
              className={cn(
                "text-muted-foreground",
                step.state !== "empty" && "font-medium text-foreground",
              )}
            >
              {step.label}
            </span>
            <div className="min-w-0 space-y-0.5">
              {step.state === "empty" ? (
                <span
                  className="text-muted-foreground"
                  title={step.gap ?? undefined}
                >
                  {step.emptyText ?? "нет данных"}
                </span>
              ) : (
                step.items.map((item) => (
                  <div
                    key={item.id}
                    className="flex flex-wrap items-center gap-x-2 gap-y-0.5"
                  >
                    {step.state === "current" ? (
                      <span className="break-words font-medium">
                        {item.title ?? item.id}
                      </span>
                    ) : (
                      <Link
                        to={item.to}
                        title={item.id}
                        className="break-words rounded-sm font-medium text-primary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:shadow-ring"
                      >
                        {item.title ?? item.id}
                      </Link>
                    )}
                    {item.status ? (
                      <span className="text-muted-foreground">
                        статус: {traceStatusLabel(step.key, item.status)}
                      </span>
                    ) : null}
                    <span className="text-muted-foreground">
                      срок: {formatTraceDate(item.deadline)}
                    </span>
                  </div>
                ))
              )}
            </div>
          </li>
        ))}
      </ol>
    </section>
  )
}
