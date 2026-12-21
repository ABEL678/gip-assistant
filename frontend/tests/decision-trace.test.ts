import assert from "node:assert/strict"
import test from "node:test"

import {
  formatActor,
  formatDecisionTimestamp,
  isRejectedProposal,
} from "../src/lib/decisionTrace.ts"
import {
  canDecideEscalation,
  canWrite,
} from "../src/lib/permissions.ts"

// G-F01: подтверждать/отклонять эскалацию RFI-агента могут только ГИП/ADMIN.
test("эскалацию подтверждают только GIP и ADMIN", () => {
  assert.equal(canDecideEscalation("GIP"), true)
  assert.equal(canDecideEscalation("ADMIN"), true)
  assert.equal(canDecideEscalation("ORG_HEAD"), false)
  assert.equal(canDecideEscalation("GROUP_LEAD"), false)
  assert.equal(canDecideEscalation("OBSERVER"), false)
  assert.equal(canDecideEscalation(null), false)
  assert.equal(canDecideEscalation(undefined), false)
  assert.equal(canDecideEscalation("gip"), false)
})

test("запуск анализа по-прежнему шире подтверждения (не OBSERVER)", () => {
  assert.equal(canWrite("GIP"), true)
  assert.equal(canWrite("ORG_HEAD"), true)
  assert.equal(canWrite("GROUP_LEAD"), true)
  assert.equal(canWrite("ADMIN"), true)
  assert.equal(canWrite("OBSERVER"), false)
  assert.equal(canWrite(null), false)
})

// G-F06: серверный статус предложения — единственный источник «отклонено».
test("отклонённым считается только серверный status=rejected", () => {
  assert.equal(isRejectedProposal({ status: "rejected" }), true)
  assert.equal(isRejectedProposal({ status: "active" }), false)
  assert.equal(isRejectedProposal({ status: null }), false)
  assert.equal(isRejectedProposal(null), false)
})

test("актор показывается как UUID из контракта, без выдуманного имени", () => {
  assert.equal(formatActor(null), "нет данных")
  assert.equal(formatActor(undefined), "нет данных")
  assert.equal(formatActor("u-1"), "u-1")
  assert.equal(formatActor("u-1", "GIP"), "u-1 (роль GIP)")
  assert.equal(formatActor("u-1", null), "u-1")
})

test("отсутствующее время — прочерк, мусор не роняет форматтер", () => {
  assert.equal(formatDecisionTimestamp(null), "—")
  assert.equal(formatDecisionTimestamp(undefined), "—")
  assert.equal(formatDecisionTimestamp(""), "—")
  assert.equal(formatDecisionTimestamp("не дата"), "не дата")
  assert.match(
    formatDecisionTimestamp("2026-12-01T10:15:00Z"),
    /^\d{2}\.\d{2}\.\d{4}/,
  )
})
