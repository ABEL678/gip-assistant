import type { ReactNode } from "react"
import {
  type Decision,
  type DecisionState,
  DECISION_STATE_LABELS,
} from "@/api/decisionApi"
import type { Goal } from "@/api/goalApi"
import { formatIsoDate } from "@/api/rfiApi"
import { Card, CardHeader, CardContent, CardFooter, CardTitle } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { StatusBadge } from "@/components/StatusBadge"
import { TraceChain } from "@/components/TraceChain"
import { DECISION_STATE_TONE } from "@/lib/statusTones"
import { formatActor, formatDecisionTimestamp } from "@/lib/decisionTrace"
import { buildDecisionTrace } from "@/lib/traceRoutes"
import { cn } from "@/lib/utils"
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
  /** G-F05: цели проекта — для имён/статусов/сроков в звене «Цель». */
  goals?: Goal[] | null
  /** Решение пришло по ссылке ?decision=<id> — подсветка и якорь для скролла. */
  highlighted?: boolean
}

export function DecisionCard({
  decision,
  onEdit,
  onDelete,
  canWrite = true,
  deleting = false,
  goals = null,
  highlighted = false,
}: DecisionCardProps) {
  const { id, formulation, rationale, deadline, state, premise_ids, goal_ids, created_at } =
    decision
  const trace = buildDecisionTrace({ decision, goals })

  return (
    <Card
      id={`decision-${id}`}
      className={cn(
        "transition-shadow hover:shadow-2 focus-within:shadow-ring",
        highlighted && "ring-2 ring-primary",
      )}
    >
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
        {/* G-F05: сквозной след. Реальная связь DecisionRead — goal_ids[];
            план/задача/действие честно «нет данных» (связей нет в API). */}
        <TraceChain steps={trace} />
        {/* След «утверждено из предложения» (G-B06): только если сервер его отдал. */}
        {decision.source_proposal_id ? (
          <section
            aria-label="След утверждения из предложения"
            className="space-y-1.5 rounded-md border border-line bg-surface-sunken px-3 py-2 text-caption text-foreground"
          >
            <StatusBadge
              tone="done"
              icon={<CircleCheck />}
              label="Утверждено из предложения"
              title="Решение создано утверждением предложения системы"
            />
            <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5">
              <dt className="text-muted-foreground">Предложение</dt>
              <dd className="break-all">{decision.source_proposal_id}</dd>
              <dt className="text-muted-foreground">Кто утвердил</dt>
              <dd className="break-all">
                {formatActor(decision.proposal_approved_by)}
              </dd>
              <dt className="text-muted-foreground">Когда</dt>
              <dd>{formatDecisionTimestamp(decision.proposal_approved_at)}</dd>
            </dl>
          </section>
        ) : null}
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
