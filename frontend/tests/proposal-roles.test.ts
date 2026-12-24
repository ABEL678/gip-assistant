import assert from "node:assert/strict"
import test from "node:test"

import {
  WRITE_ROLES,
  canDecideEscalation,
  canWrite,
  proposalRoleGates,
  type ProposalRoleGates,
} from "../src/lib/permissions.ts"
import {
  CANVAS_READ_ONLY_STRUCTURE_HINT,
  PROPOSAL_NOT_APPROVED_NOTE,
  PROPOSAL_POLICY_HINTS,
  WRITE_ROLES_TEXT,
  proposalScreenVisibility,
  type ProposalScreen,
  type ProposalScreenVisibility,
} from "../src/lib/proposalPolicy.ts"
import {
  canApproveProposal,
  canEscalateRfi,
  canManageDecisionTransitions,
} from "../src/lib/managementActions.ts"

// G-F08 (P2-05): ролевая матрица сверена с backend этого base.
//
// backend/src/domain/value_objects/permissions.py:
//   ROLE_OPERATIONS: ADMIN — всё; ORG_HEAD/GIP/GROUP_LEAD — READ, CREATE,
//   UPDATE, DELETE; OBSERVER — только READ. OPERATION_BY_METHOD: POST → CREATE.
// backend/src/adapters/api/routes/goals.py, decisions.py, rfis.py:
//   POST .../from-proposal и POST .../proposals/reject — только ROLE_GUARD
//   (CREATE), т.е. GIP, GROUP_LEAD, ORG_HEAD, ADMIN; OBSERVER — 403.
// backend/src/adapters/api/routes/rfis.py + access.require_gip_or_admin:
//   POST /api/rfis/{rfi_id}/escalate — только GIP/ADMIN; GROUP_LEAD/ORG_HEAD — 403.
// backend/src/adapters/api/routes/agent_proposals.py + RfiAgentService:
//   POST .../agents/rfi/run — ROLE_GUARD (CREATE) — роли записи;
//   POST .../agents/rfi/proposals/confirm|reject — _require_decider — только GIP/ADMIN.
//
// Членство в проекте/организация (enforce_ownership → 404) — отдельный слой
// сервера; гейт по глобальной роли его не отменяет и не расширяет.

const BACKEND_ROLES = [
  "ADMIN",
  "GIP",
  "ORG_HEAD",
  "GROUP_LEAD",
  "OBSERVER",
] as const

const ALL_TRUE_GATES: ProposalRoleGates = {
  canWrite: true,
  canApproveProposal: true,
  canEditProposal: true,
  canRejectProposal: true,
  canManualEscalateRfi: true,
  canRunRfiAgent: true,
  canDecideRfiEscalation: true,
}

const ALL_FALSE_GATES: ProposalRoleGates = {
  canWrite: false,
  canApproveProposal: false,
  canEditProposal: false,
  canRejectProposal: false,
  canManualEscalateRfi: false,
  canRunRfiAgent: false,
  canDecideRfiEscalation: false,
}

// Роль с записью, но без права решать эскалацию: from-proposal/отклонить/
// запустить агента — да; ручная эскалация и confirm/reject агента — нет.
const WRITER_WITHOUT_ESCALATION_GATES: ProposalRoleGates = {
  canWrite: true,
  canApproveProposal: true,
  canEditProposal: true,
  canRejectProposal: true,
  canManualEscalateRfi: false,
  canRunRfiAgent: true,
  canDecideRfiEscalation: false,
}

const EXPECTED_GATES_BY_ROLE: Readonly<Record<string, ProposalRoleGates>> = {
  ADMIN: ALL_TRUE_GATES,
  GIP: ALL_TRUE_GATES,
  ORG_HEAD: WRITER_WITHOUT_ESCALATION_GATES,
  GROUP_LEAD: WRITER_WITHOUT_ESCALATION_GATES,
  OBSERVER: ALL_FALSE_GATES,
}

function expectedGates(role: string): ProposalRoleGates {
  return EXPECTED_GATES_BY_ROLE[role] ?? ALL_FALSE_GATES
}

test("набор ролей матрицы записи совпадает с backend: GIP, GROUP_LEAD, ORG_HEAD, ADMIN", () => {
  assert.deepEqual(
    [...WRITE_ROLES].sort(),
    ["ADMIN", "GIP", "GROUP_LEAD", "ORG_HEAD"],
  )
  for (const role of BACKEND_ROLES) {
    assert.equal(canWrite(role), expectedGates(role).canWrite, role)
  }
  // OBSERVER — только чтение; неизвестная/пустая роль — fail-closed.
  for (const role of [null, undefined, "", "gip", "admin", "ROOT", " GIP"]) {
    assert.equal(canWrite(role), false, String(role))
    assert.equal(canDecideEscalation(role), false, String(role))
  }
})

test("from-proposal: утверждать предложения целей/решений/RFI могут все роли записи, не только ГИП", () => {
  for (const role of ["ADMIN", "GIP", "ORG_HEAD", "GROUP_LEAD"]) {
    const gates = proposalRoleGates(role)
    assert.equal(gates.canApproveProposal, true, role)
    assert.equal(gates.canEditProposal, true, role)
    assert.equal(gates.canRejectProposal, true, role)
  }
  for (const role of ["OBSERVER", "", "gip", "unknown"]) {
    const gates = proposalRoleGates(role)
    assert.equal(gates.canApproveProposal, false, role)
    assert.equal(gates.canEditProposal, false, role)
    assert.equal(gates.canRejectProposal, false, role)
  }
})

test("эскалация RFI: ручная и через агента (confirm/reject) — только ГИП/ADMIN", () => {
  for (const role of ["ADMIN", "GIP"]) {
    const gates = proposalRoleGates(role)
    assert.equal(gates.canManualEscalateRfi, true, role)
    assert.equal(gates.canDecideRfiEscalation, true, role)
    // Запуск анализа — POST .../agents/rfi/run — остаётся доступен и здесь.
    assert.equal(gates.canRunRfiAgent, true, role)
  }
  for (const role of [
    "ORG_HEAD",
    "GROUP_LEAD",
    "OBSERVER",
    "gip",
    "admin",
    "",
    "unknown",
  ]) {
    const gates = proposalRoleGates(role)
    assert.equal(gates.canManualEscalateRfi, false, role)
    assert.equal(gates.canDecideRfiEscalation, false, role)
  }
  // Запуск анализа шире решения: роли записи, кроме OBSERVER.
  assert.equal(proposalRoleGates("ORG_HEAD").canRunRfiAgent, true)
  assert.equal(proposalRoleGates("GROUP_LEAD").canRunRfiAgent, true)
  assert.equal(proposalRoleGates("OBSERVER").canRunRfiAgent, false)
})

test("proposalRoleGates: полная матрица для каждой роли backend", () => {
  for (const role of BACKEND_ROLES) {
    assert.deepEqual(proposalRoleGates(role), expectedGates(role), role)
  }
})

test("proposalRoleGates: null/undefined/неизвестная/строчная роль — все действия скрыты", () => {
  for (const role of [null, undefined, "", "gip", "admin", "root", " GIP"]) {
    assert.deepEqual(proposalRoleGates(role), ALL_FALSE_GATES, String(role))
  }
})

// ---------------------------------------------------------------------------
// Экранные гейты: Goals / Decisions / RFI / Canvas
// ---------------------------------------------------------------------------

const SCREENS: readonly ProposalScreen[] = [
  "goals",
  "decisions",
  "rfi",
  "canvas",
]

function expectedScreenVisibility(
  screen: ProposalScreen,
  role: string,
): ProposalScreenVisibility {
  const gates = expectedGates(role)
  const common = {
    createEntity: gates.canWrite,
    editEntity: gates.canWrite,
    deleteEntity: gates.canWrite,
    approveProposal: gates.canApproveProposal,
    editProposal: gates.canEditProposal,
    rejectProposal: gates.canRejectProposal,
  }
  if (screen !== "rfi") {
    // На Goals/Decisions/Canvas эскалации и агента RFI нет ни для одной роли.
    return {
      ...common,
      manualEscalateRfi: false,
      runRfiAgent: false,
      confirmRfiEscalation: false,
      rejectRfiEscalation: false,
    }
  }
  return {
    ...common,
    manualEscalateRfi: gates.canManualEscalateRfi,
    runRfiAgent: gates.canRunRfiAgent,
    confirmRfiEscalation: gates.canDecideRfiEscalation,
    rejectRfiEscalation: gates.canDecideRfiEscalation,
  }
}

test("Goals/Decisions/Canvas: роли записи видят утверждение, правку и отклонение предложений", () => {
  for (const screen of ["goals", "decisions", "canvas"] as const) {
    for (const role of ["ADMIN", "GIP", "ORG_HEAD", "GROUP_LEAD"]) {
      const v = proposalScreenVisibility(screen, role)
      assert.equal(v.approveProposal, true, `${screen}/${role}`)
      assert.equal(v.editProposal, true, `${screen}/${role}`)
      assert.equal(v.rejectProposal, true, `${screen}/${role}`)
      assert.equal(v.createEntity, true, `${screen}/${role}`)
      assert.equal(v.editEntity, true, `${screen}/${role}`)
      assert.equal(v.deleteEntity, true, `${screen}/${role}`)
      // Чужих для экрана действий нет.
      assert.equal(v.manualEscalateRfi, false, `${screen}/${role}`)
      assert.equal(v.runRfiAgent, false, `${screen}/${role}`)
      assert.equal(v.confirmRfiEscalation, false, `${screen}/${role}`)
      assert.equal(v.rejectRfiEscalation, false, `${screen}/${role}`)
    }
  }
})

test("Goals/Decisions/Canvas: OBSERVER и неизвестная роль не видят ни одного действия", () => {
  for (const screen of ["goals", "decisions", "canvas"] as const) {
    for (const role of ["OBSERVER", "", "gip", "unknown"]) {
      const v = proposalScreenVisibility(screen, role)
      for (const [action, visible] of Object.entries(v)) {
        assert.equal(visible, false, `${screen}/${role}/${action}`)
      }
    }
  }
})

test("RFI: все роли записи видят создание RFI из предложения, правку и отклонение", () => {
  for (const role of ["ADMIN", "GIP", "ORG_HEAD", "GROUP_LEAD"]) {
    const v = proposalScreenVisibility("rfi", role)
    assert.equal(v.approveProposal, true, role)
    assert.equal(v.editProposal, true, role)
    assert.equal(v.rejectProposal, true, role)
    assert.equal(v.runRfiAgent, true, role)
    assert.equal(v.createEntity, true, role)
    assert.equal(v.editEntity, true, role)
    assert.equal(v.deleteEntity, true, role)
  }
})

test("RFI: «Эскалировать» и решение по эскалации агента видит только ГИП/ADMIN", () => {
  for (const role of ["ADMIN", "GIP"]) {
    const v = proposalScreenVisibility("rfi", role)
    assert.equal(v.manualEscalateRfi, true, role)
    assert.equal(v.confirmRfiEscalation, true, role)
    assert.equal(v.rejectRfiEscalation, true, role)
  }
  for (const role of ["ORG_HEAD", "GROUP_LEAD", "OBSERVER", "gip", "unknown"]) {
    const v = proposalScreenVisibility("rfi", role)
    assert.equal(v.manualEscalateRfi, false, role)
    assert.equal(v.confirmRfiEscalation, false, role)
    assert.equal(v.rejectRfiEscalation, false, role)
  }
  // GROUP_LEAD/ORG_HEAD сохраняют остальные действия на RFI — гейт не ослаблен
  // и не расширен: кнопка эскалации скрыта, from-proposal/отклонение доступны.
  for (const role of ["ORG_HEAD", "GROUP_LEAD"]) {
    const v = proposalScreenVisibility("rfi", role)
    assert.equal(v.approveProposal, true, role)
    assert.equal(v.rejectProposal, true, role)
    assert.equal(v.manualEscalateRfi, false, role)
  }
})

test("RFI: OBSERVER и неизвестная роль не видят ни записи, ни запуска агента, ни эскалации", () => {
  for (const role of ["OBSERVER", "", "gip", "unknown"]) {
    const v = proposalScreenVisibility("rfi", role)
    for (const [action, visible] of Object.entries(v)) {
      assert.equal(visible, false, `rfi/${role}/${action}`)
    }
  }
})

test("полная матрица «экран × роль × действие» совпадает с backend API.md", () => {
  for (const screen of SCREENS) {
    for (const role of [...BACKEND_ROLES, "", "gip", "unknown"]) {
      assert.deepEqual(
        proposalScreenVisibility(screen, role),
        expectedScreenVisibility(screen, role),
        `${screen}/${role}`,
      )
    }
  }
})

// ---------------------------------------------------------------------------
// Согласованность хелперов и текстов
// ---------------------------------------------------------------------------

test("managementActions-обёртки не расходятся с proposalRoleGates", () => {
  for (const role of [...BACKEND_ROLES, "", "gip", null, undefined]) {
    const gates = proposalRoleGates(role)
    assert.equal(canApproveProposal(role), gates.canApproveProposal, String(role))
    assert.equal(canEscalateRfi(role), gates.canManualEscalateRfi, String(role))
    assert.equal(canWrite(role), gates.canWrite, String(role))
    assert.equal(canDecideEscalation(role), gates.canDecideRfiEscalation, String(role))
  }
})

test("переходы ManagementDecision по-прежнему только ГИП/ADMIN (не ослаблены)", () => {
  for (const role of ["ADMIN", "GIP"]) {
    assert.equal(canManageDecisionTransitions(role), true, role)
  }
  for (const role of ["ORG_HEAD", "GROUP_LEAD", "OBSERVER", "", "gip"]) {
    assert.equal(canManageDecisionTransitions(role), false, role)
  }
})

test("тексты подсказок: «уполномоченная роль» с фактическим перечнем ролей записи", () => {
  const roleWords = [
    "ГИП",
    "руководитель группы",
    "руководитель организации",
    "администратор",
  ]
  for (const kind of ["goal", "decision", "rfi"] as const) {
    const hint = PROPOSAL_POLICY_HINTS[kind]
    assert.match(hint, /уполномоченная роль/, kind)
    for (const word of roleWords) {
      assert.ok(hint.includes(word), `${kind}: нет роли «${word}»`)
    }
    // Старая формулировка «решает ГИП» / «только ГИП» для from-proposal недопустима.
    assert.doesNotMatch(hint, /решает ГИП/, kind)
    assert.doesNotMatch(hint, /только ГИП(?! или администратору)/, kind)
  }
  assert.ok(PROPOSAL_POLICY_HINTS.rfi.includes("Система не создаёт RFI сама"))
})

test("тексты подсказок: эскалация RFI явно ограничена ГИП/ADMIN", () => {
  // Единственное упоминание «только ГИП…» — про эскалацию, не про from-proposal.
  for (const kind of ["goal", "decision"] as const) {
    assert.ok(!PROPOSAL_POLICY_HINTS[kind].includes("только"))
  }
  const rfi = PROPOSAL_POLICY_HINTS.rfi
  assert.ok(
    rfi.includes("Эскалация существующего RFI доступна только ГИП или администратору"),
  )
  // В тексте про эскалацию не обещаны GROUP_LEAD/ORG_HEAD.
  const escalationSentence = rfi.slice(rfi.indexOf("Эскалация существующего RFI"))
  assert.ok(!escalationSentence.includes("руководитель группы"))
  assert.ok(!escalationSentence.includes("руководитель организации"))
})

test("WRITE_ROLES_TEXT перечисляет ровно роли записи из backend-матрицы", () => {
  assert.equal(
    WRITE_ROLES_TEXT,
    "ГИП, руководитель группы, руководитель организации или администратор",
  )
  // 4 роли записи: ADMIN, GIP, ORG_HEAD, GROUP_LEAD.
  assert.equal(WRITE_ROLES.length, 4)
})

test("канвас и карточка доказательства не утверждают, что решает только ГИП", () => {
  for (const text of [CANVAS_READ_ONLY_STRUCTURE_HINT, PROPOSAL_NOT_APPROVED_NOTE]) {
    for (const word of [
      "ГИП",
      "руководитель группы",
      "руководитель организации",
      "администратор",
    ]) {
      assert.ok(text.includes(word), `нет роли «${word}»: ${text}`)
    }
    assert.doesNotMatch(text, /решает ГИП/)
    assert.doesNotMatch(text, /решением ГИП/)
  }
  assert.match(CANVAS_READ_ONLY_STRUCTURE_HINT, /только чтение/)
  assert.match(PROPOSAL_NOT_APPROVED_NOTE, /не является утверждённой/)
})
