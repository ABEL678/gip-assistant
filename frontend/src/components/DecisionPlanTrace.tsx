import { useEffect } from "react"
import { Link } from "react-router-dom"
import type { ImplementationPlan } from "@/api/implementationPlanApi"
import type { ManagementDecision } from "@/api/releaseStageApi"
import { TraceChain } from "@/components/TraceChain"
import { useDecisionPlans } from "@/hooks/useImplementationPlans"
import {
  backlogRoute,
  buildManagementDecisionTrace,
  buildPlanTrace,
  formatTraceDate,
  traceStatusLabel,
} from "@/lib/traceRoutes"
import { cn } from "@/lib/utils"

interface BacklogRef {
  id: string
  formulation: string
}

interface DecisionPlanTraceProps {
  projectId: string
  stageId: string
  decision: ManagementDecision
  /** Элементы состава работ этапа (ReleaseStageOverview.backlog_items). */
  backlogItems?: BacklogRef[]
  focusedPlanId?: string | null
}

interface PlanTraceCardProps {
  projectId: string
  stageId: string
  decision: ManagementDecision
  plan: ImplementationPlan
  backlogMap: Map<string, string>
  focused: boolean
}

/**
 * G-F05: карточка плана реализации (только чтение) внутри карточки решения
 * этапа. Показывает свой сквозной след и строки следа со ссылками на
 * элементы состава работ. Отдельного экрана плана в base нет — не создаём.
 */
function PlanTraceCard({
  projectId,
  stageId,
  decision,
  plan,
  backlogMap,
  focused,
}: PlanTraceCardProps) {
  useEffect(() => {
    if (!focused) return
    document
      .getElementById(`plan-${plan.id}`)
      ?.scrollIntoView({ behavior: "smooth", block: "center" })
  }, [focused, plan.id])

  const steps = buildPlanTrace({
    projectId,
    stageId,
    plan,
    decision: {
      id: decision.id,
      formulation: decision.formulation,
      status: decision.status,
    },
  })

  return (
    <article
      id={`plan-${plan.id}`}
      aria-label={`План реализации, версия ${plan.version}`}
      className={cn(
        "space-y-2 rounded-lg border border-line p-3",
        focused && "ring-2 ring-primary",
      )}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 className="text-body font-medium">
          План реализации · версия {plan.version}
        </h4>
        <span className="text-caption text-muted-foreground">
          статус: {traceStatusLabel("plan", plan.status) ?? "нет данных"}
        </span>
      </div>

      <TraceChain steps={steps} />

      {plan.items.length === 0 ? (
        <p className="text-caption text-muted-foreground">
          Строк следа нет: план не содержит элементов состава работ.
        </p>
      ) : (
        <div className="space-y-1">
          <h5 className="text-caption font-medium text-muted-foreground">
            Строки плана: элементы состава работ
          </h5>
          <ul
            aria-label="Строки плана реализации"
            className="space-y-1 text-caption"
          >
            {plan.items.map((item) => (
              <li
                key={item.id}
                className="rounded-md border border-line px-2 py-1.5"
              >
                <Link
                  to={backlogRoute(projectId, stageId, item.backlog_item_id)}
                  title={item.backlog_item_id}
                  className="break-words rounded-sm font-medium text-primary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:shadow-ring"
                >
                  {backlogMap.get(item.backlog_item_id) ?? item.backlog_item_id}
                </Link>
                <span className="text-muted-foreground">
                  {" "}
                  · период: {formatTraceDate(item.plan_start_date)} —{" "}
                  {formatTraceDate(item.plan_end_date)} · часы:{" "}
                  {String(item.man_hours)} · DoD:{" "}
                  {item.dod_criteria.length > 0
                    ? item.dod_criteria.join("; ")
                    : "нет данных"}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {plan.last_error ? (
        <p className="text-caption text-status-attention-on">
          Последняя ошибка передачи: {plan.last_error}
        </p>
      ) : null}
    </article>
  )
}

/**
 * G-F05: сквозной след ManagementDecision на панели «Решения» этапа.
 * Планы читаются из `GET .../management-decisions/{did}/implementation-plans`
 * (G-B08). Пока планы грузятся — звено «загрузка…»; при ошибке — «нет данных»
 * и пояснение, без выдуманных планов.
 */
export function DecisionPlanTrace({
  projectId,
  stageId,
  decision,
  backlogItems = [],
  focusedPlanId = null,
}: DecisionPlanTraceProps) {
  const { data: plans, isPending, isError } = useDecisionPlans(
    projectId,
    decision.id,
  )

  const trace = buildManagementDecisionTrace({
    decision,
    plans: plans ?? null,
    plansLoading: isPending,
    plansUnavailable: isError,
  })

  const backlogMap = new Map(backlogItems.map((item) => [item.id, item.formulation]))

  return (
    <div className="space-y-2">
      <TraceChain steps={trace} />
      {plans && plans.length > 0 ? (
        <div className="space-y-2">
          {plans.map((plan) => (
            <PlanTraceCard
              key={plan.id}
              projectId={projectId}
              stageId={stageId}
              decision={decision}
              plan={plan}
              backlogMap={backlogMap}
              focused={focusedPlanId === plan.id}
            />
          ))}
        </div>
      ) : null}
      {isError ? (
        <p className="text-caption text-status-attention-on">
          План реализации не загрузился — звено следа показывает «нет данных».
        </p>
      ) : null}
    </div>
  )
}
