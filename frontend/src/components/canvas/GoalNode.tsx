import type { ReactNode } from "react"
import { Handle, Position } from "@xyflow/react"
import {
  CircleCheck,
  CircleDashed,
  CircleX,
  Clock,
  LoaderCircle,
  Trash2,
} from "lucide-react"
import type { Goal, GoalState } from "@/api/goalApi"
import { StatusBadge } from "@/components/StatusBadge"
import { GOAL_STATE_TONE } from "@/lib/statusTones"

const STATE_LABELS: Record<GoalState, string> = {
  plan: "В плане",
  in_progress: "В работе",
  achieved: "Достигнута",
  cancelled: "Отменена",
}

const STATE_ICONS: Record<GoalState, ReactNode> = {
  plan: <Clock />,
  in_progress: <LoaderCircle />,
  achieved: <CircleCheck />,
  cancelled: <CircleX />,
}

/**
 * Узел цели на канвасе (Спека §4.8).
 *
 * Карточка узла — на токенах (`surface`, `line`), статус — только через
 * StatusBadge «иконка + текст» (ТЗ §8.1.2). Кнопка удаления приходит только
 * при праве записи: OBSERVER её не видит (onDelete не передаётся).
 */
export function GoalNode({
  data,
}: {
  data: { goal: Goal; onDelete?: (goalId: string) => void }
}) {
  const g = data.goal
  const onDelete = data.onDelete
  const stateLabel = STATE_LABELS[g.state] ?? g.state

  return (
    <div className="relative min-w-[220px] max-w-[300px] rounded-lg border border-line bg-surface p-3 shadow-1">
      {onDelete && (
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation()
            onDelete(g.id)
          }}
          className="absolute right-1 top-1 rounded-sm p-1 text-muted-foreground transition-colors hover:bg-status-attention-subtle hover:text-status-attention focus-visible:outline-none focus-visible:shadow-ring"
          title="Удалить цель"
          aria-label={`Удалить цель «${g.formulation}»`}
        >
          <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      )}
      <Handle type="target" position={Position.Left} />
      <div className="mb-1 flex flex-wrap items-center gap-1.5">
        <span className="text-caption font-semibold uppercase text-muted-foreground">
          Цель
        </span>
        <StatusBadge
          tone={GOAL_STATE_TONE[g.state] ?? "wait"}
          icon={STATE_ICONS[g.state] ?? <CircleDashed />}
          label={stateLabel}
        />
      </div>
      <div className="text-body font-medium">{g.formulation}</div>
      {g.deadline && (
        <div className="mt-1 text-caption text-muted-foreground">
          до {g.deadline}
        </div>
      )}
      {g.priority && (
        <div className="mt-1 text-caption text-muted-foreground">
          Приоритет: {g.priority}
        </div>
      )}
    </div>
  )
}
