import type { ReactNode } from "react"
import {
  CircleCheck,
  CircleDashed,
  Clock,
  LoaderCircle,
  TriangleAlert,
} from "lucide-react"
import {
  CROSS_TASK_STATUS_LABELS,
  type CrossTask,
  type CrossTaskStatus,
} from "@/api/matrixApi"
import { CROSS_TASK_STATUS_TONE, type StatusTone } from "@/lib/statusTones"
import { cn } from "@/lib/utils"

/** Иконка статуса: смысл дублируется помимо цвета (ТЗ §8.1.2, Спека §4.5). */
const CROSS_TASK_STATUS_ICONS: Record<CrossTaskStatus, ReactNode> = {
  NOT_STARTED: <CircleDashed />,
  IN_PROGRESS: <LoaderCircle />,
  WAITING_INFO: <Clock />,
  DONE: <CircleCheck />,
  OVERDUE: <TriangleAlert />,
}

/**
 * Заливка ячейки по тону статуса — те же семь тонов, что у `StatusBadge`
 * (subtle-фон + on-текст, Спека §2.3). Жёстких палитровых классов нет.
 */
const CELL_TONE_CLASS: Record<StatusTone, string> = {
  wait: "bg-status-wait-subtle text-status-wait-on",
  progress: "bg-status-progress-subtle text-status-progress-on",
  review: "bg-status-review-subtle text-status-review-on",
  attention: "bg-status-attention-subtle text-status-attention-on",
  done: "bg-status-done-subtle text-status-done-on",
  closed: "bg-status-closed-subtle text-status-closed-on",
  canceled: "bg-status-canceled-subtle text-status-canceled-on",
}

interface MatrixCellProps {
  crossTask: CrossTask | null
  fromSection: string
  toSection: string
  onClick: (crossTask: CrossTask | null, fromSection: string, toSection: string) => void
}

export function MatrixCell({
  crossTask,
  fromSection,
  toSection,
  onClick,
}: MatrixCellProps) {
  // Пустая ячейка — не действие: переходить некуда, поэтому не кнопка.
  if (!crossTask) {
    return (
      <span
        title={`${fromSection} → ${toSection}: задач нет`}
        className="flex h-12 w-full items-center justify-center border-r border-b bg-surface text-muted-foreground"
      >
        <span aria-hidden="true">—</span>
        <span className="sr-only">{fromSection} → {toSection}: задач нет</span>
      </span>
    )
  }

  // null — статус строки не распознан (терпимое чтение, решение M-3):
  // ячейка красится нейтрально-предупреждающим тоном, страница не падает.
  const status = crossTask.status
  const tone: StatusTone = status ? CROSS_TASK_STATUS_TONE[status] : "attention"
  const icon: ReactNode = status
    ? CROSS_TASK_STATUS_ICONS[status]
    : <TriangleAlert />
  const statusLabel = status
    ? CROSS_TASK_STATUS_LABELS[status]
    : `Неизвестный статус (${crossTask.status_raw ?? "—"})`

  // Счётчик задач из description (формат: "Задач: N, просрочено: M, готово: K")
  let count = ""
  if (crossTask.description) {
    const m = crossTask.description.match(/Задач:\s*(\d+)/)
    if (m) count = m[1]
  }

  const accessibleLabel = `${fromSection} → ${toSection}: ${statusLabel}${
    count ? `, задач: ${count}` : ""
  }. Открыть задачи пары`

  return (
    <button
      type="button"
      onClick={() => onClick(crossTask, fromSection, toSection)}
      aria-label={accessibleLabel}
      title={accessibleLabel}
      className={cn(
        "flex h-12 w-full items-center justify-center gap-1",
        "border-r border-b text-body font-medium transition-colors",
        "hover:opacity-80 focus-visible:outline-none focus-visible:shadow-ring",
        CELL_TONE_CLASS[tone],
      )}
    >
      <span
        aria-hidden="true"
        className="inline-flex shrink-0 items-center [&>svg]:size-3.5"
      >
        {icon}
      </span>
      {count && (
        <span className="text-caption tabular-nums opacity-75">{count}</span>
      )}
    </button>
  )
}
