import { apiClient } from "./client"
import { implementationPlanApi } from "./implementationPlanApi"
import { gipApiPaths } from "@/lib/gipApiPaths"

// ====== Словарные типы (значения — как в backend enums) ======

/**
 * Стадия проекта — единый перечень из трёх стадий (контракт спайна ред. 2.3, §1.3):
 * `PP` — Предпроектная проработка (концепция, эскиз), `PD` — Проектная
 * документация, `RD` — Рабочая документация.
 *
 * Перечень совпадает со стороной СОД один-к-одному: `ПП`↔`PP`, `ПД`↔`PD`,
 * `РД`↔`RD`. Четвёртой стадии нет: перечень закрытый, алиасы стадий не вводятся.
 */
export type StageType = "PP" | "PD" | "RD"

export type ReleaseStageStatus =
  | "plan"
  | "in_progress"
  | "accepted"
  | "closed"
  | "cancelled"

export type MilestoneType = "acceptance" | "expertise"

export type BacklogItemState =
  | "draft"
  | "ready"
  | "in_progress"
  | "done"
  | "cancelled"

export type IncrementStatus =
  | "draft"
  | "ready"
  | "presented"
  | "accepted"
  | "accepted_with_remarks"
  | "rejected"

export type PresentationOutcomeStatus =
  | "accepted"
  | "accepted_with_remarks"
  | "rejected"

export type ManagementDecisionStatus =
  | "proposed"
  | "approved"
  | "sent"
  | "implemented"
  | "verified"

export type ManagementDecisionBasis = "bi_slice" | "rule" | "llm_proposal"

export type DecisionType = "decision" | "presentation" | "retrospective"

export type DecisionState =
  | "plan"
  | "in_progress"
  | "proposed"
  | "accepted"
  | "cancelled"
  | "replaced"

export type SpineContract = "K0" | "K1" | "K2" | "K3" | "K4" | "K5" | "K6"

/** Контракты, которые можно запросить через pull. */
export type PullContract = "K3" | "K4" | "K5"

export type SpineDirection = "to_sod" | "from_sod"

export type SpineCallStatus = "ok" | "failed" | "timeout" | "skipped"

/**
 * Статус pull. `partial` — СОД сам пометил данные неполными/приблизительными,
 * `not_ready` — конверт пришёл, но факта в нём нет (К4/К5): пустота не
 * выдаётся за успех.
 */
export type SpinePullStatus =
  | "ok"
  | "duplicate"
  | "rejected"
  | "partial"
  | "not_ready"

export type SlaType = "response" | "delivery" | "escalation"

export type RemarkSeverity = "blocking" | "major" | "minor"

/** Decimal из backend может прийти числом или строкой. */
export type DecimalLike = number | string

export function toNumber(value: DecimalLike | null | undefined): number {
  if (value === null || value === undefined) return 0
  const parsed = typeof value === "number" ? value : Number(value)
  return Number.isFinite(parsed) ? parsed : 0
}

// ====== Read-модели ======

export interface ReleaseStage {
  id: string
  project_id: string
  name: string
  stage: StageType
  status: ReleaseStageStatus
  planned_start_date: string | null
  planned_end_date: string | null
  actual_start_date: string | null
  actual_end_date: string | null
  section_codes: string[]
  result_ids: string[]
  created_at?: string | null
  updated_at?: string | null
}

export interface ReleaseStageMilestone {
  id: string
  release_stage_id: string
  formulation: string
  milestone_type: MilestoneType
  planned_date: string | null
  actual_date: string | null
  created_at?: string | null
  updated_at?: string | null
}

export interface BacklogItem {
  id: string
  project_id: string
  release_stage_id: string
  formulation: string
  estimate_norm_hours: DecimalLike
  priority: number
  section_code: string
  order_index: number
  state: BacklogItemState
  source_decision_id: string | null
  premise_ids: string[]
  created_at?: string | null
  updated_at?: string | null
}

/** Строка элемента состава в overview: элемент + последние факты К3/К5. */
export interface BacklogItemOverview {
  id: string
  formulation: string
  section_code: string
  estimate_norm_hours: DecimalLike
  priority: number
  order_index: number
  state: BacklogItemState
  external_id?: string | null
  increment_external_id?: string | null
  increment_status?: IncrementStatus | null
  presentation_outcome?: PresentationOutcomeStatus | null
  remarks_count?: number
  rfi_links?: BacklogItemRfiLink[]
  rfi_sla_overdue?: boolean
}

export interface BurnupSection {
  section_code: string
  accepted_norm_hours: DecimalLike
  total_norm_hours: DecimalLike
}

export interface K4IncrementNorm {
  external_id: string
  norm_hours_accepted: DecimalLike
}

/**
 * Полнота снимка К4. `empty`/`not_implemented` — данных ещё нет;
 * `partial` — СОД пометил данные неполными или приблизительными.
 */
export type K4DataState = "complete" | "partial" | "empty" | "not_implemented"

/** Что СОД сказал о своих данных К4 (причина для человека). */
export interface K4Completeness {
  state: K4DataState
  reason: string | null
  not_implemented: boolean
  /** Имена величин из `not_implemented[]`: что СОД не отдаёт (ред. 2.7). */
  not_implemented_fields?: string[]
  approximation: string | null
  basis: string | null
  missing: string[]
}

/**
 * `summary` снимка К4 ред. 2.7 (§4.1 контракта СОД).
 *
 * `approximation: true` — единственный машинно-читаемый признак того, что
 * `norm_hours_cycles_with_acceptance` — объём циклов с приёмкой, а **не**
 * принятые нормо-часы: показывать его как «принято» запрещено.
 * `norm_hours_per_accepted_cycle` — `null`, когда принятых циклов нет.
 */
export interface K4SpeedSummary {
  approximation?: boolean
  basis?: string | null
  cycles_total?: number | null
  cycles_accepted?: number | null
  increments_count?: number | null
  accepted_increments_count?: number | null
  unassigned_cycles?: number | null
  norm_hours_cycles_with_acceptance?: DecimalLike | null
  norm_hours_per_accepted_cycle?: DecimalLike | null
}

/** Строка `cycles[]` снимка К4 ред. 2.7: `wave_id` — непрозрачный ключ. */
export interface K4CycleRow {
  wave_id?: number | null
  wave_number?: number | null
  wave_status?: string | null
  increments_count?: number | null
  accepted_increments_count?: number | null
  tasks_count?: number | null
  norm_hours?: DecimalLike | null
  is_accepted?: boolean | null
  norm_hours_cycles_with_acceptance?: DecimalLike | null
}

/** Счётчики `summary` снимка К5 ред. 2.7 (§4.2): знаменатель у каждого нуля. */
export interface K5Summary {
  presentations_total?: number | null
  presentations_with_outcome?: number | null
  presentations_without_outcome?: number | null
  increments_with_outcome?: number | null
  increments_accepted?: number | null
  increments_accepted_with_remarks?: number | null
  increments_rejected?: number | null
}

/**
 * Полнота pull-снимка (К4/К5): состояния общие — у обоих контрактов пустой
 * конверт не является фактом. Отдельные имена нужны только ради читаемости
 * типов К5; форма полей та же, что у `K4Completeness`.
 */
export type PullDataState = K4DataState
export type PullCompleteness = K4Completeness

/** Снимок факта К3 (статус комплекта) или К4 (скорость/прогноз). */
export interface StageProgress {
  id: string
  release_stage_id: string
  contract: SpineContract
  external_id: string
  increment_status: IncrementStatus | null
  status_changed_at: string | null
  norm_hours_accepted: DecimalLike | null
  norm_hours_total: DecimalLike | null
  burnup: BurnupSection[]
  increments: K4IncrementNorm[]
  backlog_item_external_ids: string[]
  forecast_acceptance_date: string | null
  forecast_generated_at: string | null
  plan_deviation_norm_hours: DecimalLike | null
  plan_deviation_days: number | null
  /** Отчёт о покрытии разделов К3 (§5.8): null — строка не снимок покрытия. */
  coverage_applied: boolean | null
  section_scope: string[] | null
  section_coverage: SectionCoverageRow[] | null
  uncovered_sections: string[]
  out_of_scope_waves: number | null
  /** Полнота снимка К4/К5: null — ответ признаков неполноты не содержал. */
  data_state: PullDataState | null
  /** Причина/оговорки ответа (not_implemented, approximation, basis). */
  completeness: PullCompleteness | null
  /**
   * Проекции конверта ред. 2.7 из принятого факта: `summary` (К4 — сводка
   * скорости, К5 — счётчики этапа) и `cycles[]` (К4). `null`/`[]` — конверт
   * старой формы либо блок не передавался.
   */
  summary?: K4SpeedSummary | K5Summary | null
  cycles?: K4CycleRow[]
  /** Имена величин из `not_implemented[]` (ред. 2.7). */
  not_implemented_fields?: string[]
  source: string
  payload_version: string
  received_at: string
  created_at?: string | null
  updated_at?: string | null
}

/**
 * Состояние раздела в строке `section_coverage[]` контракта К3 (§5.8.1).
 *
 * `missing` — К3-4 вариант (б): раздела **нет** в актуальном составе проекта
 * (СОД не подставляет `archived`, а честно сообщает отсутствие). Значение вне
 * этого перечня контракт не описывает; приём его не отклоняет, поэтому тип
 * открыт — неизвестное состояние выводится как есть.
 */
export type SectionState = "active" | "archived" | "missing"

/** Строка `section_coverage[]` контракта К3 (§5.8.1). */
export interface SectionCoverageRow {
  code: string
  section_state: SectionState | (string & {})
  waves_count: number
  increments_count: number
  accepted_count: number
  has_gap: boolean
}

export interface PresentationRemark {
  external_id: string
  formulation: string
  severity: string
  section_code: string | null
  due_date: string | null
}

export interface RemarkAction {
  kind: string
  source_key: string | null
  remark_external_id: string | null
  object_id: string | null
  created_at: string | null
}

/** Минимальная карточка core Decision, созданного из К5. */
export interface DecisionRead {
  id: string
  formulation: string
  state: DecisionState
  decision_type?: DecisionType
  context?: string | null
  rationale?: string | null
  created_at?: string | null
}

/** Финальные статусы документа предъявления: А, В, С. */
export type DocumentStatusCode = "A" | "B" | "C"

/** Состояние комплекта/тома: три финальных + два промежуточных. */
export type PresentationSetState =
  | DocumentStatusCode
  | "under_review"
  | "annulled"

/** Статус одного документа (А/В/С); `null` — значение СОД не распознано. */
export interface PresentationDocumentStatus {
  status: DocumentStatusCode | null
  raw_status: string
  external_id: string | null
  title: string | null
  field: string | null
  recognized: boolean
}

/**
 * Статус комплекта/тома **как его прислал СОД**: наихудший статус документа
 * уже вычислен на стороне СОД и здесь не пересчитывается.
 */
export interface PresentationSetStatus {
  state: PresentationSetState | null
  raw_state: string
  field: string | null
  scope: string | null
  recognized: boolean
}

export interface PresentationOutcome {
  id: string
  release_stage_id: string
  external_id: string
  increment_external_id: string | null
  outcome: PresentationOutcomeStatus
  presented_at: string | null
  remarks: PresentationRemark[]
  backlog_item_external_ids: string[]
  source: string
  payload_version: string
  received_at: string
  decision?: DecisionRead | null
  created_tasks?: number
  /** Статусы документов А/В/С (пусто — СОД статусов не прислал). */
  document_statuses?: PresentationDocumentStatus[]
  /** Состояние комплекта/тома от СОД (включая промежуточные). */
  set_status?: PresentationSetStatus | null
}

export interface ManagementDecision {
  id: string
  project_id: string
  release_stage_id: string
  formulation: string
  rationale: string | null
  basis: ManagementDecisionBasis
  basis_ref: string | null
  status: ManagementDecisionStatus
  /** G-B08: автор черновика (аддитивное поле ManagementDecisionRead). */
  created_by?: string | null
  approved_by: string | null
  approved_at: string | null
  sent_at: string | null
  implemented_at: string | null
  verified_at: string | null
  created_at?: string | null
  updated_at?: string | null
}

/**
 * Тело `POST /api/projects/{project_id}/management-decisions` (G-B08,
 * `ManagementDecisionCreateIn`). Статус телом не принимается — создание
 * всегда `proposed`. `proposal_id` — необязательный id предложения-источника
 * из `GET /projects/{project_id}/decisions/proposals`; форма передаёт его
 * только когда предложение выбрано или введено вручную (чужое/несуществующее
 * → 404, отклонённое → 409).
 */
export interface ManagementDecisionDraftCreate {
  release_stage_id: string
  formulation: string
  basis: ManagementDecisionBasis
  basis_ref?: string | null
  rationale?: string | null
  proposal_id?: string | null
  reason?: string | null
}

/**
 * Тело `PATCH /api/projects/{project_id}/management-decisions/{decision_id}`
 * (G-B08, `ManagementDecisionUpdateIn`): все поля необязательны, меняется
 * только переданное; допустимо только для `proposed` (иначе 409).
 * `proposal_id` в DTO отсутствует — связь с предложением-источником задаётся
 * только при создании черновика.
 */
export interface ManagementDecisionDraftUpdate {
  formulation?: string
  rationale?: string | null
  basis?: ManagementDecisionBasis
  basis_ref?: string | null
  reason?: string | null
}

/**
 * Запись истории переходов ManagementDecision (G-B06/G-B08, G-F04).
 * DTO `GET /api/management-decisions/{id}/transitions`
 * (`ManagementDecisionTransitionRead`): только `action=status_transition`,
 * от старых к новым. `from_status=null` — создание черновика.
 */
export interface ManagementDecisionTransition {
  id: string
  decision_id: string
  from_status: string | null
  to_status: string | null
  actor_user_id: string | null
  actor_role: string | null
  reason: string | null
  proposal_id: string | null
  details: Record<string, unknown> | null
  created_at: string
}

export type ImplementationPlanStatus = "draft" | "ready" | "sent" | "failed"

/** Строка плана реализации (`ImplementationPlanItemRead`, G-B08). */
export interface ImplementationPlanItem {
  id: string
  implementation_plan_id: string
  backlog_item_id: string
  plan_start_date: string
  plan_end_date: string
  man_hours: DecimalLike
  dod_criteria: string[]
  priority: number | null
  order_index: number
  created_at?: string | null
  updated_at?: string | null
}

/** Версия плана реализации (`ImplementationPlanRead`, G-B08). */
export interface ImplementationPlan {
  id: string
  management_decision_id: string
  version: number
  status: ImplementationPlanStatus
  payload_version: string
  sent_at: string | null
  last_error: string | null
  items: ImplementationPlanItem[]
  created_at?: string | null
  updated_at?: string | null
}

export interface ImplementationPlanCreate {
  payload_version?: string | null
  reason?: string | null
}

export interface ImplementationPlanItemCreate {
  backlog_item_id: string
  plan_start_date: string
  plan_end_date: string
  man_hours: number
  dod_criteria: string[]
  priority?: number | null
  order_index?: number
  reason?: string | null
}

/**
 * Тело `PATCH .../implementation-plans/{plan_id}` (G-B08,
 * `ImplementationPlanUpdateIn`): меняется только `payload_version`.
 */
export interface ImplementationPlanUpdate {
  payload_version?: string
  reason?: string | null
}

/**
 * Тело `PATCH .../implementation-plans/{plan_id}/items/{item_id}` (G-B08,
 * `ImplementationPlanItemUpdate`): меняется только переданное; `priority=null`
 * явно снимает приоритет. `backlog_item_id` строки не редактируется.
 */
export interface ImplementationPlanItemUpdate {
  plan_start_date?: string
  plan_end_date?: string
  man_hours?: number
  dod_criteria?: string[]
  priority?: number | null
  order_index?: number
  reason?: string | null
}

export interface BacklogItemRfiLink {
  id: string
  backlog_item_id: string
  rfi_task_id: string
  sla_type: SlaType
  affects_forecast: boolean
  impact_days: number | null
  /**
   * Поля проекции чтения (`BacklogItemRfiLinkRead` в обзоре этапа и ответе
   * создания): срок RFI, его состояние и признак просрочки на дату обзора.
   * В строгом DTO создания они необязательны — отсюда `?`.
   */
  rfi_due_date?: string | null
  rfi_state?: string | null
  is_overdue?: boolean
  created_at?: string | null
  updated_at?: string | null
}

export interface ReleaseStageOverview {
  stage: ReleaseStage
  milestones: ReleaseStageMilestone[]
  backlog_items: BacklogItemOverview[]
  progress: StageProgress[]
  latest_k4?: StageProgress | null
  presentations: PresentationOutcome[]
  decisions?: DecisionRead[]
  rfi_links: BacklogItemRfiLink[]
  diagnostics: string[]
  forecast_source?: string
  generated_at?: string | null
}

export interface SpineCallLog {
  id: string
  contract: SpineContract
  direction: SpineDirection
  status: SpineCallStatus
  external_ids: string[]
  duration_ms: number | null
  error: string | null
  payload_version: string | null
  http_status: number | null
  request_id: string | null
  created_at: string
  updated_at?: string | null
}

export interface SpineOutboxCounters {
  pending: number
  in_flight: number
  sent: number
  dead: number
}

export interface SpineHealth {
  outbox: SpineOutboxCounters
  last_calls: SpineCallLog[]
  errors: string[]
}

export interface SpinePullResult {
  status: SpinePullStatus
  contract: SpineContract
  accepted: number
  duplicates: number
  diagnostics: string[]
}

export interface SpineSyncResult {
  status: string
  k1_status: string | null
  k2_status: string | null
  outbox_ids: string[]
  diagnostics: string[]
  skipped: boolean
  /**
   * Исход отказа СОД по области этапа (пакет Г9, контракт спайна ред. 2.5
   * §5.2.1). `null` — синхронизация прошла без отказа по области.
   */
  outcome?: SectionScopeOutcome | null
  /** Человеческий текст исхода: что произошло и что делать. */
  message?: string | null
  /** Коды области, которых нет в актуальном составе проекта СОД (К0-a). */
  unknown_section_codes?: string[]
}

/**
 * Отказ СОД по К2 (§5.2.1, §7.1, §8 Г9).
 *
 * `state_conflict` — семейство доменных конфликтов, поэтому исходов три и
 * тексты у них разные (аудит Г9, M1):
 * - `unknown_sections` — кода нет в актуальном составе К0-a: лечится
 *   обновлением состава и повтором того же действия;
 * - `external_id_mismatch` — внешний идентификатор занят другой записью в СОД
 *   (§7.1): обновление состава не поможет, нужен разбор на стороне СОД;
 * - `unrecognized_state_conflict` — причина не детализирована: честный общий
 *   текст, а не выдуманный диагноз.
 *
 * Это **не** сбой сети и не отказ схемы: этап просто не записан.
 */
export type SectionScopeOutcome =
  | "unknown_sections"
  | "external_id_mismatch"
  | "unrecognized_state_conflict"

const SECTION_SCOPE_OUTCOMES: readonly SectionScopeOutcome[] = [
  "unknown_sections",
  "external_id_mismatch",
  "unrecognized_state_conflict",
]

function isSectionScopeOutcome(value: unknown): value is SectionScopeOutcome {
  return SECTION_SCOPE_OUTCOMES.includes(value as SectionScopeOutcome)
}

/** Разобранный отказ по области — то, что человеку нужно показать. */
export interface SectionScopeRefusal {
  outcome: SectionScopeOutcome
  message: string
  unknownSectionCodes: string[]
}

/**
 * Узнать в ошибке запроса отказ СОД по К2.
 *
 * Возвращает `null` для всех остальных ответов (другие `409`, `422`, `403`,
 * `404`, сеть): их разбор остаётся прежним, и подменять их диагнозом про К0-a
 * нельзя — причина другая (§5.2.1, «Почему 409, а не 422»). Текст берётся из
 * ответа **как есть**: список кодов в нём уже полный, дописывать его повторно
 * не нужно.
 */
export function sectionScopeRefusal(
  error: unknown,
): SectionScopeRefusal | null {
  if (typeof error !== "object" || error === null) return null
  const response = (
    error as { response?: { data?: unknown; status?: number } }
  ).response
  if (response?.status !== 409) return null
  const data = response.data
  if (typeof data !== "object" || data === null) return null
  const candidate = data as {
    outcome?: unknown
    message?: unknown
    unknown_section_codes?: unknown
  }
  if (!isSectionScopeOutcome(candidate.outcome)) return null
  if (typeof candidate.message !== "string" || !candidate.message.trim()) {
    return null
  }
  const codes = Array.isArray(candidate.unknown_section_codes)
    ? candidate.unknown_section_codes.map((code) => String(code))
    : []
  return {
    outcome: candidate.outcome,
    message: hideUuids(candidate.message),
    unknownSectionCodes: codes,
  }
}

// ====== Запросы ======

export interface ReleaseStageSyncRequest {
  contracts?: SpineContract[]
  goal_candidate?: null
  force?: boolean
}

export interface RfiLinkCreate {
  rfi_task_id: string
  sla_type?: SlaType
  affects_forecast?: boolean
  impact_days?: number | null
}

// ====== API-клиент ======

// Pull-маршруты адресуются **кодом проекта в пути** (вариант A смены
// адресации): адрес называет периметр, по которому гвард изоляции проверяет
// членство, и он же уходит в СОД. `stageId` остаётся телом — ключ этапа.
const PULL_PATHS: Record<PullContract, string> = {
  K3: "k3",
  K4: "k4",
  K5: "k5",
}

export const releaseStageApi = {
  async fetchStages(projectId: string): Promise<ReleaseStage[]> {
    const { data } = await apiClient.get<ReleaseStage[]>("/release-stages", {
      params: { project_id: projectId },
    })
    return data
  },

  async fetchOverview(stageId: string): Promise<ReleaseStageOverview> {
    const { data } = await apiClient.get<ReleaseStageOverview>(
      `/release-stages/${stageId}/overview`,
    )
    return data
  },

  async fetchStageDecisions(stageId: string): Promise<ManagementDecision[]> {
    const { data } = await apiClient.get<ManagementDecision[]>(
      "/management-decisions",
      { params: { release_stage_id: stageId } },
    )
    return data
  },

  async fetchDecision(decisionId: string): Promise<ManagementDecision> {
    const { data } = await apiClient.get<ManagementDecision>(
      `/management-decisions/${decisionId}`,
    )
    return data
  },

  async fetchSpineHealth(): Promise<SpineHealth> {
    const { data } = await apiClient.get<SpineHealth>("/spine/health")
    return data
  },

  async syncStage(
    stageId: string,
    payload: ReleaseStageSyncRequest = {},
  ): Promise<SpineSyncResult> {
    const { data } = await apiClient.post<SpineSyncResult>(
      `/release-stages/${stageId}/sync`,
      { contracts: ["K1", "K2"], goal_candidate: null, force: false, ...payload },
    )
    return data
  },

  async pullContract(
    projectCode: string,
    stageId: string,
    contract: PullContract,
  ): Promise<SpinePullResult> {
    const { data } = await apiClient.post<SpinePullResult>(
      `/spine/projects/${encodeURIComponent(projectCode)}/pull/${PULL_PATHS[contract]}`,
      { release_stage_id: stageId },
    )
    return data
  },

  async fetchDecisionTransitions(
    decisionId: string,
  ): Promise<ManagementDecisionTransition[]> {
    const { data } = await apiClient.get<ManagementDecisionTransition[]>(
      `/management-decisions/${decisionId}/transitions`,
    )
    return data
  },

  async approveDecision(
    decisionId: string,
    reason?: string | null,
  ): Promise<ManagementDecision> {
    const { data } = await apiClient.post<ManagementDecision>(
      `/management-decisions/${decisionId}/approve`,
      reason ? { reason } : undefined,
    )
    return data
  },

  async sendDecision(
    decisionId: string,
    reason?: string | null,
  ): Promise<SpineSyncResult> {
    const { data } = await apiClient.post<SpineSyncResult>(
      `/management-decisions/${decisionId}/send`,
      reason ? { reason } : undefined,
    )
    return data
  },

  async updateDecisionStatus(
    decisionId: string,
    status: "implemented" | "verified",
    reason?: string | null,
  ): Promise<ManagementDecision> {
    const { data } = await apiClient.patch<ManagementDecision>(
      `/management-decisions/${decisionId}`,
      { status, ...(reason ? { reason } : {}) },
    )
    return data
  },

  /** `POST /api/projects/{project_id}/management-decisions` — черновик (201, всегда proposed). */
  async createDecisionDraft(
    projectId: string,
    payload: ManagementDecisionDraftCreate,
  ): Promise<ManagementDecision> {
    const { data } = await apiClient.post<ManagementDecision>(
      gipApiPaths.projectDecisions(projectId),
      payload,
    )
    return data
  },

  /** `GET /api/projects/{project_id}/management-decisions?status=&release_stage_id=` */
  async fetchProjectDecisions(
    projectId: string,
    filters: {
      status?: ManagementDecisionStatus
      release_stage_id?: string
    } = {},
  ): Promise<ManagementDecision[]> {
    const { data } = await apiClient.get<ManagementDecision[]>(
      gipApiPaths.projectDecisions(projectId),
      { params: filters },
    )
    return data
  },

  /** `PATCH /api/projects/{project_id}/management-decisions/{decision_id}` — правка черновика. */
  async updateDecisionDraft(
    projectId: string,
    decisionId: string,
    payload: ManagementDecisionDraftUpdate,
  ): Promise<ManagementDecision> {
    const { data } = await apiClient.patch<ManagementDecision>(
      gipApiPaths.decisionDraft(projectId, decisionId),
      payload,
    )
    return data
  },

  // План реализации (G-B08): HTTP-вызовы живут в `implementationPlanApi`;
  // методы оставлены тонкими делегатами для существующих вызывающих.
  async fetchImplementationPlans(
    projectId: string,
    decisionId: string,
  ): Promise<ImplementationPlan[]> {
    return implementationPlanApi.listByDecision(projectId, decisionId)
  },

  async getImplementationPlan(
    projectId: string,
    planId: string,
  ): Promise<ImplementationPlan> {
    return implementationPlanApi.getById(projectId, planId)
  },

  async createImplementationPlan(
    projectId: string,
    decisionId: string,
    payload: ImplementationPlanCreate = {},
  ): Promise<ImplementationPlan> {
    return implementationPlanApi.create(projectId, decisionId, payload)
  },

  async updateImplementationPlan(
    projectId: string,
    planId: string,
    payload: ImplementationPlanUpdate,
  ): Promise<ImplementationPlan> {
    return implementationPlanApi.update(projectId, planId, payload)
  },

  async markImplementationPlanReady(
    projectId: string,
    planId: string,
    reason?: string | null,
  ): Promise<ImplementationPlan> {
    return implementationPlanApi.markReady(projectId, planId, reason)
  },

  async addImplementationPlanItem(
    projectId: string,
    planId: string,
    payload: ImplementationPlanItemCreate,
  ): Promise<ImplementationPlanItem> {
    return implementationPlanApi.addItem(projectId, planId, payload)
  },

  async updateImplementationPlanItem(
    projectId: string,
    planId: string,
    itemId: string,
    payload: ImplementationPlanItemUpdate,
  ): Promise<ImplementationPlanItem> {
    return implementationPlanApi.updateItem(projectId, planId, itemId, payload)
  },

  async removeImplementationPlanItem(
    projectId: string,
    planId: string,
    itemId: string,
    reason?: string | null,
  ): Promise<void> {
    return implementationPlanApi.removeItem(projectId, planId, itemId, reason)
  },

  async createRfiLink(
    backlogItemId: string,
    payload: RfiLinkCreate,
  ): Promise<BacklogItemRfiLink> {
    const { data } = await apiClient.post<BacklogItemRfiLink>(
      `/backlog-items/${backlogItemId}/rfi-links`,
      payload,
    )
    return data
  },
}

const UUID_PATTERN =
  /[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/gi

/** Внутренние UUID не показываются в тексте UI (план 5.3 §0 п. 4). */
export function hideUuids(text: string): string {
  return text.replace(UUID_PATTERN, "…")
}

/** Человекочитаемый текст ошибки HTTP без вывода внутренних идентификаторов. */
export function describeApiError(error: unknown): string {
  if (
    typeof error === "object" &&
    error !== null &&
    "response" in error &&
    typeof (error as { response?: unknown }).response === "object"
  ) {
    const response = (
      error as { response?: { data?: { detail?: unknown }; status?: number } }
    ).response
    const detail = response?.data?.detail
    if (typeof detail === "string" && detail.trim()) {
      return hideUuids(detail)
    }
    if (response?.status === 403) return "Действие доступно только ГИПу"
    if (response?.status === 401) return "Требуется авторизация"
    if (response?.status === 404) return "Запись не найдена"
    if (response?.status) return `Ошибка запроса (${response.status})`
  }
  if (error instanceof Error && error.message) return hideUuids(error.message)
  return "Неизвестная ошибка запроса"
}
