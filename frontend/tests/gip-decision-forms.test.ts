import assert from "node:assert/strict"
import test from "node:test"

import {
  canEditDecisionDraft,
  canEditImplementationPlan,
} from "../src/lib/managementActions.ts"
import {
  buildDecisionDraftCreate,
  buildDecisionDraftPatch,
  buildPlanItemPatch,
  buildPlanPatch,
  decisionDraftInputFrom,
  EMPTY_DECISION_DRAFT_INPUT,
  planItemInputFrom,
} from "../src/lib/gipDecisionForms.ts"
import { gipApiPaths } from "../src/lib/gipApiPaths.ts"

// ---------------------------------------------------------------------------
// Ролевые гейты G-B08 (backend: release_stages.py + ROLE_OPERATIONS)
// ---------------------------------------------------------------------------

test("G-B08: черновик решения создают/правят роли записи (CREATE/UPDATE), OBSERVER — нет", () => {
  for (const role of ["GIP", "GROUP_LEAD", "ORG_HEAD", "ADMIN"]) {
    assert.equal(canEditDecisionDraft(role), true, role)
  }
  for (const role of ["OBSERVER", "gip", "", "MANAGER", null, undefined]) {
    assert.equal(canEditDecisionDraft(role), false, String(role))
  }
})

test("G-B08: план и строки правит только GIP/ADMIN при решении approved и плане draft/ready", () => {
  for (const role of ["GIP", "ADMIN"]) {
    assert.equal(canEditImplementationPlan(role, "approved", "draft"), true, role)
    assert.equal(canEditImplementationPlan(role, "approved", "ready"), true, role)
    for (const decisionStatus of [
      "proposed",
      "sent",
      "implemented",
      "verified",
      "unknown",
      null,
      undefined,
    ]) {
      assert.equal(
        canEditImplementationPlan(role, decisionStatus, "draft"),
        false,
        `${role}/${String(decisionStatus)}`,
      )
    }
    for (const planStatus of ["sent", "failed", "draft ", "", null, undefined]) {
      assert.equal(
        canEditImplementationPlan(role, "approved", planStatus),
        false,
        `${role}/${String(planStatus)}`,
      )
    }
  }
  for (const role of [
    "ORG_HEAD",
    "GROUP_LEAD",
    "OBSERVER",
    "gip",
    "",
    null,
    undefined,
  ]) {
    assert.equal(
      canEditImplementationPlan(role, "approved", "draft"),
      false,
      String(role),
    )
    assert.equal(
      canEditImplementationPlan(role, "approved", "ready"),
      false,
      String(role),
    )
  }
})

// ---------------------------------------------------------------------------
// Черновик решения: POST / PATCH
// ---------------------------------------------------------------------------

const STAGE_ID = "11111111-1111-1111-1111-111111111111"

test("черновик: POST собирает ManagementDecisionCreateIn, чистит пробелы и не шлёт status/proposal_id", () => {
  const built = buildDecisionDraftCreate(STAGE_ID, {
    formulation: "  Принять проектное решение по разделу  ",
    rationale: "  Обоснование из среза  ",
    basis: "rule",
    basis_ref: "  П-01  ",
    reason: "   ",
  })
  assert.equal(built.ok, true)
  if (!built.ok) return
  assert.deepEqual(built.payload, {
    release_stage_id: STAGE_ID,
    formulation: "Принять проектное решение по разделу",
    basis: "rule",
    rationale: "Обоснование из среза",
    basis_ref: "П-01",
  })
  assert.deepEqual(Object.keys(built.payload).sort(), [
    "basis",
    "basis_ref",
    "formulation",
    "rationale",
    "release_stage_id",
  ])
  assert.equal("status" in built.payload, false)
  assert.equal("proposal_id" in built.payload, false)
  assert.equal("reason" in built.payload, false)
})

test("черновик: POST с причиной и пустыми необязательными полями", () => {
  const built = buildDecisionDraftCreate(STAGE_ID, {
    formulation: "Десять симв.",
    rationale: "   ",
    basis: "llm_proposal",
    basis_ref: "",
    reason: "  Из заседания штаба  ",
  })
  assert.equal(built.ok, true)
  if (!built.ok) return
  assert.deepEqual(built.payload, {
    release_stage_id: STAGE_ID,
    formulation: "Десять симв.",
    basis: "llm_proposal",
    rationale: null,
    basis_ref: null,
    reason: "Из заседания штаба",
  })
})

test("черновик: POST отклоняет пустой этап, короткую/длинную формулировку и неизвестное основание", () => {
  const valid = {
    formulation: "Достаточно длинная формулировка",
    rationale: "",
    basis: "rule",
    basis_ref: "",
    reason: "",
  }
  assert.equal(buildDecisionDraftCreate("   ", valid).ok, false)
  assert.equal(
    buildDecisionDraftCreate(STAGE_ID, { ...valid, formulation: "коротко" }).ok,
    false,
  )
  assert.equal(
    buildDecisionDraftCreate(STAGE_ID, {
      ...valid,
      formulation: "я".repeat(1001),
    }).ok,
    false,
  )
  assert.equal(
    buildDecisionDraftCreate(STAGE_ID, { ...valid, basis: "" }).ok,
    false,
  )
  assert.equal(
    buildDecisionDraftCreate(STAGE_ID, { ...valid, basis: "manual" }).ok,
    false,
  )
  const boundary = buildDecisionDraftCreate(STAGE_ID, {
    ...valid,
    formulation: "я".repeat(1000),
  })
  assert.equal(boundary.ok, true)
})

test("черновик: POST ограничивает rationale/basis_ref/reason как backend DTO", () => {
  const valid = {
    formulation: "Достаточно длинная формулировка",
    rationale: "",
    basis: "bi_slice",
    basis_ref: "",
    reason: "",
  }
  assert.equal(
    buildDecisionDraftCreate(STAGE_ID, { ...valid, rationale: "я".repeat(4001) })
      .ok,
    false,
  )
  assert.equal(
    buildDecisionDraftCreate(STAGE_ID, { ...valid, basis_ref: "я".repeat(301) })
      .ok,
    false,
  )
  assert.equal(
    buildDecisionDraftCreate(STAGE_ID, { ...valid, reason: "я".repeat(2001) }).ok,
    false,
  )
  assert.equal(
    buildDecisionDraftCreate(STAGE_ID, { ...valid, rationale: "я".repeat(4000) })
      .ok,
    true,
  )
  assert.equal(
    buildDecisionDraftCreate(STAGE_ID, { ...valid, basis_ref: "я".repeat(300) })
      .ok,
    true,
  )
})

const ORIGINAL_DECISION = {
  formulation: "Исходная формулировка решения",
  rationale: "Старое обоснование",
  basis: "rule" as const,
  basis_ref: "П-01",
}

test("черновик: PATCH без изменений возвращает null (запрос не нужен), даже если указана причина", () => {
  const built = buildDecisionDraftPatch(ORIGINAL_DECISION, {
    formulation: `  ${ORIGINAL_DECISION.formulation}  `,
    rationale: ` ${ORIGINAL_DECISION.rationale} `,
    basis: "rule",
    basis_ref: ` ${ORIGINAL_DECISION.basis_ref} `,
    reason: "комментарий без изменений",
  })
  assert.deepEqual(built, { ok: true, payload: null })
})

test("черновик: PATCH шлёт только изменённые поля; очистка rationale/basis_ref — явный null", () => {
  const built = buildDecisionDraftPatch(ORIGINAL_DECISION, {
    formulation: "  Новая формулировка решения  ",
    rationale: "   ",
    basis: "llm_proposal",
    basis_ref: "",
    reason: "  Уточнили по замечаниям  ",
  })
  assert.equal(built.ok, true)
  if (!built.ok) return
  assert.deepEqual(built.payload, {
    formulation: "Новая формулировка решения",
    rationale: null,
    basis: "llm_proposal",
    basis_ref: null,
    reason: "Уточнили по замечаниям",
  })
  assert.equal("status" in (built.payload ?? {}), false)
})

test("черновик: PATCH одного поля не тащит остальные и reason", () => {
  const built = buildDecisionDraftPatch(ORIGINAL_DECISION, {
    ...decisionDraftInputFrom(ORIGINAL_DECISION),
    rationale: "Новое обоснование",
  })
  assert.equal(built.ok, true)
  if (!built.ok) return
  assert.deepEqual(built.payload, { rationale: "Новое обоснование" })
})

test("черновик: PATCH не шлёт null для basis_ref/rationale, если они и так пусты", () => {
  const original = { ...ORIGINAL_DECISION, rationale: null, basis_ref: null }
  const built = buildDecisionDraftPatch(original, {
    ...decisionDraftInputFrom(original),
    reason: "без правок",
  })
  assert.deepEqual(built, { ok: true, payload: null })
})

test("черновик: PATCH валидирует поля до запроса", () => {
  const input = decisionDraftInputFrom(ORIGINAL_DECISION)
  assert.equal(
    buildDecisionDraftPatch(ORIGINAL_DECISION, { ...input, formulation: "мало" })
      .ok,
    false,
  )
  assert.equal(
    buildDecisionDraftPatch(ORIGINAL_DECISION, { ...input, basis: "" }).ok,
    false,
  )
  assert.equal(
    buildDecisionDraftPatch(ORIGINAL_DECISION, {
      ...input,
      rationale: "я".repeat(4001),
    }).ok,
    false,
  )
  assert.equal(
    buildDecisionDraftPatch(ORIGINAL_DECISION, {
      ...input,
      basis_ref: "я".repeat(301),
    }).ok,
    false,
  )
  assert.equal(
    buildDecisionDraftPatch(ORIGINAL_DECISION, {
      ...input,
      formulation: "Изменённая формулировка",
      reason: "я".repeat(2001),
    }).ok,
    false,
  )
})

test("черновик: пустая форма создания и начальные значения правки", () => {
  assert.equal(EMPTY_DECISION_DRAFT_INPUT.basis, "")
  assert.equal(
    buildDecisionDraftCreate(STAGE_ID, EMPTY_DECISION_DRAFT_INPUT).ok,
    false,
  )
  assert.deepEqual(decisionDraftInputFrom(ORIGINAL_DECISION), {
    formulation: ORIGINAL_DECISION.formulation,
    rationale: ORIGINAL_DECISION.rationale,
    basis: "rule",
    basis_ref: ORIGINAL_DECISION.basis_ref,
    reason: "",
  })
  assert.deepEqual(
    decisionDraftInputFrom({
      ...ORIGINAL_DECISION,
      rationale: null,
      basis_ref: null,
    }),
    {
      formulation: ORIGINAL_DECISION.formulation,
      rationale: "",
      basis: "rule",
      basis_ref: "",
      reason: "",
    },
  )
})

// ---------------------------------------------------------------------------
// План: PATCH payload_version
// ---------------------------------------------------------------------------

test("план: PATCH без изменений payload_version возвращает null", () => {
  assert.deepEqual(
    buildPlanPatch(
      { payload_version: "K1_SCHEMA" },
      { payload_version: "  K1_SCHEMA  ", reason: "без правок" },
    ),
    { ok: true, payload: null },
  )
})

test("план: PATCH шлёт только payload_version и необязательный reason", () => {
  assert.deepEqual(
    buildPlanPatch(
      { payload_version: "K1_SCHEMA" },
      { payload_version: "  K1_SCHEMA_V2  ", reason: "  Переход на новую схему  " },
    ),
    {
      ok: true,
      payload: {
        payload_version: "K1_SCHEMA_V2",
        reason: "Переход на новую схему",
      },
    },
  )
  assert.deepEqual(
    buildPlanPatch(
      { payload_version: "K1_SCHEMA" },
      { payload_version: "K1_SCHEMA_V2", reason: "   " },
    ),
    { ok: true, payload: { payload_version: "K1_SCHEMA_V2" } },
  )
})

test("план: PATCH валидирует payload_version (1–50) и reason (≤2000)", () => {
  assert.equal(
    buildPlanPatch(
      { payload_version: "K1_SCHEMA" },
      { payload_version: "   ", reason: "" },
    ).ok,
    false,
  )
  assert.equal(
    buildPlanPatch(
      { payload_version: "K1_SCHEMA" },
      { payload_version: "я".repeat(51), reason: "" },
    ).ok,
    false,
  )
  assert.equal(
    buildPlanPatch(
      { payload_version: "K1_SCHEMA" },
      { payload_version: "я".repeat(50), reason: "" },
    ).ok,
    true,
  )
  assert.equal(
    buildPlanPatch(
      { payload_version: "K1_SCHEMA" },
      { payload_version: "K1_SCHEMA_V2", reason: "я".repeat(2001) },
    ).ok,
    false,
  )
})

// ---------------------------------------------------------------------------
// Строка плана: PATCH items/{item_id}
// ---------------------------------------------------------------------------

const ORIGINAL_ITEM = {
  plan_start_date: "2026-01-10",
  plan_end_date: "2026-01-20",
  man_hours: "12.50",
  dod_criteria: ["Акт подписан", "Раздел передан"],
  priority: 2,
  order_index: 1,
}

test("строка плана: начальные значения формы и round-trip без изменений → null", () => {
  const initial = planItemInputFrom(ORIGINAL_ITEM)
  assert.deepEqual(initial, {
    plan_start_date: "2026-01-10",
    plan_end_date: "2026-01-20",
    man_hours: "12.50",
    dod_criteria: "Акт подписан\nРаздел передан",
    priority: "2",
    order_index: "1",
    reason: "",
  })
  assert.deepEqual(
    buildPlanItemPatch(ORIGINAL_ITEM, { ...initial, reason: "без правок" }),
    { ok: true, payload: null },
  )
  assert.deepEqual(
    buildPlanItemPatch(ORIGINAL_ITEM, {
      plan_start_date: "2026-01-10",
      plan_end_date: "2026-01-20",
      man_hours: "12.5",
      dod_criteria: "  Акт подписан \n\n Раздел передан  ",
      priority: "2",
      order_index: " 1 ",
      reason: "",
    }),
    { ok: true, payload: null },
  )
})

test("строка плана: PATCH изменённых полей — точный DTO, priority=null при снятии", () => {
  const built = buildPlanItemPatch(ORIGINAL_ITEM, {
    plan_start_date: "2026-02-01",
    plan_end_date: "2026-02-15",
    man_hours: "8,5",
    dod_criteria: "Новый критерий\n\n Второй критерий ",
    priority: "",
    order_index: "3",
    reason: "  Перенос сроков  ",
  })
  assert.equal(built.ok, true)
  if (!built.ok) return
  assert.deepEqual(built.payload, {
    plan_start_date: "2026-02-01",
    plan_end_date: "2026-02-15",
    man_hours: 8.5,
    dod_criteria: ["Новый критерий", "Второй критерий"],
    priority: null,
    order_index: 3,
    reason: "Перенос сроков",
  })
  assert.equal("backlog_item_id" in (built.payload ?? {}), false)
  assert.equal("implementation_plan_id" in (built.payload ?? {}), false)
  assert.equal("status" in (built.payload ?? {}), false)
})

test("строка плана: PATCH шлёт только изменённые поля", () => {
  const initial = planItemInputFrom(ORIGINAL_ITEM)
  const hours = buildPlanItemPatch(ORIGINAL_ITEM, {
    ...initial,
    man_hours: "13",
  })
  assert.deepEqual(hours, { ok: true, payload: { man_hours: 13 } })
  const order = buildPlanItemPatch(ORIGINAL_ITEM, {
    ...initial,
    order_index: "0",
  })
  assert.deepEqual(order, { ok: true, payload: { order_index: 0 } })
  const priority = buildPlanItemPatch(
    { ...ORIGINAL_ITEM, priority: null },
    { ...initial, priority: "5" },
  )
  assert.deepEqual(priority, { ok: true, payload: { priority: 5 } })
  const dod = buildPlanItemPatch(ORIGINAL_ITEM, {
    ...initial,
    dod_criteria: "Акт подписан\nРаздел передан\nДокументация сдана",
  })
  assert.deepEqual(dod, {
    ok: true,
    payload: { dod_criteria: ["Акт подписан", "Раздел передан", "Документация сдана"] },
  })
  const dates = buildPlanItemPatch(ORIGINAL_ITEM, {
    ...initial,
    plan_end_date: "2026-01-25",
  })
  assert.deepEqual(dates, { ok: true, payload: { plan_end_date: "2026-01-25" } })
})

test("строка плана: PATCH считает равные часы (number/string) неизменёнными", () => {
  const built = buildPlanItemPatch(
    { ...ORIGINAL_ITEM, man_hours: 12 },
    { ...planItemInputFrom(ORIGINAL_ITEM), man_hours: "12.0" },
  )
  assert.deepEqual(built, { ok: true, payload: null })
})

test("строка плана: PATCH валидирует даты, часы, DoD, приоритет, порядок и reason", () => {
  const initial = planItemInputFrom(ORIGINAL_ITEM)
  const cases: Array<[string, Record<string, string>]> = [
    ["несуществующая дата", { plan_start_date: "2026-02-30" }],
    ["дата не ISO", { plan_start_date: "01.02.2026" }],
    ["начало позже окончания", { plan_start_date: "2026-03-01" }],
    ["часы 0", { man_hours: "0" }],
    ["часы отрицательные", { man_hours: "-2" }],
    ["часы не число", { man_hours: "abc" }],
    ["часы пустые", { man_hours: "   " }],
    ["DoD пуст", { dod_criteria: " \n \n " }],
    ["приоритет 0", { priority: "0" }],
    ["приоритет 6", { priority: "6" }],
    ["приоритет дробный", { priority: "2.5" }],
    ["приоритет не число", { priority: "high" }],
    ["порядок отрицательный", { order_index: "-1" }],
    ["порядок дробный", { order_index: "1.5" }],
    ["порядок пустой", { order_index: "" }],
    ["reason длиннее 2000", { reason: "я".repeat(2001) }],
  ]
  for (const [name, patch] of cases) {
    const built = buildPlanItemPatch(ORIGINAL_ITEM, { ...initial, ...patch })
    assert.equal(built.ok, false, name)
  }
  const boundary = buildPlanItemPatch(ORIGINAL_ITEM, {
    ...initial,
    plan_start_date: "2026-01-20",
    plan_end_date: "2026-01-20",
    man_hours: "0,5",
    priority: "5",
    dod_criteria: "Один критерий",
  })
  assert.equal(boundary.ok, true)
})

// ---------------------------------------------------------------------------
// Пути G-B08 (baseURL apiClient = "/api", префикс /api в путях не дублируется)
// ---------------------------------------------------------------------------

test("G-B08: пути API совпадают с backend-маршрутами (без двойного /api)", () => {
  const paths = [
    gipApiPaths.projectDecisions("p1"),
    gipApiPaths.decisionDraft("p1", "d1"),
    gipApiPaths.decisionPlans("p1", "d1"),
    gipApiPaths.plan("p1", "pl1"),
    gipApiPaths.planReady("p1", "pl1"),
    gipApiPaths.planItems("p1", "pl1"),
    gipApiPaths.planItem("p1", "pl1", "it1"),
  ]
  assert.deepEqual(paths, [
    "/projects/p1/management-decisions",
    "/projects/p1/management-decisions/d1",
    "/projects/p1/management-decisions/d1/implementation-plans",
    "/projects/p1/implementation-plans/pl1",
    "/projects/p1/implementation-plans/pl1/ready",
    "/projects/p1/implementation-plans/pl1/items",
    "/projects/p1/implementation-plans/pl1/items/it1",
  ])
  for (const path of paths) {
    assert.equal(path.startsWith("/api"), false, path)
  }
})
