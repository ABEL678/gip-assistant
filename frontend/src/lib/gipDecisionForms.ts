/**
 * G-B08: чистые помощники форм черновика решения и плана реализации.
 *
 * Без React/DOM — покрываются `node --test`. Собирают ровно те тела, которые
 * принимает backend (`backend/src/application/dto/management_decision.py`):
 *  - `ManagementDecisionCreateIn` / `ManagementDecisionUpdateIn`
 *    (`proposal_id` есть только в CreateIn — в PATCH backend его не принимает);
 *  - `ImplementationPlanItemCreate` — новая строка плана (включая `priority`
 *    и `order_index`);
 *  - `ImplementationPlanUpdateIn` — только `payload_version` (+ `reason`);
 *  - `ImplementationPlanItemUpdate` — только изменённые поля строки.
 *
 * Правила валидации повторяют серверные (длины, диапазоны, даты, DoD), чтобы
 * не отправлять заведомо неверный запрос; окончательно проверяет сервер
 * (400/409/422 → понятный текст в UI). Статус, `project_id`, `version` и
 * `backlog_item_id` строки при правке не выдумываются и в тело не попадают.
 */
import {
  formatActionFailure,
  type ActionFailure,
} from "./managementActions.ts"
import type {
  ImplementationPlan,
  ImplementationPlanItem,
  ImplementationPlanItemCreate,
  ImplementationPlanItemUpdate,
  ImplementationPlanUpdate,
  ManagementDecision,
  ManagementDecisionBasis,
  ManagementDecisionDraftCreate,
  ManagementDecisionDraftUpdate,
} from "../api/releaseStageApi.ts"

export type PayloadResult<T> =
  | { ok: true; payload: T }
  | { ok: false; error: string }

export const DECISION_FORMULATION_MIN = 10
export const DECISION_FORMULATION_MAX = 1000
export const DECISION_RATIONALE_MAX = 4000
export const DECISION_BASIS_REF_MAX = 300
export const DECISION_REASON_MAX = 2000
export const PLAN_PAYLOAD_VERSION_MAX = 50
export const PLAN_REASON_MAX = 2000
export const PROPOSAL_ID_MAX = 36
/** Значение select «предложение-источник» для ручного ввода UUID. */
export const MANUAL_PROPOSAL_OPTION = "__manual__"

const DECISION_BASES: readonly ManagementDecisionBasis[] = [
  "bi_slice",
  "rule",
  "llm_proposal",
]

export function isManagementDecisionBasis(
  value: string,
): value is ManagementDecisionBasis {
  return (DECISION_BASES as readonly string[]).includes(value)
}

/** `trim`; пустая строка → `null` (сервер так же чистит rationale/basis_ref). */
function cleanOptional(value: string | null | undefined): string | null {
  const text = (value ?? "").trim()
  return text ? text : null
}

function fail<T>(error: string): PayloadResult<T> {
  return { ok: false, error }
}

/** Поля формы черновика (имена совпадают с DTO, basis — строка select). */
export interface DecisionDraftInput {
  formulation: string
  rationale: string
  basis: string
  basis_ref: string
  reason: string
  /**
   * G-B08: id предложения-источника (UUID). Необязателен и передаётся только
   * в POST и только когда выбран/введён; в PATCH backend поля не принимает.
   */
  proposal_id: string
}

export const EMPTY_DECISION_DRAFT_INPUT: DecisionDraftInput = {
  formulation: "",
  rationale: "",
  basis: "",
  basis_ref: "",
  reason: "",
  proposal_id: "",
}

/** Начальные значения формы правки из фактического `ManagementDecisionRead`. */
export function decisionDraftInputFrom(
  decision: Pick<
    ManagementDecision,
    "formulation" | "rationale" | "basis" | "basis_ref"
  >,
): DecisionDraftInput {
  return {
    formulation: decision.formulation,
    rationale: decision.rationale ?? "",
    basis: decision.basis,
    basis_ref: decision.basis_ref ?? "",
    reason: "",
    // PATCH не принимает proposal_id: связь с предложением-источником
    // фиксируется только при создании черновика.
    proposal_id: "",
  }
}

/** Канонический UUID (8-4-4-4-12 hex); сервер принимает UUID в любом регистре. */
export function isUuid(value: string): boolean {
  return /^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$/.test(
    value,
  )
}

/**
 * Значение select предложения-источника:
 *  - пусто — «не выбрано»;
 *  - id есть среди фактически загруженных предложений проекта — этот id;
 *  - иначе — ручной ввод (`MANUAL_PROPOSAL_OPTION`).
 */
export function proposalSelectValue(
  proposalId: string,
  proposals: readonly { id: string }[],
): string {
  const id = proposalId.trim()
  if (!id) return ""
  return proposals.some((proposal) => proposal.id === id)
    ? id
    : MANUAL_PROPOSAL_OPTION
}

/** Подпись варианта предложения: формулировка + короткий id (для различения). */
export function proposalOptionLabel(proposal: {
  id: string
  formulation: string
}): string {
  const shortId = proposal.id.slice(0, 8)
  return `${proposal.formulation} — ${shortId}…`
}

/**
 * Понятная ошибка формы черновика. 404 при выбранном `proposal_id` означает
 * чужое/несуществующее предложение (backend отвечает 404 и не создаёт след) —
 * объясняем это явно, не подменяя остальные коды общей обработкой.
 */
export function formatDecisionDraftFailure(
  status: number | null,
  detail: string | null,
  fallback: string,
  proposalSelected: boolean,
): ActionFailure {
  if (status === 404 && proposalSelected) {
    const text = (detail ?? "").trim().replace(/[.\s]+$/, "")
    return {
      message:
        "Предложение-источник не найдено (404): " +
        (text ||
          "оно не существует или относится к другому проекту") +
        ". Черновик не создан — выберите предложение из списка проекта или создайте черновик без него.",
      conflict: false,
    }
  }
  return formatActionFailure(status, detail, fallback)
}

/**
 * `POST /api/projects/{project_id}/management-decisions`.
 * `release_stage_id` — этап из адреса/карточки; статус не передаётся.
 * `proposal_id` попадает в тело только когда выбран/введён (является UUID);
 * пустое значение поле не отправляет.
 */
export function buildDecisionDraftCreate(
  stageId: string,
  input: DecisionDraftInput,
): PayloadResult<ManagementDecisionDraftCreate> {
  const releaseStageId = stageId.trim()
  if (!releaseStageId) {
    return fail("Не выбран этап решения — создание черновика недоступно.")
  }
  const formulation = input.formulation.trim()
  if (
    formulation.length < DECISION_FORMULATION_MIN ||
    formulation.length > DECISION_FORMULATION_MAX
  ) {
    return fail(
      `Формулировка решения должна быть от ${DECISION_FORMULATION_MIN} до ${DECISION_FORMULATION_MAX} символов.`,
    )
  }
  if (!isManagementDecisionBasis(input.basis)) {
    return fail("Выберите основание решения: срез BI, правило или предложение ИИ.")
  }
  const rationale = cleanOptional(input.rationale)
  if (rationale && rationale.length > DECISION_RATIONALE_MAX) {
    return fail(
      `Обоснование решения — не более ${DECISION_RATIONALE_MAX} символов.`,
    )
  }
  const basisRef = cleanOptional(input.basis_ref)
  if (basisRef && basisRef.length > DECISION_BASIS_REF_MAX) {
    return fail(
      `Ссылка на основание — не более ${DECISION_BASIS_REF_MAX} символов.`,
    )
  }
  const reason = cleanOptional(input.reason)
  if (reason && reason.length > DECISION_REASON_MAX) {
    return fail(`Основание — не более ${DECISION_REASON_MAX} символов.`)
  }
  const proposalId = cleanOptional(input.proposal_id)
  if (proposalId !== null) {
    if (proposalId.length > PROPOSAL_ID_MAX || !isUuid(proposalId)) {
      return fail(
        "Предложение-источник: укажите UUID из списка предложений проекта или очистите поле.",
      )
    }
  }
  return {
    ok: true,
    payload: {
      release_stage_id: releaseStageId,
      formulation,
      basis: input.basis,
      rationale,
      basis_ref: basisRef,
      ...(proposalId ? { proposal_id: proposalId } : {}),
      ...(reason ? { reason } : {}),
    },
  }
}

/**
 * `PATCH /api/projects/{project_id}/management-decisions/{decision_id}`.
 * Возвращает `payload: null`, если менять нечего (запрос не нужен, сервер
 * ответил бы 200 без записи журнала). `proposal_id` в PATCH не входит:
 * `ManagementDecisionUpdateIn` этого поля не содержит, связь с предложением
 * задаётся только при создании.
 */
export function buildDecisionDraftPatch(
  original: Pick<
    ManagementDecision,
    "formulation" | "rationale" | "basis" | "basis_ref"
  >,
  input: DecisionDraftInput,
): PayloadResult<ManagementDecisionDraftUpdate | null> {
  const formulation = input.formulation.trim()
  if (
    formulation.length < DECISION_FORMULATION_MIN ||
    formulation.length > DECISION_FORMULATION_MAX
  ) {
    return fail(
      `Формулировка решения должна быть от ${DECISION_FORMULATION_MIN} до ${DECISION_FORMULATION_MAX} символов.`,
    )
  }
  if (!isManagementDecisionBasis(input.basis)) {
    return fail("Выберите основание решения: срез BI, правило или предложение ИИ.")
  }
  const rationale = cleanOptional(input.rationale)
  if (rationale && rationale.length > DECISION_RATIONALE_MAX) {
    return fail(
      `Обоснование решения — не более ${DECISION_RATIONALE_MAX} символов.`,
    )
  }
  const basisRef = cleanOptional(input.basis_ref)
  if (basisRef && basisRef.length > DECISION_BASIS_REF_MAX) {
    return fail(
      `Ссылка на основание — не более ${DECISION_BASIS_REF_MAX} символов.`,
    )
  }
  const reason = cleanOptional(input.reason)
  if (reason && reason.length > DECISION_REASON_MAX) {
    return fail(`Основание — не более ${DECISION_REASON_MAX} символов.`)
  }

  const payload: ManagementDecisionDraftUpdate = {}
  if (formulation !== original.formulation) payload.formulation = formulation
  if (rationale !== (original.rationale ?? null)) payload.rationale = rationale
  if (input.basis !== original.basis) payload.basis = input.basis
  if (basisRef !== (original.basis_ref ?? null)) payload.basis_ref = basisRef
  if (Object.keys(payload).length === 0) return { ok: true, payload: null }
  if (reason) payload.reason = reason
  return { ok: true, payload }
}

// ---------------------------------------------------------------------------
// План реализации
// ---------------------------------------------------------------------------

export interface PlanPatchInput {
  payload_version: string
  reason: string
}

/** `PATCH .../implementation-plans/{plan_id}`: только `payload_version`. */
export function buildPlanPatch(
  original: Pick<ImplementationPlan, "payload_version">,
  input: PlanPatchInput,
): PayloadResult<ImplementationPlanUpdate | null> {
  const payloadVersion = input.payload_version.trim()
  if (
    payloadVersion.length < 1 ||
    payloadVersion.length > PLAN_PAYLOAD_VERSION_MAX
  ) {
    return fail(
      `Версия payload — от 1 до ${PLAN_PAYLOAD_VERSION_MAX} символов.`,
    )
  }
  const reason = cleanOptional(input.reason)
  if (reason && reason.length > PLAN_REASON_MAX) {
    return fail(`Основание — не более ${PLAN_REASON_MAX} символов.`)
  }
  if (payloadVersion === original.payload_version) {
    return { ok: true, payload: null }
  }
  return {
    ok: true,
    payload: {
      payload_version: payloadVersion,
      ...(reason ? { reason } : {}),
    },
  }
}

/** Поля формы строки плана; `priority` — строка select (`""` = не задан). */
export interface PlanItemInput {
  plan_start_date: string
  plan_end_date: string
  man_hours: string
  dod_criteria: string
  priority: string
  order_index: string
  reason: string
}

/** Начальные значения формы правки строки из `ImplementationPlanItemRead`. */
export function planItemInputFrom(
  item: Pick<
    ImplementationPlanItem,
    | "plan_start_date"
    | "plan_end_date"
    | "man_hours"
    | "dod_criteria"
    | "priority"
    | "order_index"
  >,
): PlanItemInput {
  return {
    plan_start_date: item.plan_start_date,
    plan_end_date: item.plan_end_date,
    man_hours: String(item.man_hours),
    dod_criteria: item.dod_criteria.join("\n"),
    priority:
      item.priority === null || item.priority === undefined
        ? ""
        : String(item.priority),
    order_index: String(item.order_index),
    reason: "",
  }
}

/** Поля формы создания строки плана: `PlanItemInput` + элемент состава. */
export interface PlanItemCreateInput extends PlanItemInput {
  backlog_item_id: string
}

function isValidIsoDate(value: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false
  const [year, month, day] = value.split("-").map(Number)
  const date = new Date(Date.UTC(year!, month! - 1, day!))
  return (
    date.getUTCFullYear() === year &&
    date.getUTCMonth() === month! - 1 &&
    date.getUTCDate() === day
  )
}

function sameStringList(left: string[], right: string[]): boolean {
  return (
    left.length === right.length &&
    left.every((value, index) => value === right[index])
  )
}

interface ParsedPlanItemFields {
  start: string
  end: string
  hours: number
  dod: string[]
  priority: number | null
  orderIndex: number
  reason: string | null
}

/**
 * Общая проверка полей строки плана для POST и PATCH (границы backend DTO
 * `ImplementationPlanItemCreate` / `ImplementationPlanItemUpdate`):
 * даты ISO ГГГГ-ММ-ДД и начало ≤ окончание, часы > 0 (запятая/точка),
 * минимум один критерий DoD, приоритет 1–5 или пусто → `null`,
 * порядок — целое ≥ 0, основание ≤ 2000.
 */
function parsePlanItemFields(
  input: PlanItemInput,
): PayloadResult<ParsedPlanItemFields> {
  const start = input.plan_start_date.trim()
  const end = input.plan_end_date.trim()
  if (!isValidIsoDate(start) || !isValidIsoDate(end)) {
    return fail("Укажите плановые начало и окончание в формате ГГГГ-ММ-ДД.")
  }
  if (start > end) {
    return fail("Дата начала позже даты окончания.")
  }

  const hoursRaw = input.man_hours.trim().replace(",", ".")
  const hours = Number(hoursRaw)
  if (!hoursRaw || !Number.isFinite(hours) || hours <= 0) {
    return fail("Человеко-часы должны быть числом больше 0.")
  }

  const dod = input.dod_criteria
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean)
  if (dod.length === 0) {
    return fail("Укажите хотя бы один критерий DoD — каждый с новой строки.")
  }

  const priorityRaw = input.priority.trim()
  let priority: number | null
  if (priorityRaw === "") {
    priority = null
  } else {
    const parsed = Number(priorityRaw)
    if (!Number.isInteger(parsed) || parsed < 1 || parsed > 5) {
      return fail("Приоритет — целое число от 1 до 5 или пустое значение.")
    }
    priority = parsed
  }

  const orderRaw = input.order_index.trim()
  if (!/^\d+$/.test(orderRaw)) {
    return fail("Порядок строки — целое число ≥ 0.")
  }
  const orderIndex = Number(orderRaw)
  if (!Number.isSafeInteger(orderIndex) || orderIndex < 0) {
    return fail("Порядок строки — целое число ≥ 0.")
  }

  const reason = cleanOptional(input.reason)
  if (reason && reason.length > PLAN_REASON_MAX) {
    return fail(`Основание — не более ${PLAN_REASON_MAX} символов.`)
  }
  return {
    ok: true,
    payload: { start, end, hours, dod, priority, orderIndex, reason },
  }
}

/**
 * `POST .../implementation-plans/{plan_id}/items` — новая строка плана
 * (`ImplementationPlanItemCreate`). `priority` — 1–5 или `null` (не задан),
 * `order_index` — целое ≥ 0; `backlog_item_id` обязателен. Статусы, id плана
 * и прочие поля DTO не выдумываются.
 */
export function buildPlanItemCreate(
  input: PlanItemCreateInput,
): PayloadResult<ImplementationPlanItemCreate> {
  const backlogItemId = (input.backlog_item_id ?? "").trim()
  if (!backlogItemId) {
    return fail("Выберите элемент состава работ.")
  }
  const parsed = parsePlanItemFields(input)
  if (!parsed.ok) return parsed
  const { start, end, hours, dod, priority, orderIndex, reason } =
    parsed.payload
  return {
    ok: true,
    payload: {
      backlog_item_id: backlogItemId,
      plan_start_date: start,
      plan_end_date: end,
      man_hours: hours,
      dod_criteria: dod,
      priority,
      order_index: orderIndex,
      ...(reason ? { reason } : {}),
    },
  }
}

/**
 * `PATCH .../implementation-plans/{plan_id}/items/{item_id}`.
 * В тело попадают только изменённые поля DTO `ImplementationPlanItemUpdate`;
 * `priority: null` передаётся явно, если приоритет снят. `backlog_item_id`
 * не редактируется и не отправляется. `payload: null` — изменений нет.
 */
export function buildPlanItemPatch(
  original: Pick<
    ImplementationPlanItem,
    | "plan_start_date"
    | "plan_end_date"
    | "man_hours"
    | "dod_criteria"
    | "priority"
    | "order_index"
  >,
  input: PlanItemInput,
): PayloadResult<ImplementationPlanItemUpdate | null> {
  const parsed = parsePlanItemFields(input)
  if (!parsed.ok) return parsed
  const { start, end, hours, dod, priority, orderIndex, reason } =
    parsed.payload

  const payload: ImplementationPlanItemUpdate = {}
  if (start !== original.plan_start_date) payload.plan_start_date = start
  if (end !== original.plan_end_date) payload.plan_end_date = end
  if (hours !== Number(original.man_hours)) payload.man_hours = hours
  if (!sameStringList(dod, original.dod_criteria)) payload.dod_criteria = dod
  if (priority !== (original.priority ?? null)) payload.priority = priority
  if (orderIndex !== original.order_index) payload.order_index = orderIndex
  if (Object.keys(payload).length === 0) return { ok: true, payload: null }
  if (reason) payload.reason = reason
  return { ok: true, payload }
}
