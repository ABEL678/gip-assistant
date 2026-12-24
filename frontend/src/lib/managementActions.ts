/**
 * G-F04: подтверждения, история и необратимость управленческих действий.
 *
 * Чистые функции без React/DOM — покрываются `node --test`.
 *
 * Факты сверены с backend этого base (G-B06/G-B08):
 *  - `ManagementDecisionService`: approve — только proposed→approved, send —
 *    только approved→sent (К1; К2 на статус не влияет), mark_implemented —
 *    только sent→implemented и только при переданном плане (sent),
 *    mark_verified — только implemented→verified. Обратных методов и
 *    эндпоинтов отката/отмены нет; статус только «вперёд».
 *  - `routes/spine.py`: approve/send/PATCH — `require_gip_or_admin`
 *    (роль GIP или ADMIN; легаси-флаг is_admin права не даёт).
 *  - `permissions.ROLE_OPERATIONS`: CREATE (в т.ч. from-proposal для
 *    целей/решений/RFI) — GIP, GROUP_LEAD, ORG_HEAD, ADMIN; OBSERVER — READ.
 *  - `routes/release_stages.py`: план реализации — только GIP/ADMIN; строки
 *    плана правятся, пока решение approved, а план draft/ready; после send
 *    план sent и заморожен. Обратного перехода ready→draft нет.
 */
import { MANAGEMENT_DECISION_STATUS_LABELS } from "../api/spineDictionary.ts"
import { formatActor, formatDecisionTimestamp } from "./decisionTrace.ts"
import { canWrite, proposalRoleGates } from "./permissions.ts"

export type ManagementDecisionStatus =
  | "proposed"
  | "approved"
  | "sent"
  | "implemented"
  | "verified"

export type ManagementTransitionAction =
  | "approve"
  | "send"
  | "implemented"
  | "verified"

export type ProposalKind = "goal" | "decision" | "rfi" | "rfi_escalation"

export type PlanTransitionAction = "mark_ready"

export interface KeyValueLine {
  label: string
  value: string
}

const STATUS_LABELS: Record<string, string> = MANAGEMENT_DECISION_STATUS_LABELS

/** Подписи basis из `ManagementDecisionRead` (backend enum). */
export const MANAGEMENT_DECISION_BASIS_LABELS: Record<string, string> = {
  bi_slice: "Срез BI",
  rule: "Правило",
  llm_proposal: "Предложение ИИ",
}

/** Подписи статусов плана реализации (backend ImplementationPlanStatus). */
export const IMPLEMENTATION_PLAN_STATUS_LABELS: Record<string, string> = {
  draft: "Черновик",
  ready: "Готов к передаче",
  sent: "Передан в СОД",
  failed: "Ошибка передачи",
}

// ---------------------------------------------------------------------------
// Права (зеркало backend-матрицы; сервер остаётся источником правды)
// ---------------------------------------------------------------------------

/**
 * Переходы ManagementDecision (approve/send/implemented/verified) и действия
 * плана реализации — только `GIP` или `ADMIN` (`require_gip_or_admin`).
 * `ORG_HEAD`/`GROUP_LEAD`/`OBSERVER` кнопок не видят; сервер ответит 403.
 */
export function canManageDecisionTransitions(
  role: string | null | undefined,
): boolean {
  return role === "GIP" || role === "ADMIN"
}

/**
 * Создание и правка черновика ManagementDecision (G-B08, `proposed`):
 * backend требует `Operation.CREATE`/`Operation.UPDATE` по матрице
 * `ROLE_OPERATIONS` — GIP, GROUP_LEAD, ORG_HEAD, ADMIN; OBSERVER и
 * неизвестная роль — только чтение. Шире, чем переходы/план (GIP/ADMIN).
 */
export function canEditDecisionDraft(
  role: string | null | undefined,
): boolean {
  return canWrite(role)
}

/**
 * Правка плана и его строк (G-B08): только GIP/ADMIN (`require_gip_or_admin`),
 * решение в `approved`, план в `draft`/`ready`. После передачи (`sent`) и при
 * прочих статусах сервер отвечает 409 — форма UI не показывается.
 */
export function canEditImplementationPlan(
  role: string | null | undefined,
  decisionStatus: string | null | undefined,
  planStatus: string | null | undefined,
): boolean {
  return (
    canManageDecisionTransitions(role) &&
    decisionStatus === "approved" &&
    (planStatus === "draft" || planStatus === "ready")
  )
}

/**
 * Утверждение предложения цели/решения/RFI (`POST .../from-proposal`) идёт
 * как CREATE по `ROLE_OPERATIONS`: GIP, GROUP_LEAD, ORG_HEAD, ADMIN;
 * OBSERVER — только чтение. Совпадает с `canWrite`.
 */
export function canApproveProposal(role: string | null | undefined): boolean {
  return proposalRoleGates(role).canApproveProposal
}

/**
 * Эскалация RFI (подтверждение предложения агента и ручная эскалация) —
 * только GIP/ADMIN (D-04, G-F01; `canDecideEscalation`).
 */
export function canEscalateRfi(role: string | null | undefined): boolean {
  return proposalRoleGates(role).canManualEscalateRfi
}

// ---------------------------------------------------------------------------
// ManagementDecision: переход и его последствия
// ---------------------------------------------------------------------------

export interface DecisionTransitionSpec {
  action: ManagementTransitionAction
  from: ManagementDecisionStatus
  to: ManagementDecisionStatus
  /** Начало заголовка подтверждения: «Утвердить решение «…»?». */
  titleVerb: string
  /** Окончание заголовка для действий-отметок: «… как реализованное?». */
  titleQualifier: string | null
  /** Текст кнопки в карточке. */
  buttonLabel: string
  /** Текст подтверждающей кнопки в диалоге. */
  confirmLabel: string
  pendingLabel: string
}

const DECISION_TRANSITIONS: Record<
  ManagementTransitionAction,
  DecisionTransitionSpec
> = {
  approve: {
    action: "approve",
    from: "proposed",
    to: "approved",
    titleVerb: "Утвердить решение",
    titleQualifier: null,
    buttonLabel: "Утвердить",
    confirmLabel: "Утвердить решение",
    pendingLabel: "Утверждаю…",
  },
  send: {
    action: "send",
    from: "approved",
    to: "sent",
    titleVerb: "Передать решение",
    titleQualifier: null,
    buttonLabel: "Передать",
    confirmLabel: "Передать в СОД",
    pendingLabel: "Передаю…",
  },
  implemented: {
    action: "implemented",
    from: "sent",
    to: "implemented",
    titleVerb: "Отметить решение",
    titleQualifier: "как реализованное",
    buttonLabel: "Реализовано",
    confirmLabel: "Отметить реализованным",
    pendingLabel: "Отмечаю…",
  },
  verified: {
    action: "verified",
    from: "implemented",
    to: "verified",
    titleVerb: "Отметить решение",
    titleQualifier: "как проверенное",
    buttonLabel: "Проверено",
    confirmLabel: "Отметить проверенным",
    pendingLabel: "Отмечаю…",
  },
}

const TRANSITION_BY_STATUS: Partial<
  Record<string, ManagementTransitionAction>
> = {
  proposed: "approve",
  approved: "send",
  sent: "implemented",
  implemented: "verified",
}

/** Следующее допустимое действие по фактическому статусу; verified/неизвестный — null. */
export function nextDecisionTransition(
  status: string | null | undefined,
): ManagementTransitionAction | null {
  if (!status) return null
  return TRANSITION_BY_STATUS[status] ?? null
}

export function decisionTransitionSpec(
  action: ManagementTransitionAction,
): DecisionTransitionSpec {
  return DECISION_TRANSITIONS[action]
}

/** Статус из API → подпись; неизвестное значение показывается как есть (не выдумываем). */
export function managementStatusLabel(
  status: string | null | undefined,
): string {
  if (status === null || status === undefined || status === "") return "—"
  return STATUS_LABELS[status] ?? status
}

export interface DecisionSnapshot {
  id: string
  formulation: string
  status: string
  basis?: string | null
  basis_ref?: string | null
  rationale?: string | null
}

export interface DecisionTransitionDescription {
  title: string
  summary: string
  confirmLabel: string
  pendingLabel: string
  basis: KeyValueLine[]
  consequences: string[]
  irreversible: boolean
  irreversibilityNote: string
}

/**
 * Описание подтверждения перехода ManagementDecision: основание из карточки,
 * фактические статусы «из → в», последствия и необратимость (отката нет).
 */
export function describeDecisionTransition(
  action: ManagementTransitionAction,
  decision: DecisionSnapshot,
): DecisionTransitionDescription {
  const spec = DECISION_TRANSITIONS[action]
  const fromLabel = managementStatusLabel(spec.from)
  const toLabel = managementStatusLabel(spec.to)
  const basisValue = decision.basis
    ? (MANAGEMENT_DECISION_BASIS_LABELS[decision.basis] ?? decision.basis)
    : "не указано"
  const basis: KeyValueLine[] = [
    { label: "Основание", value: basisValue },
    { label: "Ссылка на основание", value: decision.basis_ref?.trim() || "не указана" },
    { label: "Обоснование", value: decision.rationale?.trim() || "не указано" },
  ]
  const title = spec.titleQualifier
    ? `${spec.titleVerb} «${decision.formulation}» ${spec.titleQualifier}?`
    : `${spec.titleVerb} «${decision.formulation}»?`
  const summary =
    `Фактический статус: «${managementStatusLabel(decision.status)}». ` +
    `Подтверждение запустит переход решения «${fromLabel}» → «${toLabel}». ` +
    "Без нажатия кнопки подтверждения статус не изменится."

  let consequences: string[]
  let irreversibilityNote: string
  switch (action) {
    case "approve":
      consequences = [
        `Статус решения изменится: «${fromLabel}» → «${toLabel}».`,
        "Сервер зафиксирует утвердившего (ГИП или администратор) и время утверждения, запись попадёт в историю переходов.",
        "После утверждения черновик нельзя редактировать (правка доступна только в статусе «Предложено»); у решения станет доступен план реализации.",
      ]
      irreversibilityNote =
        "Откат недоступен: обратный переход «Утверждено» → «Предложено» и отмена утверждения в API не предусмотрены. Действие необратимо."
      break
    case "send":
      consequences = [
        `Статус решения изменится: «${fromLabel}» → «${toLabel}» после успешного вызова К1 (след вниз); фиксируется время передачи.`,
        "В СОД уходят данные решения и активного плана реализации: К1 — след вниз, К2 — календарь этапа.",
        "После передачи план реализации замораживается (статус «Передан в СОД»): правка плана и его строк становится недоступна.",
        "Передача возможна только при активном плане с непустым валидным следом; иначе сервер вернёт ошибку до смены статуса.",
      ]
      irreversibilityNote =
        "Откат недоступен: вернуть решение из «Передано» в «Утверждено» или отозвать переданный в СОД след через API нельзя. Повторная передача идемпотентна и не создаёт дублей. Действие необратимо."
      break
    case "implemented":
      consequences = [
        `Статус решения изменится: «${fromLabel}» → «${toLabel}»; фиксируется время принятия реализации.`,
        "Принять реализацию можно только при переданном плане (статус плана «Передан в СОД»); иначе сервер отклонит действие.",
      ]
      irreversibilityNote =
        "Откат недоступен: вернуть статус «Передано» или снять отметку о реализации через API нельзя. Действие необратимо."
      break
    case "verified":
      consequences = [
        `Статус решения изменится: «${fromLabel}» → «${toLabel}»; фиксируется время проверки.`,
        "«Проверено» — финальный статус цепочки; дальнейших действий в карточке нет.",
      ]
      irreversibilityNote =
        "Откат недоступен: вернуть статус «Реализовано» или отменить проверку через API нельзя. Действие необратимо."
      break
  }

  return {
    title,
    summary,
    confirmLabel: spec.confirmLabel,
    pendingLabel: spec.pendingLabel,
    basis,
    consequences,
    irreversible: true,
    irreversibilityNote,
  }
}

// ---------------------------------------------------------------------------
// План реализации
// ---------------------------------------------------------------------------

export interface PlanSnapshot {
  version: number
  status: string
}

export function planStatusLabel(status: string | null | undefined): string {
  if (status === null || status === undefined || status === "") return "—"
  return IMPLEMENTATION_PLAN_STATUS_LABELS[status] ?? status
}

/** «Объявить готовым» имеет смысл только для черновика; ready/sent идемпотентны на сервере. */
export function canMarkPlanReady(plan: PlanSnapshot | null | undefined): boolean {
  return plan?.status === "draft"
}

export interface PlanTransitionDescription {
  title: string
  summary: string
  confirmLabel: string
  pendingLabel: string
  consequences: string[]
  irreversible: boolean
  irreversibilityNote: string
}

/**
 * Переход плана draft→ready. После ready план ещё редактируется (пока
 * решение approved), но обратного перехода в draft API не имеет; заморозка
 * наступает только при подтверждённой передаче решения в СОД.
 */
export function describePlanTransition(
  action: PlanTransitionAction,
  plan: PlanSnapshot,
): PlanTransitionDescription {
  if (action !== "mark_ready") {
    throw new Error(`Неизвестный переход плана: ${String(action)}`)
  }
  return {
    title: `Объявить план реализации версии ${plan.version} готовым к передаче?`,
    summary:
      `Фактический статус плана: «${planStatusLabel(plan.status)}». ` +
      "Подтверждение переведёт план «Черновик» → «Готов к передаче». Без подтверждения статус не изменится.",
    confirmLabel: "Объявить готовым",
    pendingLabel: "Проверяю след…",
    consequences: [
      "Статус плана изменится: «Черновик» → «Готов к передаче». Статус решения останется «Утверждено».",
      "Сервер проверит след: непустой список строк, элементы состава того же проекта и этапа, корректные сроки, часы и DoD. При ошибке статус не изменится.",
      "Пока решение не передано, план и его строки ещё можно править.",
      "Передача в СОД выполняется отдельным подтверждённым действием «Передать» у решения; после неё план замораживается.",
    ],
    irreversible: true,
    irreversibilityNote:
      "Откат статуса плана в «Черновик» недоступен: обратного перехода API нет. Правка плана до передачи сохраняется; после передачи план необратимо замораживается.",
  }
}

// ---------------------------------------------------------------------------
// Утверждение предложений целей / решений / RFI и эскалация RFI
// ---------------------------------------------------------------------------

const GOAL_RULE_LABELS: Record<string, string> = {
  договор_срок: "Договор + срок",
  тз_требование: "ТЗ + требование",
  требование_заказчика: "Требование заказчика",
  просроченный_ид: "Просроченные ИД",
}

const DECISION_RULE_LABELS: Record<string, string> = {
  goal_без_решения: "Цель без решения",
  срок_из_вводных: "Срок из вводных",
}

const RFI_RULE_LABELS: Record<string, string> = {
  decision_без_ид: "Решение без ИД",
  rfi_просрочен: "RFI просрочен",
  goal_без_данных: "Цель без данных",
}

/** Человекочитаемая подпись правила предложения (как в списках G-F01/G-F02). */
export function proposalRuleLabel(kind: ProposalKind, rule: string): string {
  const map =
    kind === "goal"
      ? GOAL_RULE_LABELS
      : kind === "decision"
        ? DECISION_RULE_LABELS
        : RFI_RULE_LABELS
  return map[rule] ?? rule
}

export interface ProposalApprovalDescription {
  title: string
  summary: string
  confirmLabel: string
  pendingLabel: string
  consequences: string[]
  irreversible: boolean
  irreversibilityNote: string
}

/**
 * Описание подтверждения утверждения предложения (или эскалации RFI).
 * Откат самой операции утверждения backend не предоставляет: предложение не
 * возвращается в активные, запись журнала остаётся. Созданную сущность можно
 * удалить в реестре — это отдельное действие, а не откат утверждения.
 */
export function describeProposalApproval(
  kind: ProposalKind,
  label: string,
  edited = false,
): ProposalApprovalDescription {
  const name = label.trim() || "без названия"
  if (kind === "goal") {
    return {
      title: `Утвердить предложение цели «${name}»${edited ? " (с правками)" : ""}?`,
      summary:
        "Предложение системы станет утверждённой целью в реестре проекта. До подтверждения цель не создана.",
      confirmLabel: edited ? "Сохранить правки и утвердить" : "Утвердить цель",
      pendingLabel: "Утверждаю…",
      consequences: [
        ...(edited
          ? ["Будут утверждены значения из формы с учётом внесённых правок."]
          : []),
        `Будет создана утверждённая цель «${name}» в реестре проекта.`,
        "Сервер запишет в журнал решений, кто и когда утвердил предложение (след «утверждено из предложения»).",
      ],
      irreversible: true,
      irreversibilityNote:
        "Откат утверждения недоступен: предложение не вернётся в список предложений, запись журнала об утверждении сохранится. Созданную цель при необходимости можно удалить в реестре — это отдельное действие, не отменяющее журнал. Действие необратимо.",
    }
  }
  if (kind === "decision") {
    return {
      title: `Утвердить предложение решения «${name}»${edited ? " (с правками)" : ""}?`,
      summary:
        "Предложение системы станет утверждённым решением в реестре проекта. До подтверждения решение не создано.",
      confirmLabel: edited ? "Сохранить правки и утвердить" : "Утвердить решение",
      pendingLabel: "Утверждаю…",
      consequences: [
        ...(edited
          ? ["Будут утверждены значения из формы с учётом внесённых правок."]
          : []),
        `Будет создано утверждённое решение «${name}» в реестре проекта.`,
        "Сервер запишет в журнал решений, кто и когда утвердил предложение (след «утверждено из предложения»).",
      ],
      irreversible: true,
      irreversibilityNote:
        "Откат утверждения недоступен: предложение не вернётся в список предложений, запись журнала об утверждении сохранится. Созданное решение при необходимости можно удалить в реестре — это отдельное действие, не отменяющее журнал. Действие необратимо.",
    }
  }
  if (kind === "rfi") {
    return {
      title: `Утвердить предложение RFI «${name}»${edited ? " (с правками)" : ""}?`,
      summary:
        "Предложение системы станет утверждённым RFI в реестре проекта. До подтверждения RFI не создан.",
      confirmLabel: edited ? "Сохранить правки и утвердить" : "Утвердить RFI",
      pendingLabel: "Утверждаю…",
      consequences: [
        ...(edited
          ? ["Будут утверждены значения из формы с учётом внесённых правок."]
          : []),
        `Будет создан RFI «${name}» в реестре проекта.`,
        "Сервер запишет в журнал решений, кто и когда утвердил предложение (след «утверждено из предложения»).",
      ],
      irreversible: true,
      irreversibilityNote:
        "Откат утверждения недоступен: предложение не вернётся в список предложений, запись журнала об утверждении сохранится. Созданный RFI при необходимости можно удалить в реестре — это отдельное действие, не отменяющее журнал. Действие необратимо.",
    }
  }
  return {
    title: `Эскалировать RFI по предложению «${name}»?`,
    summary:
      "Существующий RFI перейдёт в состояние «Эскалирован». До подтверждения статус RFI не меняется.",
    confirmLabel: "Эскалировать RFI",
    pendingLabel: "Эскалирую…",
    consequences: [
      `RFI по предложению «${name}» перейдёт в состояние «Эскалирован» (POST /rfis/{id}/escalate).`,
      "После успешного ответа сервера предложение эскалации будет снято из активных.",
      "Действие доступно только ГИП и администратору; сервер проверяет право и отвечает 403 остальным ролям.",
    ],
    irreversible: true,
    irreversibilityNote:
      "Откат недоступен: обратный переход RFI из состояния «Эскалирован» через интерфейс не предусмотрен. Действие необратимо.",
  }
}

// ---------------------------------------------------------------------------
// История переходов ManagementDecision
// ---------------------------------------------------------------------------

/**
 * DTO `GET /api/management-decisions/{id}/transitions`
 * (`ManagementDecisionTransitionRead`, backend/src/application/dto/decision_journal.py).
 * `from_status=null` — создание черновика; `details.result` — результат
 * перехода (`approved`, `k1_ok`, `implemented`, `verified`) и план/К1.
 */
export interface DecisionTransitionEntry {
  id: string
  decision_id?: string
  from_status: string | null
  to_status: string | null
  actor_user_id: string | null
  actor_role: string | null
  reason: string | null
  proposal_id?: string | null
  details?: Record<string, unknown> | null
  created_at: string
}

export interface DecisionHistoryRow {
  id: string
  when: string
  fromLabel: string
  toLabel: string
  actor: string
  result: string
  reason: string
  proposalId: string | null
}

function cleanText(value: unknown): string | null {
  return typeof value === "string" && value.trim() ? value.trim() : null
}

/**
 * Результат перехода из `details`. Ничего не выдумываем: если результат не
 * записан (старые записи), честно пишем «результат не указан»; для создания
 * черновика показываем основание из details.
 */
export function describeTransitionResult(
  entry: Pick<DecisionTransitionEntry, "from_status" | "to_status"> & {
    details?: Record<string, unknown> | null
  },
): string {
  const details = entry.details ?? {}
  const result = cleanText(details.result)
  const planVersion =
    typeof details.plan_version === "number" ? details.plan_version : null
  const planSuffix = planVersion !== null ? ` (план v${planVersion})` : ""
  if (result === "approved") return "Утверждено"
  if (result === "k1_ok") {
    const k1 = cleanText(details.k1_status) ?? "ok"
    return `Передано в СОД: К1 — ${k1}${planSuffix}`
  }
  if (result === "implemented") return `Реализовано${planSuffix}`
  if (result === "verified") return "Проверено"
  if (result) return result
  if (entry.from_status === null && entry.to_status === "proposed") {
    const basis = cleanText(details.basis)
    const basisLabel = basis
      ? (MANAGEMENT_DECISION_BASIS_LABELS[basis] ?? basis)
      : null
    const basisRef = cleanText(details.basis_ref)
    return [
      "Решение создано",
      basisLabel ? `основание: ${basisLabel}` : null,
      basisRef ? `ссылка: ${basisRef}` : null,
    ]
      .filter((part): part is string => Boolean(part))
      .join("; ")
  }
  return "результат не указан"
}

/**
 * Строки истории для карточки. Порядок — как отдаёт backend (от старых к
 * новым, `created_at asc`). Пустой массив → пустая история (UI показывает
 * «переходов ещё не было», раздел не скрывается).
 */
export function buildDecisionHistory(
  entries: readonly DecisionTransitionEntry[],
): DecisionHistoryRow[] {
  return entries.map((entry) => {
    const details = entry.details ?? {}
    const proposalId =
      cleanText(entry.proposal_id) ?? cleanText(details.proposal_id)
    return {
      id: entry.id,
      when: formatDecisionTimestamp(entry.created_at),
      fromLabel: managementStatusLabel(entry.from_status),
      toLabel: managementStatusLabel(entry.to_status),
      actor: formatActor(entry.actor_user_id, entry.actor_role),
      result: describeTransitionResult(entry),
      reason: cleanText(entry.reason) ?? "основание не указано",
      proposalId,
    }
  })
}

// ---------------------------------------------------------------------------
// Понятный текст ошибки действия (loading/409/403/400/404/сеть)
// ---------------------------------------------------------------------------

export interface ActionFailure {
  message: string
  /** 409 — состояние на сервере изменилось, список нужно перечитать. */
  conflict: boolean
}

/**
 * Текст ошибки мутации по `ApiError` (`toApiError`): 409 — конфликт
 * состояния, 403 — нет прав, 400 — сервер отклонил переход, 404 — объект
 * не найден, сеть — сообщение из `toApiError`. Список после ошибки
 * перечитывается, чтобы показать фактический статус.
 */
export function formatActionFailure(
  status: number | null,
  detail: string | null,
  fallback: string,
): ActionFailure {
  const text = (detail ?? "").trim()
  const withoutDot = text.replace(/[.\s]+$/, "")
  if (status === 409) {
    return {
      message: `Конфликт состояния (409): ${withoutDot || "состояние объекта уже изменилось"}. Список обновлён — проверьте фактический статус.`,
      conflict: true,
    }
  }
  if (status === 403) {
    return {
      message: `Недостаточно прав (403): ${withoutDot || "действие доступно только ГИПу или администратору"}.`,
      conflict: false,
    }
  }
  if (status === 400) {
    return {
      message: `Действие отклонено сервером (400): ${withoutDot || fallback}.`,
      conflict: false,
    }
  }
  if (status === 404) {
    return {
      message: `Объект не найден (404): ${withoutDot || "возможно, он уже изменён или удалён"}.`,
      conflict: false,
    }
  }
  if (status === null) {
    return { message: text || fallback, conflict: false }
  }
  return { message: `${text || fallback} (код ${status})`, conflict: false }
}
