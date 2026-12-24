/**
 * G-B08: чистые помощники экрана «Управленческие решения проекта»
 * (`/projects/:id/management-decisions`).
 *
 * Без React/DOM — покрываются `node --test`. Фильтры совпадают с backend
 * `GET /api/projects/{project_id}/management-decisions?status=&release_stage_id=`
 * (`routes/release_stages.py`): статус — одно из пяти значений
 * `ManagementDecisionStatus`, этап — UUID (неизвестный/пустой не отправляется).
 */
import type { ManagementDecisionStatus } from "../api/releaseStageApi.ts"

/** Статусы ManagementDecision в порядке backend-перечисления. */
export const MANAGEMENT_DECISION_STATUSES: readonly ManagementDecisionStatus[] = [
  "proposed",
  "approved",
  "sent",
  "implemented",
  "verified",
] as const

export interface ProjectDecisionFilters {
  status?: ManagementDecisionStatus
  release_stage_id?: string
}

/** Допустимый статус из query-параметра; неизвестное значение — без фильтра. */
export function normalizeDecisionStatusFilter(
  value: string | null | undefined,
): ManagementDecisionStatus | undefined {
  const raw = (value ?? "").trim()
  return (MANAGEMENT_DECISION_STATUSES as readonly string[]).includes(raw)
    ? (raw as ManagementDecisionStatus)
    : undefined
}

/** UUID этапа из query-параметра; пустое/пробельное значение — без фильтра. */
export function normalizeStageFilter(
  value: string | null | undefined,
): string | undefined {
  const raw = (value ?? "").trim()
  return raw || undefined
}

/**
 * Параметры запроса списка решений проекта: только заданные фильтры
 * (пустые ключи не отправляются, чтобы не слать `status=`/`release_stage_id=`).
 */
export function buildProjectDecisionFilters(
  status: string | null | undefined,
  releaseStageId: string | null | undefined,
): ProjectDecisionFilters {
  const normalizedStatus = normalizeDecisionStatusFilter(status)
  const stageId = normalizeStageFilter(releaseStageId)
  return {
    ...(normalizedStatus ? { status: normalizedStatus } : {}),
    ...(stageId ? { release_stage_id: stageId } : {}),
  }
}

/** Есть ли активные фильтры (для пустого состояния «измените фильтр»). */
export function hasActiveDecisionFilters(
  filters: ProjectDecisionFilters,
): boolean {
  return Boolean(filters.status || filters.release_stage_id)
}

/**
 * Ссылка на карточку решения в этапе: `ReleaseStagePage` читает `?decision=`
 * и подсвечивает/прокручивает карточку `decision-<id>`.
 */
export function decisionCardPath(
  projectId: string,
  decision: { id: string; release_stage_id: string },
): string {
  return (
    `/projects/${encodeURIComponent(projectId)}/stages/` +
    `${encodeURIComponent(decision.release_stage_id)}` +
    `?decision=${encodeURIComponent(decision.id)}`
  )
}

/** Маршрут экрана проектного списка ManagementDecision. */
export function projectManagementDecisionsPath(projectId: string): string {
  return `/projects/${encodeURIComponent(projectId)}/management-decisions`
}
