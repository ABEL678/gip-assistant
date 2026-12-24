import assert from "node:assert/strict"
import test from "node:test"

import {
  MANAGEMENT_DECISION_STATUSES,
  buildProjectDecisionFilters,
  decisionCardPath,
  hasActiveDecisionFilters,
  normalizeDecisionStatusFilter,
  normalizeStageFilter,
  projectManagementDecisionsPath,
} from "../src/lib/managementDecisionsList.ts"
import {
  canEditDecisionDraft,
  canManageDecisionTransitions,
} from "../src/lib/managementActions.ts"

// ---------------------------------------------------------------------------
// G-B08: проектный список ManagementDecision — фильтры, ссылки, роли
// ---------------------------------------------------------------------------

const STAGE_ID = "22222222-2222-4222-8222-222222222222"
const DECISION_ID = "33333333-3333-4333-8333-333333333333"

test("G-B08 список: статусы совпадают с ManagementDecisionStatus backend (5 шагов)", () => {
  assert.deepEqual(MANAGEMENT_DECISION_STATUSES, [
    "proposed",
    "approved",
    "sent",
    "implemented",
    "verified",
  ])
  for (const status of MANAGEMENT_DECISION_STATUSES) {
    assert.equal(normalizeDecisionStatusFilter(status), status)
    assert.equal(normalizeDecisionStatusFilter(` ${status} `), status)
  }
})

test("G-B08 список: неизвестный/пустой статус не уходит фильтром (без подмены)", () => {
  for (const raw of [null, undefined, "", "   ", "draft", "PROPOSED", "all"]) {
    assert.equal(normalizeDecisionStatusFilter(raw), undefined, String(raw))
  }
})

test("G-B08 список: фильтры строятся только из заданных значений", () => {
  assert.deepEqual(buildProjectDecisionFilters(null, null), {})
  assert.deepEqual(buildProjectDecisionFilters("", "   "), {})
  assert.deepEqual(buildProjectDecisionFilters("bogus", "  "), {})
  assert.deepEqual(buildProjectDecisionFilters("approved", null), {
    status: "approved",
  })
  assert.deepEqual(buildProjectDecisionFilters(null, ` ${STAGE_ID} `), {
    release_stage_id: STAGE_ID,
  })
  assert.deepEqual(buildProjectDecisionFilters("sent", STAGE_ID), {
    status: "sent",
    release_stage_id: STAGE_ID,
  })
  assert.equal(normalizeStageFilter("  "), undefined)
  assert.equal(normalizeStageFilter(STAGE_ID), STAGE_ID)
  assert.equal("status" in buildProjectDecisionFilters("", STAGE_ID), false)
  assert.equal(
    "release_stage_id" in buildProjectDecisionFilters("proposed", ""),
    false,
  )
})

test("G-B08 список: активные фильтры определяются по статусу или этапу", () => {
  assert.equal(hasActiveDecisionFilters({}), false)
  assert.equal(hasActiveDecisionFilters({ status: "proposed" }), true)
  assert.equal(hasActiveDecisionFilters({ release_stage_id: STAGE_ID }), true)
})

test("G-B08 список: ссылка на карточку ведёт на этап с ?decision=<id>", () => {
  assert.equal(
    decisionCardPath("p1", { id: DECISION_ID, release_stage_id: STAGE_ID }),
    `/projects/p1/stages/${STAGE_ID}?decision=${DECISION_ID}`,
  )
  assert.equal(
    decisionCardPath("p 1/x", {
      id: "d&1",
      release_stage_id: "s?2",
    }),
    "/projects/p%201%2Fx/stages/s%3F2?decision=d%261",
  )
  assert.equal(projectManagementDecisionsPath("p1"), "/projects/p1/management-decisions")
  assert.equal(
    projectManagementDecisionsPath("p 1/x"),
    "/projects/p%201%2Fx/management-decisions",
  )
})

test("G-B08 список: создание черновика — 4 роли записи, OBSERVER/неизвестные — чтение", () => {
  for (const role of ["GIP", "GROUP_LEAD", "ORG_HEAD", "ADMIN"]) {
    assert.equal(canEditDecisionDraft(role), true, role)
  }
  for (const role of ["OBSERVER", "gip", "admin", "", null, undefined]) {
    assert.equal(canEditDecisionDraft(role), false, String(role))
  }
})

test("G-B08 список: переходы и план в карточке — по-прежнему только GIP/ADMIN", () => {
  for (const role of ["GIP", "ADMIN"]) {
    assert.equal(canManageDecisionTransitions(role), true, role)
  }
  for (const role of ["GROUP_LEAD", "ORG_HEAD", "OBSERVER", "", null, undefined]) {
    assert.equal(canManageDecisionTransitions(role), false, String(role))
  }
})
