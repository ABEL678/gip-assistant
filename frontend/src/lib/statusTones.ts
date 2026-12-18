/**
 * Тон бейджа статуса по значениям домена (Спека §2.3, §5.7; ТЗ §5.7).
 *
 * Один смысл — один цвет: маппинг кодов (из `api/*Api.ts`) в семь тонов
 * StatusBadge. Подписи остаются в словарях `api/*` / `spineDictionary`.
 * Просрочка — вычисляемый признак (`overdue_days`), а не статус Task.
 */
import type { ActionState } from "@/api/actionApi"
import type { DecisionState } from "@/api/decisionApi"
import type { LifecycleStatus } from "@/api/documentEnums"
import type { CrossTaskStatus } from "@/api/matrixApi"
import type { GoalState, VerificationStatus } from "@/api/goalApi"
import type {
  DocumentStatusCode,
  PresentationSetState,
  ReleaseStageStatus,
} from "@/api/releaseStageApi"
import type { RfiState } from "@/api/rfiApi"
import type { TaskStatus } from "@/api/tasksApi"
import type { StatusTone } from "@/components/StatusBadge"

export type { StatusTone }

export const GOAL_STATE_TONE: Record<GoalState, StatusTone> = {
  plan: "wait",
  in_progress: "progress",
  achieved: "done",
  cancelled: "canceled",
}

export const DECISION_STATE_TONE: Record<DecisionState, StatusTone> = {
  plan: "wait",
  in_progress: "progress",
  accepted: "done",
  cancelled: "canceled",
  replaced: "closed",
}

export const TASK_STATUS_TONE: Record<TaskStatus, StatusTone> = {
  NOT_STARTED: "wait",
  IN_PROGRESS: "progress",
  REVIEW: "review",
  REWORK: "attention",
  DONE: "done",
  CANCELLED: "canceled",
}

/** Статус пары разделов в матрице смежников (подписи — в `api/matrixApi.ts`). */
export const CROSS_TASK_STATUS_TONE: Record<CrossTaskStatus, StatusTone> = {
  NOT_STARTED: "wait",
  IN_PROGRESS: "progress",
  WAITING_INFO: "review",
  DONE: "done",
  OVERDUE: "attention",
}

export const ACTION_STATE_TONE: Record<ActionState, StatusTone> = {
  plan: "wait",
  in_progress: "progress",
  done: "done",
  overdue: "attention",
  cancelled: "canceled",
}

export const VERIFICATION_STATUS_TONE: Record<VerificationStatus, StatusTone> = {
  confirmed: "done",
  requires_check: "review",
  no_data: "wait",
  not_confirmed: "attention",
  changed_silently: "attention",
}

export const RFI_STATE_TONE: Record<RfiState, StatusTone> = {
  open: "wait",
  sent: "progress",
  answered: "review",
  registered: "done",
  closed: "closed",
  escalated: "attention",
}

/** Статусы документов/комплектов А/В/С (Спека §2.3, ТЗ §5.7). */
export const DOCUMENT_STATUS_TONE: Record<DocumentStatusCode, StatusTone> = {
  A: "done",
  B: "review",
  C: "attention",
}

/**
 * Жизненный цикл документа ГОСТ (черновик → согласование → архив).
 *
 * Это не А/В/С-статус комплекта (`DOCUMENT_STATUS_TONE`): здесь — стадия
 * существования карточки документа. «На рассмотрении» и «нормоконтроль» —
 * один смысл «требует проверки», поэтому оба — `review`.
 */
export const DOCUMENT_LIFECYCLE_TONE: Record<LifecycleStatus, StatusTone> = {
  DRAFT: "wait",
  IN_REVIEW: "review",
  NORMOCONTROL: "review",
  APPROVED: "done",
  ARCHIVED: "closed",
  ANNULLED: "canceled",
  REPLACED: "closed",
}

/** Статус релиз-этапа (Спека §2.3; подписи — в `spineDictionary`). */
export const RELEASE_STAGE_STATUS_TONE: Record<ReleaseStageStatus, StatusTone> = {
  plan: "wait",
  in_progress: "progress",
  accepted: "done",
  closed: "closed",
  cancelled: "canceled",
}

/** Состояние комплекта/тома: финальные А/В/С + промежуточные. */
export const PRESENTATION_SET_STATE_TONE: Record<PresentationSetState, StatusTone> = {
  A: "done",
  B: "review",
  C: "attention",
  under_review: "progress",
  annulled: "canceled",
}
