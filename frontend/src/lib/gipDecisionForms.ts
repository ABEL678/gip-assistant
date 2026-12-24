/**
 * G-B08: чистые помощники форм черновика решения и плана реализации.
 *
 * Без React/DOM — покрываются `node --test`. Собирают ровно те тела, которые
 * принимает backend (`backend/src/application/dto/management_decision.py`):
 *  - `ManagementDecisionCreateIn` / `ManagementDecisionUpdateIn`;
 *  - `ImplementationPlanUpdateIn` — только `payload_version` (+ `reason`);
 *  - `ImplementationPlanItemUpdate` — только изменённые поля строки.
 *
 * Правила валидации повторяют серверные (длины, диапазоны, даты, DoD), чтобы
 * не отправлять заведомо неверный запрос; окончательно проверяет сервер
 * (400/409/422 → понятный текст в UI). Статус, `project_id`, `version`,
 * `order_index`/`priority` в чужих DTO и `backlog_item_id` строки при правке
 * не выдумываются и в тело не попадают.
 */
import type {
  ImplementationPlan,
  ImplementationPlanItem,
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
function cleanOptional(value: string): string | null {
  const text = value.trim()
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
}

export const EMPTY_DECISION_DRAFT_INPUT: DecisionDraftInput = {
  formulation: "",
  rationale: "",
  basis: "",
  basis_ref: "",
  reason: "",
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
  }
}

/**
 * `POST /api/projects/{project_id}/management-decisions`.
 * `release_stage_id` — этап из адреса/карточки; статус не передаётся.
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
  return {
    ok: true,
    payload: {
      release_stage_id: releaseStageId,
      formulation,
      basis: input.basis,
      rationale,
      basis_ref: basisRef,
      ...(reason ? { reason } : {}),
    },
  }
}

/**
 * `PATCH /api/projects/{project_id}/management-decisions/{decision_id}`.
 * Возвращает `payload: null`, если менять нечего (запрос не нужен, сервер
 * ответил бы 200 без записи журнала).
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
