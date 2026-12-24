import type { ReactNode } from "react"
import {
  type Action,
  type ActionState,
  ACTION_STATE_LABELS,
} from "@/api/actionApi"
import type { Task } from "@/api/tasksApi"
import { Card, CardHeader, CardContent, CardFooter, CardTitle } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { StatusBadge } from "@/components/StatusBadge"
import { TraceChain } from "@/components/TraceChain"
import { ACTION_STATE_TONE } from "@/lib/statusTones"
import { buildActionTrace } from "@/lib/traceRoutes"
import { cn } from "@/lib/utils"
import {
  CircleDashed,
  CircleCheck,
  CircleX,
  Clock,
  LoaderCircle,
  Pencil,
  Trash2,
  TriangleAlert,
} from "lucide-react"

const STATE_ICONS: Record<ActionState, ReactNode> = {
  plan: <Clock />,
  in_progress: <LoaderCircle />,
  done: <CircleCheck />,
  overdue: <TriangleAlert />,
  cancelled: <CircleX />,
}

function todayISO(): string {
  const now = new Date()
  const month = String(now.getMonth() + 1).padStart(2, "0")
  const day = String(now.getDate()).padStart(2, "0")
  return `${now.getFullYear()}-${month}-${day}`
}

function formatDate(value: string | null): string {
  if (!value) return "—"
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleDateString("ru-RU")
}

interface ActionCardProps {
  action: Action
  onEdit: (action: Action) => void
  onDelete: (id: string) => void
  /** Ролевой гейт: OBSERVER не видит действий записи (ТЗ §5.4, §8.6). */
  canWrite?: boolean
  /** Идёт удаление этого действия. */
  deleting?: boolean
  /** G-F05: задача, на которую ссылается action.task_id (из списка задач проекта). */
  task?: Task | null
  /** Действие пришло по ссылке ?action=<id> — подсветка и якорь для скролла. */
  highlighted?: boolean
}

export function ActionCard({
  action,
  onEdit,
  onDelete,
  canWrite = true,
  deleting = false,
  task = null,
  highlighted = false,
}: ActionCardProps) {
  const { id, formulation, measurable_result, deadline, state, created_at } = action
  const trace = buildActionTrace({
    action,
    task: task && task.id === action.task_id ? task : null,
  })

  // Просрочка — не только цветом: бейдж статуса «Просрочено» (иконка + текст)
  // и отдельная пометка у срока, если дедлайн в прошлом при активном статусе.
  const overdueByDate =
    deadline !== null &&
    deadline.slice(0, 10) < todayISO() &&
    state !== "done" &&
    state !== "cancelled"
  const overdue = state === "overdue" || overdueByDate

  return (
    <Card
      id={`action-${id}`}
      className={cn(
        "transition-shadow hover:shadow-2 focus-within:shadow-ring",
        highlighted && "ring-2 ring-primary",
      )}
    >
      <CardHeader className="flex flex-row items-start justify-between gap-3">
        <CardTitle className="flex-1 text-base">{formulation}</CardTitle>
        <StatusBadge
          tone={ACTION_STATE_TONE[state] ?? "wait"}
          icon={STATE_ICONS[state] ?? <CircleDashed />}
          label={ACTION_STATE_LABELS[state] ?? state}
        />
      </CardHeader>

      <CardContent className="space-y-3 text-sm">
        <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
          <dt className="text-muted-foreground">Результат</dt>
          <dd
            className={
              measurable_result ? "break-words" : "text-muted-foreground"
            }
          >
            {measurable_result || "нет данных"}
          </dd>
          <dt className="text-muted-foreground">Дедлайн</dt>
          <dd className="flex flex-wrap items-center gap-2">
            <span className={!deadline ? "text-muted-foreground" : undefined}>
              {formatDate(deadline)}
            </span>
            {overdue ? (
              <span className="inline-flex items-center gap-1 text-caption font-medium text-status-attention-on">
                <TriangleAlert
                  aria-hidden="true"
                  className="size-3.5 text-status-attention"
                />
                просрочено
              </span>
            ) : null}
          </dd>
          <dt className="text-muted-foreground">Создан</dt>
          <dd>{formatDate(created_at)}</dd>
        </dl>
        {/* G-F05: сквозной след «цель → решение → план → задача → действие».
            Реальная связь ActionRead — только task_id; остальные звенья честно
            пустые, пока backend DTO не отдаёт соответствующие поля. */}
        <TraceChain steps={trace} />
      </CardContent>

      {canWrite ? (
        <CardFooter className="flex-wrap gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={(e) => {
              e.stopPropagation()
              onEdit(action)
            }}
            disabled={deleting}
          >
            <Pencil aria-hidden="true" /> Изменить
          </Button>
          <Button
            variant="destructive"
            size="sm"
            onClick={(e) => {
              e.stopPropagation()
              onDelete(id)
            }}
            disabled={deleting}
          >
            <Trash2 aria-hidden="true" /> {deleting ? "Удаление…" : "Удалить"}
          </Button>
        </CardFooter>
      ) : null}
    </Card>
  )
}
