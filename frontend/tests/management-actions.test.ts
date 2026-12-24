import assert from "node:assert/strict"
import test from "node:test"

import {
  buildDecisionHistory,
  canApproveProposal,
  canEscalateRfi,
  canManageDecisionTransitions,
  canMarkPlanReady,
  decisionTransitionSpec,
  describeDecisionTransition,
  describePlanTransition,
  describeProposalApproval,
  describeTransitionResult,
  formatActionFailure,
  managementStatusLabel,
  nextDecisionTransition,
  planStatusLabel,
  proposalRuleLabel,
} from "../src/lib/managementActions.ts"

// G-F04: права сверены с backend.
// ManagementDecision transitions + план — require_gip_or_admin (GIP/ADMIN);
// легаси-флаг is_admin права не даёт (User.is_administrator смотрит только роль).
test("переходы решения доступны только GIP и ADMIN", () => {
  assert.equal(canManageDecisionTransitions("GIP"), true)
  assert.equal(canManageDecisionTransitions("ADMIN"), true)
  assert.equal(canManageDecisionTransitions("ORG_HEAD"), false)
  assert.equal(canManageDecisionTransitions("GROUP_LEAD"), false)
  assert.equal(canManageDecisionTransitions("OBSERVER"), false)
  assert.equal(canManageDecisionTransitions(null), false)
  assert.equal(canManageDecisionTransitions(undefined), false)
  assert.equal(canManageDecisionTransitions("gip"), false)
})

// from-proposal — CREATE по ROLE_OPERATIONS: GIP/GROUP_LEAD/ORG_HEAD/ADMIN.
test("утверждение предложений доступно ролям записи, OBSERVER — нет", () => {
  for (const role of ["GIP", "GROUP_LEAD", "ORG_HEAD", "ADMIN"]) {
    assert.equal(canApproveProposal(role), true, role)
  }
  assert.equal(canApproveProposal("OBSERVER"), false)
  assert.equal(canApproveProposal(null), false)
  assert.equal(canApproveProposal(undefined), false)
  assert.equal(canApproveProposal("gip"), false)
})

test("эскалация RFI — только GIP/ADMIN (D-04, G-F01)", () => {
  assert.equal(canEscalateRfi("GIP"), true)
  assert.equal(canEscalateRfi("ADMIN"), true)
  assert.equal(canEscalateRfi("ORG_HEAD"), false)
  assert.equal(canEscalateRfi("GROUP_LEAD"), false)
  assert.equal(canEscalateRfi("OBSERVER"), false)
})

test("следующее действие определяется фактическим статусом; verified/неизвестный — нет кнопки", () => {
  assert.equal(nextDecisionTransition("proposed"), "approve")
  assert.equal(nextDecisionTransition("approved"), "send")
  assert.equal(nextDecisionTransition("sent"), "implemented")
  assert.equal(nextDecisionTransition("implemented"), "verified")
  assert.equal(nextDecisionTransition("verified"), null)
  assert.equal(nextDecisionTransition("archived"), null)
  assert.equal(nextDecisionTransition(null), null)
  assert.equal(nextDecisionTransition(undefined), null)
})

test("спецификация перехода: фактические from→to и подписи кнопок", () => {
  assert.deepEqual(
    [decisionTransitionSpec("approve").from, decisionTransitionSpec("approve").to],
    ["proposed", "approved"],
  )
  assert.deepEqual(
    [decisionTransitionSpec("send").from, decisionTransitionSpec("send").to],
    ["approved", "sent"],
  )
  assert.deepEqual(
    [
      decisionTransitionSpec("implemented").from,
      decisionTransitionSpec("implemented").to,
    ],
    ["sent", "implemented"],
  )
  assert.deepEqual(
    [
      decisionTransitionSpec("verified").from,
      decisionTransitionSpec("verified").to,
    ],
    ["implemented", "verified"],
  )
  assert.equal(decisionTransitionSpec("approve").buttonLabel, "Утвердить")
  assert.equal(decisionTransitionSpec("send").buttonLabel, "Передать")
  assert.equal(decisionTransitionSpec("implemented").buttonLabel, "Реализовано")
  assert.equal(decisionTransitionSpec("verified").buttonLabel, "Проверено")
})

const decision = {
  id: "d-1",
  formulation: "Принять раздел АР в работу",
  status: "proposed",
  basis: "rule",
  basis_ref: "Правило 5.2",
  rationale: "Срок договора",
}

test("Утвердить: основание из карточки, последствия и явная необратимость", () => {
  const desc = describeDecisionTransition("approve", decision)
  assert.match(desc.title, /Утвердить решение «Принять раздел АР в работу»\?/)
  assert.match(desc.summary, /Фактический статус: «Предложено»/)
  assert.match(desc.summary, /«Предложено» → «Утверждено»/)
  assert.equal(desc.confirmLabel, "Утвердить решение")
  assert.deepEqual(desc.basis, [
    { label: "Основание", value: "Правило" },
    { label: "Ссылка на основание", value: "Правило 5.2" },
    { label: "Обоснование", value: "Срок договора" },
  ])
  assert.ok(desc.consequences.some((line) => line.includes("«Предложено» → «Утверждено»")))
  assert.ok(desc.consequences.some((line) => line.includes("нельзя редактировать")))
  assert.equal(desc.irreversible, true)
  assert.match(desc.irreversibilityNote, /Откат недоступен/)
  assert.match(desc.irreversibilityNote, /необратимо/)
})

test("пустые basis_ref/rationale не выдумываются", () => {
  const desc = describeDecisionTransition("approve", {
    ...decision,
    basis: "llm_proposal",
    basis_ref: null,
    rationale: "  ",
  })
  assert.deepEqual(desc.basis, [
    { label: "Основание", value: "Предложение ИИ" },
    { label: "Ссылка на основание", value: "не указана" },
    { label: "Обоснование", value: "не указано" },
  ])
})

test("Передать: К1/К2, заморозка плана и необратимость переданного следа", () => {
  const desc = describeDecisionTransition("send", {
    ...decision,
    status: "approved",
  })
  const text = desc.consequences.join(" ")
  assert.match(text, /«Утверждено» → «Передано»/)
  assert.match(text, /К1/)
  assert.match(text, /К2/)
  assert.match(text, /замораживается/)
  assert.match(desc.irreversibilityNote, /Откат недоступен/)
  assert.match(desc.irreversibilityNote, /идемпотентна/)
})

test("Реализовано: требует переданного плана; Проверено — финальный статус", () => {
  const implemented = describeDecisionTransition("implemented", {
    ...decision,
    status: "sent",
  })
  assert.match(implemented.summary, /«Передано» → «Реализовано»/)
  assert.equal(
    implemented.title,
    "Отметить решение «Принять раздел АР в работу» как реализованное?",
  )
  assert.ok(
    implemented.consequences.some((line) => line.includes("переданном плане")),
  )
  assert.match(implemented.irreversibilityNote, /Откат недоступен/)

  const verified = describeDecisionTransition("verified", {
    ...decision,
    status: "implemented",
  })
  assert.match(verified.summary, /«Реализовано» → «Проверено»/)
  assert.equal(
    verified.title,
    "Отметить решение «Принять раздел АР в работу» как проверенное?",
  )
  assert.ok(verified.consequences.some((line) => line.includes("финальный статус")))
  assert.match(verified.irreversibilityNote, /Откат недоступен/)
})

test("фактический статус карточки показывается как есть; неизвестный не подменяется", () => {
  assert.equal(managementStatusLabel("proposed"), "Предложено")
  assert.equal(managementStatusLabel("approved"), "Утверждено")
  assert.equal(managementStatusLabel("sent"), "Передано")
  assert.equal(managementStatusLabel("implemented"), "Реализовано")
  assert.equal(managementStatusLabel("verified"), "Проверено")
  assert.equal(managementStatusLabel(null), "—")
  assert.equal(managementStatusLabel(undefined), "—")
  assert.equal(managementStatusLabel("archived"), "archived")
})

test("план: ready только из draft; последствия и недоступность отката статуса", () => {
  assert.equal(canMarkPlanReady({ version: 1, status: "draft" }), true)
  assert.equal(canMarkPlanReady({ version: 1, status: "ready" }), false)
  assert.equal(canMarkPlanReady({ version: 1, status: "sent" }), false)
  assert.equal(canMarkPlanReady(null), false)
  const desc = describePlanTransition("mark_ready", { version: 2, status: "draft" })
  assert.match(desc.title, /версии 2/)
  assert.match(desc.summary, /«Черновик» → «Готов к передаче»/)
  assert.ok(desc.consequences.some((line) => line.includes("проверит след")))
  assert.ok(desc.consequences.some((line) => line.includes("«Передать»")))
  assert.equal(desc.irreversible, true)
  assert.match(desc.irreversibilityNote, /Откат статуса плана в «Черновик» недоступен/)
  assert.equal(planStatusLabel("draft"), "Черновик")
  assert.equal(planStatusLabel("ready"), "Готов к передаче")
  assert.equal(planStatusLabel("sent"), "Передан в СОД")
  assert.equal(planStatusLabel("failed"), "Ошибка передачи")
  assert.equal(planStatusLabel("unknown"), "unknown")
})

test("утверждение предложений: последствия, необратимость, правки в формулировке", () => {
  const goal = describeProposalApproval("goal", "Сдать раздел АР")
  assert.match(goal.title, /Утвердить предложение цели «Сдать раздел АР»\?/)
  assert.equal(goal.confirmLabel, "Утвердить цель")
  assert.ok(goal.consequences.some((line) => line.includes("создана утверждённая цель")))
  assert.match(goal.irreversibilityNote, /Откат утверждения недоступен/)
  assert.match(goal.irreversibilityNote, /необратимо/)

  const goalEdited = describeProposalApproval("goal", "Сдать раздел АР", true)
  assert.equal(goalEdited.confirmLabel, "Сохранить правки и утвердить")
  assert.match(goalEdited.title, /\(с правками\)/)
  assert.ok(goalEdited.consequences.some((line) => line.includes("из формы")))

  const decisionDesc = describeProposalApproval("decision", "Внедрить BIM-контур")
  assert.equal(decisionDesc.confirmLabel, "Утвердить решение")
  assert.ok(decisionDesc.consequences.some((line) => line.includes("создано утверждённое решение")))
  assert.match(decisionDesc.irreversibilityNote, /Откат утверждения недоступен/)

  const rfi = describeProposalApproval("rfi", "Запросить нагрузку на сети")
  assert.equal(rfi.confirmLabel, "Утвердить RFI")
  assert.ok(rfi.consequences.some((line) => line.includes("создан RFI")))
  assert.match(rfi.irreversibilityNote, /Откат утверждения недоступен/)
})

test("эскалация RFI: статус «Эскалирован» и явная необратимость", () => {
  const desc = describeProposalApproval("rfi_escalation", "Просроченный RFI по АР")
  assert.match(desc.title, /Эскалировать RFI/)
  assert.equal(desc.confirmLabel, "Эскалировать RFI")
  assert.match(desc.summary, /«Эскалирован»/)
  assert.ok(desc.consequences.some((line) => line.includes("POST /rfis/{id}/escalate")))
  assert.match(desc.irreversibilityNote, /Откат недоступен/)
  assert.match(desc.irreversibilityNote, /необратимо/)
})

test("подписи правил предложений", () => {
  assert.equal(proposalRuleLabel("goal", "договор_срок"), "Договор + срок")
  assert.equal(proposalRuleLabel("decision", "goal_без_решения"), "Цель без решения")
  assert.equal(proposalRuleLabel("rfi", "rfi_просрочен"), "RFI просрочен")
  assert.equal(
    proposalRuleLabel("rfi_escalation", "rfi_просрочен"),
    "RFI просрочен",
  )
  assert.equal(proposalRuleLabel("goal", "неизвестное"), "неизвестное")
})

// G-F04: история переходов по фактическому DTO
// ManagementDecisionTransitionRead (id, decision_id, from_status, to_status,
// actor_user_id, actor_role, reason, proposal_id, details, created_at).
const transitionEntries = [
  {
    id: "t-1",
    decision_id: "d-1",
    from_status: null,
    to_status: "proposed",
    actor_user_id: "u-1",
    actor_role: "GIP",
    reason: null,
    proposal_id: "p-1",
    details: { basis: "rule", basis_ref: "Правило 5.2", proposal_id: "p-1" },
    created_at: "2026-12-20T09:00:00Z",
  },
  {
    id: "t-2",
    decision_id: "d-1",
    from_status: "proposed",
    to_status: "approved",
    actor_user_id: "u-2",
    actor_role: "ADMIN",
    reason: "Согласовано с заказчиком",
    proposal_id: null,
    details: { result: "approved" },
    created_at: "2026-12-21T10:30:00Z",
  },
  {
    id: "t-3",
    decision_id: "d-1",
    from_status: "approved",
    to_status: "sent",
    actor_user_id: "u-1",
    actor_role: "GIP",
    reason: "Передано в работу",
    proposal_id: null,
    details: { result: "k1_ok", k1_status: "ok", plan_version: 2 },
    created_at: "2026-12-22T11:00:00Z",
  },
  {
    id: "t-4",
    decision_id: "d-1",
    from_status: "sent",
    to_status: "implemented",
    actor_user_id: "u-1",
    actor_role: "GIP",
    reason: "Акт подписан",
    proposal_id: null,
    details: { result: "implemented", plan_version: 2 },
    created_at: "2026-12-23T12:00:00Z",
  },
  {
    id: "t-5",
    decision_id: "d-1",
    from_status: "implemented",
    to_status: "verified",
    actor_user_id: "u-2",
    actor_role: "ADMIN",
    reason: null,
    proposal_id: null,
    details: { result: "verified" },
    created_at: "2026-12-24T13:00:00Z",
  },
]

test("история: кто, когда, из какого в какой, основание и результат", () => {
  const rows = buildDecisionHistory(transitionEntries)
  assert.equal(rows.length, 5)
  assert.equal(rows[0].fromLabel, "—")
  assert.equal(rows[0].toLabel, "Предложено")
  assert.equal(rows[0].actor, "u-1 (роль GIP)")
  assert.equal(rows[0].reason, "основание не указано")
  assert.equal(rows[0].proposalId, "p-1")
  assert.match(rows[0].result, /Решение создано; основание: Правило; ссылка: Правило 5\.2/)
  assert.match(rows[0].when, /^\d{2}\.\d{2}\.\d{4}/)

  assert.equal(rows[1].fromLabel, "Предложено")
  assert.equal(rows[1].toLabel, "Утверждено")
  assert.equal(rows[1].actor, "u-2 (роль ADMIN)")
  assert.equal(rows[1].result, "Утверждено")
  assert.equal(rows[1].reason, "Согласовано с заказчиком")

  assert.equal(rows[2].result, "Передано в СОД: К1 — ok (план v2)")
  assert.equal(rows[3].result, "Реализовано (план v2)")
  assert.equal(rows[4].result, "Проверено")
  assert.equal(rows[4].fromLabel, "Реализовано")
  assert.equal(rows[4].toLabel, "Проверено")
  assert.equal(rows[4].reason, "основание не указано")
})

test("история: пустой список — пустая история, неизвестное не выдумывается", () => {
  assert.deepEqual(buildDecisionHistory([]), [])
  const rows = buildDecisionHistory([
    {
      id: "t-x",
      from_status: "legacy",
      to_status: "approved",
      actor_user_id: null,
      actor_role: null,
      reason: "  ",
      details: null,
      created_at: "not-a-date",
    },
  ])
  assert.equal(rows[0].fromLabel, "legacy")
  assert.equal(rows[0].toLabel, "Утверждено")
  assert.equal(rows[0].actor, "нет данных")
  assert.equal(rows[0].result, "результат не указан")
  assert.equal(rows[0].reason, "основание не указано")
  assert.equal(rows[0].when, "not-a-date")
})

test("результат перехода: неизвестный result показывается как есть", () => {
  assert.equal(
    describeTransitionResult({
      from_status: "a",
      to_status: "b",
      details: { result: "custom_result" },
    }),
    "custom_result",
  )
  assert.equal(
    describeTransitionResult({ from_status: "a", to_status: "b" }),
    "результат не указан",
  )
})

test("ошибки действия: 409/403/400/404/сеть формулируются понятно", () => {
  const conflict = formatActionFailure(
    409,
    "план решения уже передан",
    "Не удалось выполнить действие",
  )
  assert.equal(conflict.conflict, true)
  assert.match(conflict.message, /Конфликт состояния \(409\)/)
  assert.match(conflict.message, /план решения уже передан/)
  assert.match(conflict.message, /проверьте фактический статус/)

  const forbidden = formatActionFailure(403, "действие доступно только ГИПу", "fallback")
  assert.equal(forbidden.conflict, false)
  assert.match(forbidden.message, /Недостаточно прав \(403\)/)
  assert.match(forbidden.message, /только ГИПу/)

  const bad = formatActionFailure(
    400,
    "решение без следа вниз не передаётся: нет активного плана",
    "fallback",
  )
  assert.match(bad.message, /Действие отклонено сервером \(400\)/)
  assert.match(bad.message, /нет активного плана/)

  const notFound = formatActionFailure(404, null, "fallback")
  assert.match(notFound.message, /Объект не найден \(404\)/)

  const network = formatActionFailure(
    null,
    "Сервер недоступен. Повторите попытку позже",
    "fallback",
  )
  assert.equal(network.message, "Сервер недоступен. Повторите попытку позже")
  assert.equal(network.conflict, false)

  const fallback = formatActionFailure(500, null, "Не удалось выполнить действие")
  assert.match(fallback.message, /Не удалось выполнить действие \(код 500\)/)
})
