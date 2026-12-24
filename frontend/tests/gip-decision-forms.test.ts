import assert from "node:assert/strict"
import test from "node:test"

import {
  canEditDecisionDraft,
  canEditImplementationPlan,
} from "../src/lib/managementActions.ts"
import {
  buildDecisionDraftCreate,
  buildDecisionDraftPatch,
  buildPlanItemCreate,
  buildPlanItemPatch,
  buildPlanPatch,
  decisionDraftInputFrom,
  EMPTY_DECISION_DRAFT_INPUT,
  formatDecisionDraftFailure,
  isUuid,
  MANUAL_PROPOSAL_OPTION,
  planItemInputFrom,
  proposalOptionLabel,
  proposalSelectValue,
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

test("черновик: POST собирает ManagementDecisionCreateIn, чистит пробелы и не шлёт status", () => {
  const built = buildDecisionDraftCreate(STAGE_ID, {
    formulation: "  Принять проектное решение по разделу  ",
    rationale: "  Обоснование из среза  ",
    basis: "rule",
    basis_ref: "  П-01  ",
    reason: "   ",
    proposal_id: "",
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
    proposal_id: "",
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
      proposal_id: "",
    },
  )
})

// ---------------------------------------------------------------------------
// Черновик решения: proposal_id (POST только при выборе; PATCH не принимает)
// ---------------------------------------------------------------------------

const PROPOSAL_ID = "3f2c1a9e-7b4d-4c8a-9e21-5d6f7a8b9c0d"
const OTHER_PROPOSAL_ID = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"

test("черновик: proposal_id выбран из списка — уходит в POST без искажения ручного ввода", () => {
  const input = {
    ...EMPTY_DECISION_DRAFT_INPUT,
    formulation: "  Ручная формулировка остаётся как введена  ",
    rationale: "  Ручное обоснование  ",
    basis: "llm_proposal",
    proposal_id: `  ${PROPOSAL_ID}  `,
  }
  const built = buildDecisionDraftCreate(STAGE_ID, input)
  assert.equal(built.ok, true)
  if (!built.ok) return
  assert.deepEqual(built.payload, {
    release_stage_id: STAGE_ID,
    formulation: "Ручная формулировка остаётся как введена",
    basis: "llm_proposal",
    rationale: "Ручное обоснование",
    basis_ref: null,
    proposal_id: PROPOSAL_ID,
  })
  assert.equal("status" in built.payload, false)
})

test("черновик: пустой/пробельный proposal_id не отправляется; не-UUID отклоняется до запроса", () => {
  const base = {
    ...EMPTY_DECISION_DRAFT_INPUT,
    formulation: "Достаточно длинная формулировка",
    basis: "rule",
  }
  for (const proposalId of ["", "   "]) {
    const built = buildDecisionDraftCreate(STAGE_ID, {
      ...base,
      proposal_id: proposalId,
    })
    assert.equal(built.ok, true)
    if (built.ok) assert.equal("proposal_id" in built.payload, false)
  }
  for (const proposalId of [
    "not-a-uuid",
    "3f2c1a9e7b4d4c8a9e215d6f7a8b9c0d",
    `${PROPOSAL_ID}-extra`,
    "zzzzzzzz-zzzz-zzzz-zzzz-zzzzzzzzzzzz",
  ]) {
    const built = buildDecisionDraftCreate(STAGE_ID, {
      ...base,
      proposal_id: proposalId,
    })
    assert.equal(built.ok, false, proposalId)
  }
})

test("черновик: PATCH не отправляет proposal_id и не считает его изменением", () => {
  const withProposal = decisionDraftInputFrom({
    ...ORIGINAL_DECISION,
    rationale: null,
    basis_ref: null,
  })
  const built = buildDecisionDraftPatch(
    { ...ORIGINAL_DECISION, rationale: null, basis_ref: null },
    { ...withProposal, proposal_id: OTHER_PROPOSAL_ID, reason: "без правок" },
  )
  assert.deepEqual(built, { ok: true, payload: null })
  const changed = buildDecisionDraftPatch(ORIGINAL_DECISION, {
    ...decisionDraftInputFrom(ORIGINAL_DECISION),
    proposal_id: OTHER_PROPOSAL_ID,
    rationale: "Новое обоснование",
  })
  assert.equal(changed.ok, true)
  if (!changed.ok) return
  assert.deepEqual(changed.payload, { rationale: "Новое обоснование" })
  assert.equal("proposal_id" in (changed.payload ?? {}), false)
})

test("черновик: isUuid и выбор предложения из фактического списка (активные/неизвестный→вручную)", () => {
  assert.equal(isUuid(PROPOSAL_ID), true)
  assert.equal(isUuid(PROPOSAL_ID.toUpperCase()), true)
  assert.equal(isUuid(" "), false)
  const proposals = [{ id: PROPOSAL_ID }, { id: OTHER_PROPOSAL_ID }]
  assert.equal(proposalSelectValue("", proposals), "")
  assert.equal(proposalSelectValue("   ", proposals), "")
  assert.equal(proposalSelectValue(PROPOSAL_ID, proposals), PROPOSAL_ID)
  assert.equal(
    proposalSelectValue(` ${PROPOSAL_ID} `, proposals),
    PROPOSAL_ID,
  )
  assert.equal(
    proposalSelectValue("11111111-2222-4333-8444-555555555555", proposals),
    MANUAL_PROPOSAL_OPTION,
  )
  assert.equal(
    proposalSelectValue(PROPOSAL_ID, []),
    MANUAL_PROPOSAL_OPTION,
  )
  assert.equal(
    proposalOptionLabel({ id: PROPOSAL_ID, formulation: "Решение из цели" }),
    "Решение из цели — 3f2c1a9e…",
  )
})

test("черновик: 404 при выбранном предложении объясняет чужое/несуществующее предложение", () => {
  const failure = formatDecisionDraftFailure(
    404,
    "предложение решения 3f2c1a9e не найдено в проекте p1",
    "Не удалось создать черновик решения",
    true,
  )
  assert.equal(failure.conflict, false)
  assert.match(failure.message, /Предложение-источник не найдено \(404\)/)
  assert.match(failure.message, /не найдено в проекте p1/)
  assert.match(failure.message, /Черновик не создан/)
  // Без proposal_id 404 обрабатывается общей веткой; 409/403 — как раньше.
  const plain404 = formatDecisionDraftFailure(404, null, "fallback", false)
  assert.match(plain404.message, /^Объект не найден \(404\)/)
  assert.equal(plain404.conflict, false)
  const conflict = formatDecisionDraftFailure(
    409,
    "Предложение решения отклонено — создать по нему черновик нельзя",
    "fallback",
    true,
  )
  assert.equal(conflict.conflict, true)
  assert.match(conflict.message, /Конфликт состояния \(409\)/)
  const forbidden = formatDecisionDraftFailure(403, null, "fallback", true)
  assert.match(forbidden.message, /Недостаточно прав \(403\)/)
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
// Строка плана: POST items (priority 1–5 | null, order_index ≥ 0)
// ---------------------------------------------------------------------------

const NEW_PLAN_ITEM_BASE = {
  backlog_item_id: "44444444-4444-4444-8444-444444444444",
  plan_start_date: "2026-02-01",
  plan_end_date: "2026-02-10",
  man_hours: "8,5",
  dod_criteria: "Акт подписан\n\n Раздел передан ",
  priority: "",
  order_index: "0",
  reason: "",
}

test("строка плана: POST по умолчанию шлёт priority=null и order_index=0 (как дефолты DTO)", () => {
  const built = buildPlanItemCreate(NEW_PLAN_ITEM_BASE)
  assert.equal(built.ok, true)
  if (!built.ok) return
  assert.deepEqual(built.payload, {
    backlog_item_id: NEW_PLAN_ITEM_BASE.backlog_item_id,
    plan_start_date: "2026-02-01",
    plan_end_date: "2026-02-10",
    man_hours: 8.5,
    dod_criteria: ["Акт подписан", "Раздел передан"],
    priority: null,
    order_index: 0,
  })
  for (const forbidden of [
    "status",
    "id",
    "implementation_plan_id",
    "created_at",
    "updated_at",
    "reason",
  ]) {
    assert.equal(forbidden in built.payload, false, forbidden)
  }
})

test("строка плана: POST передаёт выбранные priority и order_index и основание", () => {
  const built = buildPlanItemCreate({
    ...NEW_PLAN_ITEM_BASE,
    backlog_item_id: `  ${NEW_PLAN_ITEM_BASE.backlog_item_id}  `,
    priority: " 3 ",
    order_index: " 7 ",
    reason: "  Плановая оценка  ",
  })
  assert.equal(built.ok, true)
  if (!built.ok) return
  assert.deepEqual(built.payload, {
    backlog_item_id: NEW_PLAN_ITEM_BASE.backlog_item_id,
    plan_start_date: "2026-02-01",
    plan_end_date: "2026-02-10",
    man_hours: 8.5,
    dod_criteria: ["Акт подписан", "Раздел передан"],
    priority: 3,
    order_index: 7,
    reason: "Плановая оценка",
  })
})

test("строка плана: POST принимает границы priority 1/5 и order_index 0/большой", () => {
  for (const [priority, order] of [
    ["1", "0"],
    ["5", "10"],
    ["5", "9007199254740991"],
  ] as const) {
    const built = buildPlanItemCreate({
      ...NEW_PLAN_ITEM_BASE,
      priority,
      order_index: order,
    })
    assert.equal(built.ok, true, `${priority}/${order}`)
    if (built.ok) {
      assert.equal(built.payload.priority, Number(priority))
      assert.equal(built.payload.order_index, Number(order))
    }
  }
})

test("строка плана: POST отклоняет пустой состав, неверные priority/order_index, даты, часы, DoD, reason", () => {
  const cases: Array<[string, Record<string, string>]> = [
    ["элемент состава пуст", { backlog_item_id: "   " }],
    ["приоритет 0", { priority: "0" }],
    ["приоритет 6", { priority: "6" }],
    ["приоритет отрицательный", { priority: "-1" }],
    ["приоритет дробный", { priority: "2.5" }],
    ["приоритет не число", { priority: "high" }],
    ["порядок отрицательный", { order_index: "-1" }],
    ["порядок дробный", { order_index: "1.5" }],
    ["порядок пустой", { order_index: "" }],
    ["порядок не число", { order_index: "abc" }],
    ["порядок вне safe integer", { order_index: "9007199254740992" }],
    ["несуществующая дата", { plan_start_date: "2026-02-30" }],
    ["начало позже окончания", { plan_start_date: "2026-03-01" }],
    ["часы 0", { man_hours: "0" }],
    ["часы отрицательные", { man_hours: "-2" }],
    ["часы не число", { man_hours: "abc" }],
    ["DoD пуст", { dod_criteria: " \n \n " }],
    ["reason длиннее 2000", { reason: "я".repeat(2001) }],
  ]
  for (const [name, patch] of cases) {
    const built = buildPlanItemCreate({ ...NEW_PLAN_ITEM_BASE, ...patch })
    assert.equal(built.ok, false, name)
  }
  const minusZero = buildPlanItemCreate({
    ...NEW_PLAN_ITEM_BASE,
    priority: "",
    order_index: "-0",
  })
  assert.equal(minusZero.ok, false)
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
