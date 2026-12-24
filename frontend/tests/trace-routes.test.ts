import assert from "node:assert/strict"
import test from "node:test"

import {
  TRACE_EMPTY_LINK,
  TRACE_LOADING,
  TRACE_NO_DATA,
  TRACE_STEPS,
  actionRoute,
  backlogRoute,
  buildActionTrace,
  buildDecisionTrace,
  buildGoalTrace,
  buildManagementDecisionTrace,
  buildPlanTrace,
  decisionRoute,
  formatTraceDate,
  goalRoute,
  implementationPlanRoute,
  managementDecisionRoute,
  stageRoute,
  taskRoute,
  traceStatusLabel,
  type TraceStep,
  type TraceStepKey,
} from "../src/lib/traceRoutes.ts"

function step(steps: TraceStep[], key: TraceStepKey): TraceStep {
  const found = steps.find((candidate) => candidate.key === key)
  assert.ok(found, `шаг ${key} отсутствует`)
  return found
}

function assertStepOrder(steps: TraceStep[]): void {
  assert.deepEqual(
    steps.map((item) => item.key),
    TRACE_STEPS.map((item) => item.key),
  )
  assert.deepEqual(
    steps.map((item) => item.label),
    ["Цель", "Решение", "План реализации", "Задача", "Действие"],
  )
}

// ====== Маршруты: только реальные существующие экраны и id в адресе ======

test("маршруты точечных ссылок строятся по реальным id", () => {
  assert.equal(goalRoute("p1", "g1"), "/projects/p1/goals?goal=g1")
  assert.equal(decisionRoute("p1", "d1"), "/projects/p1/decisions?decision=d1")
  assert.equal(actionRoute("p1", "a1"), "/projects/p1/actions?action=a1")
  assert.equal(taskRoute("p1", "t1"), "/projects/p1?task=t1#task-t1")
  assert.equal(stageRoute("p1", "s1"), "/projects/p1/stages/s1")
  assert.equal(
    managementDecisionRoute("p1", "s1", "m1"),
    "/projects/p1/stages/s1?decision=m1#decision-m1",
  )
  assert.equal(
    implementationPlanRoute("p1", "s1", "m1", "pl1"),
    "/projects/p1/stages/s1?decision=m1&plan=pl1#plan-pl1",
  )
  assert.equal(
    backlogRoute("p1", "s1", "b1"),
    "/projects/p1/stages/s1?backlog=b1#backlog-b1",
  )
})

test("идентификаторы в маршрутах экранируются", () => {
  assert.equal(goalRoute("p 1", "g/1"), "/projects/p%201/goals?goal=g%2F1")
  assert.equal(taskRoute("p1", "t#1"), "/projects/p1?task=t%231#task-t%231")
  assert.equal(
    managementDecisionRoute("p1", "s/1", "m&1"),
    "/projects/p1/stages/s%2F1?decision=m%261#decision-m%261",
  )
})

// ====== Действие: реальная связь только task_id ======

const ACTION = {
  id: "a1",
  project_id: "p1",
  formulation: "Собрать замечания",
  state: "in_progress",
  deadline: "2026-02-10",
  task_id: "t1",
}

const TASK = {
  id: "t1",
  title: "Задача один",
  status: "IN_PROGRESS",
  deadline: "2026-02-09",
}

test("след действия: задача берётся из task_id, решение/цель/план — честно пустые", () => {
  const steps = buildActionTrace({ action: ACTION, task: TASK })
  assertStepOrder(steps)

  for (const key of ["goal", "decision", "plan"] as const) {
    const empty = step(steps, key)
    assert.equal(empty.state, "empty")
    assert.equal(empty.emptyText, TRACE_EMPTY_LINK)
    assert.deepEqual(empty.items, [])
    assert.ok(empty.gap, `у пустого звена ${key} должна быть причина`)
  }

  const taskStep = step(steps, "task")
  assert.equal(taskStep.state, "linked")
  assert.equal(taskStep.emptyText, null)
  assert.deepEqual(taskStep.items, [
    {
      id: "t1",
      title: "Задача один",
      status: "IN_PROGRESS",
      deadline: "2026-02-09",
      to: taskRoute("p1", "t1"),
    },
  ])

  const actionStep = step(steps, "action")
  assert.equal(actionStep.state, "current")
  assert.deepEqual(actionStep.items, [
    {
      id: "a1",
      title: "Собрать замечания",
      status: "in_progress",
      deadline: "2026-02-10",
      to: actionRoute("p1", "a1"),
    },
  ])
})

test("след действия без task_id: звено «Задача» — «связь не указана», id не выдумываются", () => {
  const steps = buildActionTrace({
    action: { ...ACTION, task_id: null },
    task: TASK,
  })
  const taskStep = step(steps, "task")
  assert.equal(taskStep.state, "empty")
  assert.equal(taskStep.emptyText, TRACE_EMPTY_LINK)
  assert.deepEqual(taskStep.items, [])
  assert.match(taskStep.gap ?? "", /task_id = null/)
})

test("след действия: task_id есть, но задача не загружена — ссылка по id без выдуманных названия/статуса", () => {
  const steps = buildActionTrace({ action: ACTION, task: null })
  const taskStep = step(steps, "task")
  assert.equal(taskStep.state, "linked")
  assert.equal(taskStep.items.length, 1)
  assert.equal(taskStep.items[0].id, "t1")
  assert.equal(taskStep.items[0].title, null)
  assert.equal(taskStep.items[0].status, null)
  assert.equal(taskStep.items[0].deadline, null)
  assert.equal(taskStep.items[0].to, taskRoute("p1", "t1"))
  assert.match(taskStep.gap ?? "", /не найдена/)

  const loading = buildActionTrace({
    action: ACTION,
    task: null,
    taskLoading: true,
  })
  assert.match(step(loading, "task").gap ?? "", /загружается/)
})

test("след действия: чужая задача не подставляется в звено", () => {
  const steps = buildActionTrace({
    action: ACTION,
    task: { ...TASK, id: "t-other", title: "Чужая задача" },
  })
  const taskStep = step(steps, "task")
  assert.equal(taskStep.items[0].title, null)
  assert.equal(taskStep.items[0].status, null)
  assert.equal(taskStep.gap !== null, true)
})

// ====== Core Decision: реальная связь goal_ids[] ======

const DECISION = {
  id: "d1",
  project_id: "p1",
  formulation: "Ввести доп. контроль",
  state: "accepted",
  deadline: "2026-02-15",
  goal_ids: ["g1", "g2"],
}

const GOALS = [
  {
    id: "g1",
    formulation: "Цель 1",
    state: "in_progress",
    deadline: "2026-03-01",
  },
]

test("след решения: цели из goal_ids становятся ссылками, отсутствующая цель — по id без выдумок", () => {
  const steps = buildDecisionTrace({ decision: DECISION, goals: GOALS })
  assertStepOrder(steps)

  const goalStep = step(steps, "goal")
  assert.equal(goalStep.state, "linked")
  assert.deepEqual(goalStep.items, [
    {
      id: "g1",
      title: "Цель 1",
      status: "in_progress",
      deadline: "2026-03-01",
      to: goalRoute("p1", "g1"),
    },
    {
      id: "g2",
      title: null,
      status: null,
      deadline: null,
      to: goalRoute("p1", "g2"),
    },
  ])

  const decisionStep = step(steps, "decision")
  assert.equal(decisionStep.state, "current")
  assert.equal(decisionStep.items[0].id, "d1")
  assert.equal(decisionStep.items[0].status, "accepted")
  assert.equal(decisionStep.items[0].deadline, "2026-02-15")
  assert.equal(decisionStep.items[0].to, decisionRoute("p1", "d1"))

  for (const key of ["plan", "task", "action"] as const) {
    const empty = step(steps, key)
    assert.equal(empty.state, "empty")
    assert.equal(empty.emptyText, TRACE_NO_DATA)
    assert.deepEqual(empty.items, [])
    assert.ok(empty.gap)
  }
})

test("след решения без goal_ids: звено «Цель» — «связь не указана»", () => {
  const steps = buildDecisionTrace({
    decision: { ...DECISION, goal_ids: [] },
    goals: GOALS,
  })
  const goalStep = step(steps, "goal")
  assert.equal(goalStep.state, "empty")
  assert.equal(goalStep.emptyText, TRACE_EMPTY_LINK)
  assert.deepEqual(goalStep.items, [])
  assert.match(goalStep.gap ?? "", /goal_ids пуст/)
})

test("след решения: цели ещё не загружены — ссылки по goal_ids остаются, имя не выдумывается", () => {
  const steps = buildDecisionTrace({ decision: DECISION, goals: null })
  const goalStep = step(steps, "goal")
  assert.equal(goalStep.state, "linked")
  assert.equal(goalStep.items.length, 2)
  assert.equal(goalStep.items[0].title, null)
  assert.equal(goalStep.items[0].status, null)
  assert.ok(goalStep.gap)

  const loading = buildDecisionTrace({
    decision: DECISION,
    goals: null,
    goalsLoading: true,
  })
  assert.equal(step(loading, "goal").gap, null)
})

// ====== Цель: обратная связь по Decision.goal_ids[] ======

const GOAL = {
  id: "g1",
  project_id: "p1",
  formulation: "Сдать этап в срок",
  state: "in_progress",
  deadline: "2026-03-01",
}

const DECISIONS = [
  {
    id: "d1",
    formulation: "Решение по цели 1",
    state: "accepted",
    deadline: "2026-02-01",
    goal_ids: ["g1"],
  },
  {
    id: "d2",
    formulation: "Решение по другой цели",
    state: "plan",
    deadline: null,
    goal_ids: ["g2"],
  },
  {
    id: "d3",
    formulation: "Ещё одно решение по цели 1",
    state: "in_progress",
    deadline: null,
    goal_ids: ["g1"],
  },
]

test("след цели: решения фильтруются по goal_ids, план/задача/действие — «нет данных»", () => {
  const steps = buildGoalTrace({ goal: GOAL, decisions: DECISIONS })
  assertStepOrder(steps)

  const goalStep = step(steps, "goal")
  assert.equal(goalStep.state, "current")
  assert.equal(goalStep.items[0].id, "g1")
  assert.equal(goalStep.items[0].status, "in_progress")
  assert.equal(goalStep.items[0].to, goalRoute("p1", "g1"))

  const decisionStep = step(steps, "decision")
  assert.equal(decisionStep.state, "linked")
  assert.deepEqual(
    decisionStep.items.map((item) => item.id),
    ["d1", "d3"],
  )
  assert.equal(decisionStep.items[0].title, "Решение по цели 1")
  assert.equal(decisionStep.items[0].status, "accepted")
  assert.equal(decisionStep.items[0].deadline, "2026-02-01")
  assert.equal(decisionStep.items[0].to, decisionRoute("p1", "d1"))

  for (const key of ["plan", "task", "action"] as const) {
    const empty = step(steps, key)
    assert.equal(empty.state, "empty")
    assert.equal(empty.emptyText, TRACE_NO_DATA)
    assert.deepEqual(empty.items, [])
    assert.ok(empty.gap)
  }
})

test("след цели без решений: звено «Решение» — «нет данных», пустые id не появляются", () => {
  for (const decisions of [[], null]) {
    const steps = buildGoalTrace({ goal: GOAL, decisions })
    const decisionStep = step(steps, "decision")
    assert.equal(decisionStep.state, "empty")
    assert.equal(decisionStep.emptyText, TRACE_NO_DATA)
    assert.deepEqual(decisionStep.items, [])
    assert.ok(decisionStep.gap)
  }
  const noMatch = buildGoalTrace({
    goal: GOAL,
    decisions: [DECISIONS[1]],
  })
  assert.match(step(noMatch, "decision").gap ?? "", /Ни одно решение/)
})

// ====== ManagementDecision: реальный план по management_decision_id ======

const MANAGEMENT_DECISION = {
  id: "m1",
  project_id: "p1",
  release_stage_id: "s1",
  formulation: "Решение этапа",
  status: "approved",
}

const PLAN_REF = {
  id: "pl1",
  management_decision_id: "m1",
  version: 2,
  status: "ready",
  sent_at: null,
  created_at: "2026-02-05T10:00:00Z",
}

test("след ManagementDecision: план из API — ссылка на карточку плана, goal_id в DTO нет", () => {
  const steps = buildManagementDecisionTrace({
    decision: MANAGEMENT_DECISION,
    plans: [PLAN_REF],
  })
  assertStepOrder(steps)

  const goalStep = step(steps, "goal")
  assert.equal(goalStep.state, "empty")
  assert.equal(goalStep.emptyText, TRACE_NO_DATA)
  assert.deepEqual(goalStep.items, [])
  assert.match(goalStep.gap ?? "", /goal_id/)

  const decisionStep = step(steps, "decision")
  assert.equal(decisionStep.state, "current")
  assert.equal(decisionStep.items[0].id, "m1")
  assert.equal(decisionStep.items[0].status, "approved")
  assert.equal(
    decisionStep.items[0].to,
    managementDecisionRoute("p1", "s1", "m1"),
  )

  const planStep = step(steps, "plan")
  assert.equal(planStep.state, "linked")
  assert.deepEqual(planStep.items, [
    {
      id: "pl1",
      title: "План реализации, версия 2",
      status: "ready",
      deadline: "2026-02-05T10:00:00Z",
      to: implementationPlanRoute("p1", "s1", "m1", "pl1"),
    },
  ])

  for (const key of ["task", "action"] as const) {
    const empty = step(steps, key)
    assert.equal(empty.state, "empty")
    assert.equal(empty.emptyText, TRACE_NO_DATA)
    assert.deepEqual(empty.items, [])
    assert.ok(empty.gap)
  }
})

test("след ManagementDecision: sent_at приоритетнее created_at, версии плана сохраняются по порядку", () => {
  const steps = buildManagementDecisionTrace({
    decision: { ...MANAGEMENT_DECISION, status: "sent" },
    plans: [
      { ...PLAN_REF, id: "pl2", version: 3, status: "sent", sent_at: "2026-02-06T09:00:00Z" },
      PLAN_REF,
    ],
  })
  const planStep = step(steps, "plan")
  assert.deepEqual(
    planStep.items.map((item) => item.id),
    ["pl2", "pl1"],
  )
  assert.equal(planStep.items[0].deadline, "2026-02-06T09:00:00Z")
  assert.equal(planStep.items[1].deadline, "2026-02-05T10:00:00Z")
})

test("след ManagementDecision: нет планов / загрузка / ошибка — без выдуманных планов", () => {
  const empty = buildManagementDecisionTrace({
    decision: MANAGEMENT_DECISION,
    plans: [],
  })
  assert.equal(step(empty, "plan").state, "empty")
  assert.equal(step(empty, "plan").emptyText, TRACE_NO_DATA)
  assert.deepEqual(step(empty, "plan").items, [])
  assert.match(step(empty, "plan").gap ?? "", /нет ни одной версии/)

  const loading = buildManagementDecisionTrace({
    decision: MANAGEMENT_DECISION,
    plans: null,
    plansLoading: true,
  })
  assert.equal(step(loading, "plan").emptyText, TRACE_LOADING)
  assert.deepEqual(step(loading, "plan").items, [])

  const failed = buildManagementDecisionTrace({
    decision: MANAGEMENT_DECISION,
    plans: null,
    plansUnavailable: true,
  })
  assert.equal(step(failed, "plan").state, "empty")
  assert.equal(step(failed, "plan").emptyText, TRACE_NO_DATA)
  assert.match(step(failed, "plan").gap ?? "", /Не удалось загрузить/)
})

// ====== План реализации: связь вверх на ManagementDecision ======

const PLAN = {
  id: "pl1",
  management_decision_id: "m1",
  version: 2,
  status: "ready",
  sent_at: null,
  created_at: "2026-02-05T10:00:00Z",
}

test("след плана: родительское решение — реальная ссылка, цель/задача/действие — «нет данных»", () => {
  const steps = buildPlanTrace({
    projectId: "p1",
    stageId: "s1",
    plan: PLAN,
    decision: {
      id: "m1",
      formulation: "Решение этапа",
      status: "approved",
    },
  })
  assertStepOrder(steps)

  const goalStep = step(steps, "goal")
  assert.equal(goalStep.state, "empty")
  assert.equal(goalStep.emptyText, TRACE_NO_DATA)
  assert.deepEqual(goalStep.items, [])
  assert.ok(goalStep.gap)

  const decisionStep = step(steps, "decision")
  assert.equal(decisionStep.state, "linked")
  assert.deepEqual(decisionStep.items, [
    {
      id: "m1",
      title: "Решение этапа",
      status: "approved",
      deadline: null,
      to: managementDecisionRoute("p1", "s1", "m1"),
    },
  ])

  const planStep = step(steps, "plan")
  assert.equal(planStep.state, "current")
  assert.equal(planStep.items[0].id, "pl1")
  assert.equal(planStep.items[0].title, "План реализации, версия 2")
  assert.equal(planStep.items[0].status, "ready")
  assert.equal(planStep.items[0].deadline, "2026-02-05T10:00:00Z")
  assert.equal(
    planStep.items[0].to,
    implementationPlanRoute("p1", "s1", "m1", "pl1"),
  )

  for (const key of ["task", "action"] as const) {
    const empty = step(steps, key)
    assert.equal(empty.state, "empty")
    assert.equal(empty.emptyText, TRACE_NO_DATA)
    assert.deepEqual(empty.items, [])
    assert.ok(empty.gap)
  }
  assert.match(step(steps, "task").gap ?? "", /BacklogItem/)
})

test("след плана без загруженного родителя: ссылка по management_decision_id, имя и статус — null", () => {
  const steps = buildPlanTrace({
    projectId: "p1",
    stageId: "s1",
    plan: PLAN,
    decision: { id: "m-other", formulation: "Чужое решение", status: "verified" },
  })
  const decisionStep = step(steps, "decision")
  assert.equal(decisionStep.state, "linked")
  assert.equal(decisionStep.items[0].id, "m1")
  assert.equal(decisionStep.items[0].title, null)
  assert.equal(decisionStep.items[0].status, null)
  assert.equal(
    decisionStep.items[0].to,
    managementDecisionRoute("p1", "s1", "m1"),
  )
})

// ====== Подписи и даты ======

test("подписи статусов: известные коды переводятся, неизвестные показываются как есть", () => {
  assert.equal(traceStatusLabel("action", "in_progress"), "В работе")
  assert.equal(traceStatusLabel("task", "IN_PROGRESS"), "В работе")
  assert.equal(traceStatusLabel("decision", "accepted"), "Принято")
  assert.equal(traceStatusLabel("decision", "approved"), "Утверждено")
  assert.equal(traceStatusLabel("plan", "draft"), "Черновик")
  assert.equal(traceStatusLabel("plan", "ready"), "Готов к передаче")
  assert.equal(traceStatusLabel("goal", "achieved"), "Достигнута")
  assert.equal(traceStatusLabel("task", "SOMETHING_NEW"), "SOMETHING_NEW")
  assert.equal(traceStatusLabel("action", null), null)
  assert.equal(traceStatusLabel("action", undefined), null)
})

test("даты: пустое значение — честное «нет данных»", () => {
  assert.equal(formatTraceDate(null), TRACE_NO_DATA)
  assert.equal(formatTraceDate(undefined), TRACE_NO_DATA)
  assert.equal(formatTraceDate(""), TRACE_NO_DATA)
  assert.notEqual(formatTraceDate("2026-02-05"), TRACE_NO_DATA)
  assert.equal(formatTraceDate("не дата"), "не дата")
})
