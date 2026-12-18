import type { ReactNode } from "react"
import {
  type Decision,
  type DecisionState,
  DECISION_STATE_LABELS,
} from "@/api/decisionApi"
import { formatIsoDate } from "@/api/rfiApi"
import { Card, CardHeader, CardContent, CardFooter, CardTitle } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { StatusBadge } from "@/components/StatusBadge"
import { DECISION_STATE_TONE } from "@/lib/statusTones"
import {
  CircleCheck,
  CircleSlash,
  CircleX,
  Clock,
  LoaderCircle,
  Pencil,
  Trash2,
} from "lucide-react"

const STATE_ICONS: Record<DecisionState, ReactNode> = {
  plan: <Clock />,
  in_progress: <LoaderCircle />,
  accepted: <CircleCheck />,
  cancelled: <CircleX />,
  replaced: <CircleSlash />,
}

interface DecisionCardProps {
  decision: Decision
  onEdit: (decision: Decision) => void
  onDelete: (id: string) => void
  /** Ролевой гейт: OBSERVER не видит действий записи (ТЗ §5.4, §6.6, §8.6). */
  canWrite?: boolean
  /** Идёт удаление этого решения. */
  deleting?: boolean
}

export function DecisionCard({
  decision,
  onEdit,
  onDelete,
  canWrite = true,
  deleting = false,
}: DecisionCardProps) {
  const { id, formulation, rationale, deadline, state, premise_ids, goal_ids, created_at } =
    decision

  return (
    <Card className="transition-shadow hover:shadow-2 focus-within:shadow-ring">
      <CardHeader className="flex flex-row items-start justify-between gap-3">
        <CardTitle className="flex-1 text-base">{formulation}</CardTitle>
        <StatusBadge
          tone={DECISION_STATE_TONE[state] ?? "wait"}
          icon={STATE_ICONS[state] ?? <Clock />}
          label={DECISION_STATE_LABELS[state] ?? state}
        />
      </CardHeader>

      <CardContent className="space-y-2 text-sm">
        {rationale ? (
          <p className="text-body text-muted-foreground line-clamp-3">{rationale}</p>
        ) : null}
        <div className="flex flex-wrap gap-1 text-caption text-muted-foreground">
          <span>Вводных: {premise_ids.length}</span>
          <span aria-hidden="true">•</span>
          <span>Целей: {goal_ids.length}</span>
        </div>
        <p className="text-caption text-muted-foreground">
          Дедлайн: {formatIsoDate(deadline)}
        </p>
        <p className="text-caption text-muted-foreground">
          Создан: {formatIsoDate(created_at ? created_at.slice(0, 10) : null)}
        </p>
      </CardContent>

      {canWrite ? (
        <CardFooter className="flex-wrap gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={(e) => {
              e.stopPropagation()
              onEdit(decision)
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
