import { useState, type ReactNode } from "react"
import { Link } from "react-router-dom"
import {
  type Goal,
  type GoalState,
  type VerificationStatus,
  type ValidationResult,
  goalApi,
} from "@/api/goalApi"
import type { Decision } from "@/api/decisionApi"
import { Card, CardHeader, CardContent, CardFooter, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { StatusBadge } from "@/components/StatusBadge"
import { TraceChain } from "@/components/TraceChain"
import { useToast } from "@/components/ToastHost"
import { toApiError } from "@/lib/apiError"
import { GOAL_STATE_TONE, VERIFICATION_STATUS_TONE } from "@/lib/statusTones"
import { cn } from "@/lib/utils"
import { formatActor, formatDecisionTimestamp } from "@/lib/decisionTrace"
import { buildGoalTrace } from "@/lib/traceRoutes"
import {
  CircleCheck,
  CircleDashed,
  CircleX,
  Clock,
  LoaderCircle,
  Pencil,
  ShieldCheck,
  Trash2,
  TriangleAlert,
} from "lucide-react"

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

const VERIFICATION_LABELS: Record<VerificationStatus, string> = {
  confirmed: "Подтверждена",
  requires_check: "Требуется проверка",
  no_data: "Нет данных",
  not_confirmed: "Не подтверждена",
  changed_silently: "Изменено молча",
}

const VERIFICATION_ICONS: Record<VerificationStatus, ReactNode> = {
  confirmed: <CircleCheck />,
  requires_check: <Clock />,
  no_data: <CircleDashed />,
  not_confirmed: <CircleX />,
  changed_silently: <TriangleAlert />,
}

const VERIFICATION_HINTS: Record<VerificationStatus, string> = {
  confirmed: "Цель подтверждена данными вводных.",
  requires_check: "Нажмите «Проверить», чтобы получить доказательства и противоречия.",
  no_data: "Для проверки не хватает данных вводных — нужен RFI.",
  not_confirmed: "Данные вводных не подтверждают цель — нажмите «Проверить» для разбора.",
  changed_silently: "Вводная изменена молча — подтвердите изменение или проверьте цель заново.",
}

interface GoalCardProps {
  goal: Goal
  premiseNames?: string[]
  onEdit: (goal: Goal) => void
  onDelete: (id: string) => void
  onValidate?: (goalId: string) => void
  /** Ролевой гейт: OBSERVER не видит действий записи (ТЗ §5.4, §8.6). */
  canWrite?: boolean
  /** Цель пришла по ссылке «Проверить вердикт цели» (?goal=<id>). */
  highlighted?: boolean
  /** Результат последней проверки (из ответа POST /goals/{id}/validate). */
  validation?: ValidationResult | null
  /** Идёт проверка этой цели. */
  validating?: boolean
  /** Идёт удаление этой цели. */
  deleting?: boolean
  /** G-F05: решения проекта (core Decision) — обратная связь по goal_ids[]. */
  decisions?: Decision[] | null
}

function formatEvidenceValue(value: unknown): string {
  if (value === null || value === undefined || value === "") return "нет данных"
  if (typeof value === "string") return value
  if (typeof value === "number" || typeof value === "boolean") return String(value)
  try {
    return JSON.stringify(value)
  } catch {
    return String(value)
  }
}

export function GoalCard({
  goal,
  premiseNames = [],
  onEdit,
  onDelete,
  onValidate,
  canWrite = true,
  highlighted = false,
  validation = null,
  validating = false,
  deleting = false,
  decisions = null,
}: GoalCardProps) {
  const { id, formulation, deadline, priority, state, premise_ids, verification_status } = goal
  const trace = buildGoalTrace({ goal, decisions })
  const toast = useToast()
  const [localEvidence, setLocalEvidence] = useState<ValidationResult | null>(null)
  const [localValidating, setLocalValidating] = useState(false)

  const evidence = validation ?? localEvidence
  const busy = validating || localValidating

  const handleValidate = async () => {
    if (busy) return
    if (onValidate) {
      onValidate(id)
      return
    }
    setLocalValidating(true)
    try {
      const result = await goalApi.validateGoal(id)
      setLocalEvidence(result)
    } catch (err) {
      const apiErr = toApiError(err)
      toast.error(
        "Не удалось проверить цель",
        apiErr.detail ?? "Повторите попытку позже",
      )
    } finally {
      setLocalValidating(false)
    }
  }

  // Неизвестный код статуса терпим: тон — wait, подпись — сырой код (ТЗ §8.7).
  const verificationTone = VERIFICATION_STATUS_TONE[verification_status] ?? "wait"

  return (
    <Card
      id={`goal-${id}`}
      className={cn(
        "transition-shadow hover:shadow-2 focus-within:shadow-ring",
        highlighted && "ring-2 ring-primary",
      )}
    >
      <CardHeader className="flex flex-row items-start justify-between gap-3">
        <CardTitle className="flex-1 text-base">{formulation}</CardTitle>
        <StatusBadge
          tone={GOAL_STATE_TONE[state] ?? "wait"}
          icon={STATE_ICONS[state] ?? <CircleDashed />}
          label={STATE_LABELS[state] ?? state}
        />
      </CardHeader>

      <CardContent className="space-y-3 text-sm">
        <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
          <dt className="text-muted-foreground">Срок</dt>
          <dd className={cn(!deadline && "text-muted-foreground")}>
            {deadline || "нет данных"}
          </dd>
          <dt className="text-muted-foreground">Приоритет</dt>
          <dd className={cn(priority === null && "text-muted-foreground")}>
            {priority !== null ? priority : "нет данных"}
          </dd>
        </dl>

        {/* G-F05: сквозной след. Реальная обратная связь цели — только
            Decision.goal_ids[]; план/задача/действие честно «нет данных». */}
        <TraceChain steps={trace} />

        {/* След «утверждено из предложения» (G-B06): только если сервер его отдал. */}
        {goal.source_proposal_id ? (
          <section
            aria-label="След утверждения из предложения"
            className="space-y-1.5 rounded-md border border-line bg-surface-sunken px-3 py-2 text-caption text-foreground"
          >
            <StatusBadge
              tone="done"
              icon={<CircleCheck />}
              label="Утверждено из предложения"
              title="Цель создана утверждением предложения системы"
            />
            <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5">
              <dt className="text-muted-foreground">Предложение</dt>
              <dd className="break-all">{goal.source_proposal_id}</dd>
              <dt className="text-muted-foreground">Кто утвердил</dt>
              <dd className="break-all">{formatActor(goal.proposal_approved_by)}</dd>
              <dt className="text-muted-foreground">Когда</dt>
              <dd>{formatDecisionTimestamp(goal.proposal_approved_at)}</dd>
            </dl>
          </section>
        ) : null}

        {premiseNames.length > 0 && (
          <div className="flex flex-wrap gap-1">
            {premiseNames.slice(0, 3).map((name) => (
              <Badge key={name} variant="outline" className="text-xs">
                {name}
              </Badge>
            ))}
            {premise_ids.length > 3 && (
              <Badge variant="outline" className="text-xs">
                +{premise_ids.length - 3}
              </Badge>
            )}
          </div>
        )}

        {verification_status === "no_data" && (
          <p className="flex flex-wrap items-center gap-1 text-caption text-muted-foreground">
            <CircleDashed aria-hidden="true" className="size-3.5" />
            <span>Данных для проверки нет —</span>
            <Link
              to={`/projects/${goal.project_id}/rfis`}
              className="rounded-sm font-medium text-primary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:shadow-ring"
            >
              нужен RFI
            </Link>
          </p>
        )}

        <section
          aria-label="Проверка цели"
          className="space-y-2 rounded-md border border-line p-3"
        >
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-caption font-medium text-muted-foreground">
              Проверка
            </h3>
            <StatusBadge
              tone={verificationTone}
              icon={VERIFICATION_ICONS[verification_status] ?? <CircleDashed />}
              label={VERIFICATION_LABELS[verification_status] ?? verification_status}
              title="Статус проверки по данным вводных"
            />
          </div>

          {evidence ? (
            <>
              {evidence.evidence.length > 0 ? (
                <div className="space-y-1">
                  <p className="text-caption font-medium text-status-done-on">
                    Доказательства
                  </p>
                  <ul className="space-y-1 pl-4 text-caption text-muted-foreground">
                    {evidence.evidence.map((ev, index) => (
                      <li key={`${ev.premise_id}-${ev.field}-${index}`}>
                        {ev.field}: {formatEvidenceValue(ev.value)} —{" "}
                        <Badge variant="secondary">
                          {ev.owner ? `владелец: ${ev.owner}` : "владелец: нет данных"}
                        </Badge>
                      </li>
                    ))}
                  </ul>
                </div>
              ) : (
                <p className="text-caption text-muted-foreground">
                  Доказательств не найдено.
                </p>
              )}

              {evidence.missing.length > 0 && (
                <div className="space-y-1">
                  <p className="text-caption font-medium text-status-review-on">
                    Не подтверждено
                  </p>
                  <ul className="space-y-0.5 pl-4 text-caption text-muted-foreground">
                    {evidence.missing.map((item, index) => (
                      <li key={`${item}-${index}`}>– {item}</li>
                    ))}
                  </ul>
                </div>
              )}

              {evidence.contradictions.length > 0 && (
                <div className="space-y-1">
                  <p className="text-caption font-medium text-status-attention-on">
                    Противоречия
                  </p>
                  <ul className="space-y-0.5 pl-4 text-caption text-muted-foreground">
                    {evidence.contradictions.map((item, index) => (
                      <li key={`${item}-${index}`}>– {item}</li>
                    ))}
                  </ul>
                </div>
              )}
            </>
          ) : (
            <p className="text-caption text-muted-foreground">
              {VERIFICATION_HINTS[verification_status] ??
                "Статус проверки не распознан — нажмите «Проверить»."}
            </p>
          )}
        </section>
      </CardContent>

      {canWrite ? (
        <CardFooter className="flex-wrap gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              void handleValidate()
            }}
            disabled={busy}
          >
            <ShieldCheck aria-hidden="true" />
            {busy ? "Проверка…" : "Проверить"}
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={() => onEdit(goal)}
            disabled={deleting}
          >
            <Pencil aria-hidden="true" /> Изменить
          </Button>
          <Button
            variant="destructive"
            size="sm"
            onClick={() => onDelete(id)}
            disabled={deleting}
          >
            <Trash2 aria-hidden="true" /> {deleting ? "Удаление…" : "Удалить"}
          </Button>
        </CardFooter>
      ) : null}
    </Card>
  )
}
