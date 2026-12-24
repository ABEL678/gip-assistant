/**
 * G-F05: сквозной след «цель → решение → план реализации → задача → действие».
 *
 * Модуль чистый (без React, axios и алиасов `@/`): строит только модели
 * представления и маршруты по фактическим полям DTO. Ничего не выдумывает:
 * если поле связи не отдаётся API (или список пуст), звено получает
 * состояние `empty` и честный текст «связь не указана» / «нет данных»,
 * а причина фиксируется в `gap` (подсказка карточки и отчёт G-F05).
 *
 * Проверяется без браузера: `frontend/tests/trace-routes.test.ts`
 * запускается через `node --test`.
 */

export type TraceStepKey = "goal" | "decision" | "plan" | "task" | "action"

export type TraceStepState = "current" | "linked" | "empty"

export interface TraceStepMeta {
  key: TraceStepKey
  label: string
}

/** Канонический порядок звеньев следа. */
export const TRACE_STEPS: readonly TraceStepMeta[] = [
  { key: "goal", label: "Цель" },
  { key: "decision", label: "Решение" },
  { key: "plan", label: "План реализации" },
  { key: "task", label: "Задача" },
  { key: "action", label: "Действие" },
]

export const TRACE_EMPTY_LINK = "связь не указана"
export const TRACE_NO_DATA = "нет данных"
export const TRACE_LOADING = "загрузка…"

export interface TraceLinkItem {
  /** Реальный id сущности из DTO (не синтетический). */
  id: string
  /** Название/формулировка, если она есть в загруженных данных; иначе null. */
  title: string | null
  /** Сырой код статуса из DTO; подпись — `traceStatusLabel`. */
  status: string | null
  /** Срок/дата из DTO; null — «нет данных». */
  deadline: string | null
  /** Маршрут к существующей карточке/экрану. */
  to: string
}

export interface TraceStep {
  key: TraceStepKey
  label: string
  state: TraceStepState
  items: TraceLinkItem[]
  /** Текст пустого звена; null у непустого. */
  emptyText: string | null
  /** Пробел контракта/данных или пояснение пустого звена; null — нет. */
  gap: string | null
}

// ====== Маршруты к существующим карточкам/экранам ======

function encode(value: string): string {
  return encodeURIComponent(value)
}

/** Карточка цели в реестре целей (`?goal=<id>` уже подсвечивается GoalsPage). */
export function goalRoute(projectId: string, goalId: string): string {
  return `/projects/${encode(projectId)}/goals?goal=${encode(goalId)}`
}

/** Карточка решения (core Decision) в реестре решений. */
export function decisionRoute(projectId: string, decisionId: string): string {
  return `/projects/${encode(projectId)}/decisions?decision=${encode(decisionId)}`
}

/** Карточка действия в реестре действий. */
export function actionRoute(projectId: string, actionId: string): string {
  return `/projects/${encode(projectId)}/actions?action=${encode(actionId)}`
}

/** Задача в существующем списке «Задачи проекта» на хабе проекта. */
export function taskRoute(projectId: string, taskId: string): string {
  return `/projects/${encode(projectId)}?task=${encode(taskId)}#task-${encode(taskId)}`
}

/** Карточка релиз-этапа. */
export function stageRoute(projectId: string, stageId: string): string {
  return `/projects/${encode(projectId)}/stages/${encode(stageId)}`
}

/** Карточка ManagementDecision в панели «Решения» этапа. */
export function managementDecisionRoute(
  projectId: string,
  stageId: string,
  decisionId: string,
): string {
  return `${stageRoute(projectId, stageId)}?decision=${encode(decisionId)}#decision-${encode(decisionId)}`
}

/** Карточка плана реализации внутри панели решения этапа. */
export function implementationPlanRoute(
  projectId: string,
  stageId: string,
  decisionId: string,
  planId: string,
): string {
  return `${stageRoute(projectId, stageId)}?decision=${encode(decisionId)}&plan=${encode(planId)}#plan-${encode(planId)}`
}

/** Элемент состава работ в таблице этапа (строка `backlog_items`). */
export function backlogRoute(
  projectId: string,
  stageId: string,
  backlogItemId: string,
): string {
  return `${stageRoute(projectId, stageId)}?backlog=${encode(backlogItemId)}#backlog-${encode(backlogItemId)}`
}

// ====== Подписи ======

const STATUS_LABELS: Record<TraceStepKey, Record<string, string>> = {
  goal: {
    plan: "В плане",
    in_progress: "В работе",
    achieved: "Достигнута",
    cancelled: "Отменена",
  },
  decision: {
    // core Decision
    plan: "План",
    in_progress: "В работе",
    accepted: "Принято",
    cancelled: "Отменено",
    replaced: "Заменено",
    // ManagementDecision (G-B08)
    proposed: "Предложено",
    approved: "Утверждено",
    sent: "Передано",
    implemented: "Реализовано",
    verified: "Проверено",
  },
  plan: {
    draft: "Черновик",
    ready: "Готов к передаче",
    sent: "Передан",
    failed: "Ошибка передачи",
  },
  task: {
    NOT_STARTED: "Не начата",
    IN_PROGRESS: "В работе",
    REVIEW: "На проверке",
    REWORK: "Доработка",
    DONE: "Готово",
    CANCELLED: "Отменена",
  },
  action: {
    plan: "План",
    in_progress: "В работе",
    done: "Готово",
    overdue: "Просрочено",
    cancelled: "Отменено",
  },
}

/** Подпись статуса для звена; неизвестный код показывается как есть. */
export function traceStatusLabel(
  step: TraceStepKey,
  status: string | null | undefined,
): string | null {
  if (!status) return null
  return STATUS_LABELS[step][status] ?? status
}

/** Дата звена: пусто → «нет данных», иначе локальная дата `ru-RU`. */
export function formatTraceDate(value: string | null | undefined): string {
  if (!value) return TRACE_NO_DATA
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleDateString("ru-RU")
}

// ====== Конструкторы звеньев ======

function meta(key: TraceStepKey): TraceStepMeta {
  const found = TRACE_STEPS.find((step) => step.key === key)
  if (!found) throw new Error(`trace step ${key} is not defined`)
  return found
}

function emptyStep(
  key: TraceStepKey,
  emptyText: string,
  gap: string | null = null,
): TraceStep {
  return {
    key,
    label: meta(key).label,
    state: "empty",
    items: [],
    emptyText,
    gap,
  }
}

function currentStep(key: TraceStepKey, item: TraceLinkItem): TraceStep {
  return {
    key,
    label: meta(key).label,
    state: "current",
    items: [item],
    emptyText: null,
    gap: null,
  }
}

function linkedStep(
  key: TraceStepKey,
  items: TraceLinkItem[],
  gap: string | null = null,
): TraceStep {
  if (items.length === 0) return emptyStep(key, TRACE_NO_DATA, gap)
  return {
    key,
    label: meta(key).label,
    state: "linked",
    items,
    emptyText: null,
    gap,
  }
}

// ====== Действие (ActionCard) ======

export interface TraceActionInput {
  id: string
  project_id: string
  formulation: string
  state: string
  deadline: string | null
  task_id: string | null
}

export interface TraceTaskRef {
  id: string
  title: string
  status: string | null
  deadline: string | null
}

export interface ActionTraceInput {
  action: TraceActionInput
  /** Задача из списка задач проекта (если уже загружена). */
  task?: TraceTaskRef | null
  taskLoading?: boolean
}

/**
 * След действия. Реальная связь ActionRead только одна — `task_id`;
 * `decision_id`, `goal_id`, `implementation_plan_id` в ActionRead и
 * `decision_id` в TaskRead не отдаются, поэтому эти звенья честно пустые.
 */
export function buildActionTrace({
  action,
  task = null,
  taskLoading = false,
}: ActionTraceInput): TraceStep[] {
  const projectId = action.project_id

  const goal = emptyStep(
    "goal",
    TRACE_EMPTY_LINK,
    "ActionRead не отдаёт goal_id; связь действия с целью через API не выводится.",
  )
  const decision = emptyStep(
    "decision",
    TRACE_EMPTY_LINK,
    "ActionRead не отдаёт decision_id, TaskRead — тоже; связь с решением не приходит из API.",
  )
  const plan = emptyStep(
    "plan",
    TRACE_EMPTY_LINK,
    "ActionRead не отдаёт implementation_plan_id / management_decision_id; связь с планом не приходит из API.",
  )

  let taskStep: TraceStep
  if (!action.task_id) {
    taskStep = emptyStep(
      "task",
      TRACE_EMPTY_LINK,
      "ActionRead.task_id = null: действие не привязано к задаче.",
    )
  } else {
    const taskId = action.task_id
    const resolved = task && task.id === taskId ? task : null
    taskStep = linkedStep(
      "task",
      [
        {
          id: taskId,
          title: resolved?.title ?? null,
          status: resolved?.status ?? null,
          deadline: resolved?.deadline ?? null,
          to: taskRoute(projectId, taskId),
        },
      ],
      resolved
        ? null
        : taskLoading
          ? "Задача ещё загружается."
          : "Задача не найдена в загруженном списке задач проекта.",
    )
  }

  const actionStep = currentStep("action", {
    id: action.id,
    title: action.formulation,
    status: action.state,
    deadline: action.deadline,
    to: actionRoute(projectId, action.id),
  })

  return [goal, decision, plan, taskStep, actionStep]
}

// ====== Решение (core DecisionCard) ======

export interface TraceDecisionInput {
  id: string
  project_id: string
  formulation: string
  state: string
  deadline: string | null
  goal_ids: string[]
}

export interface TraceGoalRef {
  id: string
  formulation: string
  state: string | null
  deadline: string | null
}

export interface DecisionTraceInput {
  decision: TraceDecisionInput
  goals?: TraceGoalRef[] | null
  goalsLoading?: boolean
}

/**
 * След решения (core Decision). Реальные связи: `goal_ids[]` → карточки
 * целей, `premise_ids[]` (вне цепочки). Связи core Decision с
 * ManagementDecision/ImplementationPlan/Task/Action в API отсутствуют.
 */
export function buildDecisionTrace({
  decision,
  goals = null,
  goalsLoading = false,
}: DecisionTraceInput): TraceStep[] {
  const projectId = decision.project_id

  let goalStep: TraceStep
  if (decision.goal_ids.length === 0) {
    goalStep = emptyStep(
      "goal",
      TRACE_EMPTY_LINK,
      "DecisionRead.goal_ids пуст: решение не привязано к цели.",
    )
  } else {
    const items = decision.goal_ids.map<TraceLinkItem>((goalId) => {
      const goal = goals?.find((candidate) => candidate.id === goalId) ?? null
      return {
        id: goalId,
        title: goal?.formulation ?? null,
        status: goal?.state ?? null,
        deadline: goal?.deadline ?? null,
        to: goalRoute(projectId, goalId),
      }
    })
    goalStep = linkedStep(
      "goal",
      items,
      goals || goalsLoading
        ? null
        : "Цель не найдена в загруженном списке целей проекта.",
    )
  }

  const decisionStep = currentStep("decision", {
    id: decision.id,
    title: decision.formulation,
    status: decision.state,
    deadline: decision.deadline,
    to: decisionRoute(projectId, decision.id),
  })

  const plan = emptyStep(
    "plan",
    TRACE_NO_DATA,
    "DecisionRead (core) не связан с ManagementDecision/ImplementationPlan в API — план из решения не выводится.",
  )
  const task = emptyStep(
    "task",
    TRACE_NO_DATA,
    "Task.decision_id есть в БД, но TaskRead его не отдаёт — задачи решения не выводятся.",
  )
  const action = emptyStep(
    "action",
    TRACE_NO_DATA,
    "ActionRead не отдаёт decision_id — действия решения не выводятся.",
  )

  return [goalStep, decisionStep, plan, task, action]
}

// ====== Цель (GoalCard) ======

export interface TraceGoalInput {
  id: string
  project_id: string
  formulation: string
  state: string
  deadline: string | null
}

export interface TraceDecisionRef {
  id: string
  formulation: string
  state: string | null
  deadline: string | null
  goal_ids?: string[]
}

export interface GoalTraceInput {
  goal: TraceGoalInput
  /** Решения проекта (core Decision) из `GET /projects/{id}/decisions`. */
  decisions?: TraceDecisionRef[] | null
}

/**
 * След цели. Реальная обратная связь — только core Decision.goal_ids.
 * ManagementDecision.goal_id в DTO нет, план привязан к ManagementDecision,
 * TaskRead не отдаёт decision_id, ActionRead — goal_id.
 */
export function buildGoalTrace({
  goal,
  decisions = null,
}: GoalTraceInput): TraceStep[] {
  const projectId = goal.project_id

  const goalStep = currentStep("goal", {
    id: goal.id,
    title: goal.formulation,
    status: goal.state,
    deadline: goal.deadline,
    to: goalRoute(projectId, goal.id),
  })

  const related = (decisions ?? []).filter((decision) =>
    (decision.goal_ids ?? []).includes(goal.id),
  )
  const decisionStep = linkedStep(
    "decision",
    related.map<TraceLinkItem>((decision) => ({
      id: decision.id,
      title: decision.formulation,
      status: decision.state,
      deadline: decision.deadline,
      to: decisionRoute(projectId, decision.id),
    })),
    related.length > 0
      ? null
      : decisions === null
        ? "Решения проекта не загружены."
        : "Ни одно решение проекта не ссылается на цель (Decision.goal_ids).",
  )

  const plan = emptyStep(
    "plan",
    TRACE_NO_DATA,
    "План реализации привязан к ManagementDecision (management_decision_id), а ManagementDecision не отдаёт goal_id — вывести план из цели нельзя.",
  )
  const task = emptyStep(
    "task",
    TRACE_NO_DATA,
    "TaskRead не отдаёт decision_id (и не связан с BacklogItem/планом) — задачи цели не выводятся.",
  )
  const action = emptyStep(
    "action",
    TRACE_NO_DATA,
    "ActionRead не отдаёт goal_id — действия цели не выводятся.",
  )

  return [goalStep, decisionStep, plan, task, action]
}

// ====== Управленческое решение (ManagementDecisionPanel) ======

export interface TraceManagementDecisionInput {
  id: string
  project_id: string
  release_stage_id: string
  formulation: string
  status: string
}

export interface TracePlanRef {
  id: string
  management_decision_id: string
  version: number
  status: string
  sent_at?: string | null
  created_at?: string | null
}

export interface ManagementDecisionTraceInput {
  decision: TraceManagementDecisionInput
  plans?: TracePlanRef[] | null
  plansLoading?: boolean
  plansUnavailable?: boolean
}

/**
 * След ManagementDecision (G-B08). Реальная связь вниз —
 * `ImplementationPlan.management_decision_id` (список версий плана).
 * `goal_id`/`proposal_id`/`source_*` в ManagementDecisionRead отсутствуют:
 * звено «цель» честно пустое. План ссылается на BacklogItem, не на Task.
 */
export function buildManagementDecisionTrace({
  decision,
  plans = null,
  plansLoading = false,
  plansUnavailable = false,
}: ManagementDecisionTraceInput): TraceStep[] {
  const projectId = decision.project_id
  const stageId = decision.release_stage_id

  const goal = emptyStep(
    "goal",
    TRACE_NO_DATA,
    "ManagementDecisionRead (G-B08) не отдаёт goal_id — связь с целью не приходит из API.",
  )

  const decisionStep = currentStep("decision", {
    id: decision.id,
    title: decision.formulation,
    status: decision.status,
    deadline: null,
    to: managementDecisionRoute(projectId, stageId, decision.id),
  })

  let planStep: TraceStep
  if (plans && plans.length > 0) {
    planStep = linkedStep(
      "plan",
      plans.map<TraceLinkItem>((plan) => ({
        id: plan.id,
        title: `План реализации, версия ${plan.version}`,
        status: plan.status,
        deadline: plan.sent_at ?? plan.created_at ?? null,
        to: implementationPlanRoute(projectId, stageId, decision.id, plan.id),
      })),
    )
  } else {
    const emptyText = plansLoading ? TRACE_LOADING : TRACE_NO_DATA
    const gap = plansUnavailable
      ? "Не удалось загрузить план реализации решения."
      : plansLoading
        ? null
        : plans === null
          ? "Планы решения не загружены."
          : "У решения нет ни одной версии плана реализации."
    planStep = emptyStep("plan", emptyText, gap)
  }

  const task = emptyStep(
    "task",
    TRACE_NO_DATA,
    "ImplementationPlanRead.items ссылаются на backlog_item_id (элемент состава работ), а не на Task; связь плана с задачей не отдаётся.",
  )
  const action = emptyStep(
    "action",
    TRACE_NO_DATA,
    "ActionRead не отдаёт decision_id/implementation_plan_id — действие с решением и планом не связано в API.",
  )

  return [goal, decisionStep, planStep, task, action]
}

// ====== План реализации (карточка плана) ======

export interface TracePlanInput {
  id: string
  management_decision_id: string
  version: number
  status: string
  sent_at?: string | null
  created_at?: string | null
}

export interface PlanTraceInput {
  projectId: string
  stageId: string
  plan: TracePlanInput
  /** Родительское решение, если уже загружено (для формулировки/статуса). */
  decision?: {
    id: string
    formulation: string
    status: string | null
  } | null
}

/**
 * След плана реализации. Реальная связь вверх —
 * `management_decision_id` → карточка ManagementDecision на этапе.
 * Связи плана с целью/задачей/действием в DTO нет; строки плана —
 * BacklogItem, их карточки показываются отдельным списком.
 */
export function buildPlanTrace({
  projectId,
  stageId,
  plan,
  decision = null,
}: PlanTraceInput): TraceStep[] {
  const goal = emptyStep(
    "goal",
    TRACE_NO_DATA,
    "ManagementDecisionRead не отдаёт goal_id — цель плана не выводится из API.",
  )

  const parent =
    decision && decision.id === plan.management_decision_id ? decision : null
  const decisionStep = linkedStep("decision", [
    {
      id: plan.management_decision_id,
      title: parent?.formulation ?? null,
      status: parent?.status ?? null,
      deadline: null,
      to: managementDecisionRoute(
        projectId,
        stageId,
        plan.management_decision_id,
      ),
    },
  ])

  const planStep = currentStep("plan", {
    id: plan.id,
    title: `План реализации, версия ${plan.version}`,
    status: plan.status,
    deadline: plan.sent_at ?? plan.created_at ?? null,
    to: implementationPlanRoute(
      projectId,
      stageId,
      plan.management_decision_id,
      plan.id,
    ),
  })

  const task = emptyStep(
    "task",
    TRACE_NO_DATA,
    "Строка плана ссылается на элемент состава работ (BacklogItem), а не на задачу Task; ImplementationPlanRead не отдаёт task_id.",
  )
  const action = emptyStep(
    "action",
    TRACE_NO_DATA,
    "ActionRead не отдаёт implementation_plan_id — действия плана не выводятся.",
  )

  return [goal, decisionStep, planStep, task, action]
}
