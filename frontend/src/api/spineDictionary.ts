/**
 * Словарь подписей и палитры статусов шага 5.3 (план §4.1, Т1/Т4).
 *
 * Единственный источник подписей для UI релиз-этапа: если подпись нужна
 * в нескольких компонентах — берётся отсюда. Подписи статусов комплектов
 * текстуально совпадают с палитрой СОД (provisional до подтверждения
 * таблицы ТЗ 4.0 §2 — решение владельца №8).
 */
import type {
  BacklogItemState,
  DecisionState,
  DecisionType,
  DocumentStatusCode,
  IncrementStatus,
  ManagementDecisionStatus,
  MilestoneType,
  PresentationOutcomeStatus,
  PresentationSetState,
  ReleaseStageStatus,
  RemarkSeverity,
  SlaType,
  SpineCallStatus,
  SpineContract,
  StageType,
} from "./releaseStageApi"

// ====== Подписи ======

export const INCREMENT_STATUS_LABELS: Record<IncrementStatus, string> = {
  draft: "Черновик",
  ready: "Готов к предъявлению",
  presented: "Предъявлен",
  accepted: "Принят",
  accepted_with_remarks: "Принят с замечаниями",
  rejected: "Отклонён",
}

export const PRESENTATION_OUTCOME_LABELS: Record<
  PresentationOutcomeStatus,
  string
> = {
  accepted: "Принят",
  accepted_with_remarks: "Принят с замечаниями",
  rejected: "Отклонён",
}

export const MANAGEMENT_DECISION_STATUS_LABELS: Record<
  ManagementDecisionStatus,
  string
> = {
  proposed: "Предложено",
  approved: "Утверждено",
  sent: "Передано",
  implemented: "Реализовано",
  verified: "Проверено",
}

export const DECISION_TYPE_LABELS: Record<DecisionType, string> = {
  decision: "Решение",
  presentation: "Предъявление",
  retrospective: "Разбор",
}

export const DECISION_STATE_LABELS: Record<DecisionState, string> = {
  plan: "В плане",
  in_progress: "В работе",
  proposed: "Предложено",
  accepted: "Принято",
  cancelled: "Отменено",
  replaced: "Заменено",
}

export const SLA_LABELS: Record<SlaType, string> = {
  response: "Реакция",
  delivery: "Поставка",
  escalation: "Эскалация",
}

export const SEVERITY_LABELS: Record<RemarkSeverity, string> = {
  blocking: "Блокирующее",
  major: "Существенное",
  minor: "Незначительное",
}

export const MILESTONE_TYPE_LABELS: Record<MilestoneType, string> = {
  acceptance: "Приёмка",
  expertise: "Экспертиза",
}

/**
 * Стадии проекта — ровно три, по контракту спайна ред. 2.3, §1.3.
 * Перечень закрытый: четвертой стадии нет, алиасы стадий не вводятся.
 */
export const STAGE_TYPE_LABELS: Record<StageType, string> = {
  PP: "Предпроектная проработка",
  PD: "Проектная документация",
  RD: "Рабочая документация",
}

export const RELEASE_STAGE_STATUS_LABELS: Record<ReleaseStageStatus, string> = {
  plan: "В плане",
  in_progress: "В работе",
  accepted: "Принят",
  closed: "Закрыт",
  cancelled: "Отменён",
}

export const BACKLOG_ITEM_STATE_LABELS: Record<BacklogItemState, string> = {
  draft: "Черновик",
  ready: "Готов к работе",
  in_progress: "В работе",
  done: "Завершён",
  cancelled: "Отменён",
}

export const SPINE_CONTRACT_LABELS: Record<SpineContract, string> = {
  K0: "К0 Состав разделов",
  K1: "К1 Состав работ",
  K2: "К2 Календарь этапа",
  K3: "К3 Комплекты",
  K4: "К4 Скорость",
  K5: "К5 Предъявления",
  // Г11 (§3.7): разовое задание ГИП → СОД — исходящий поток, не pull.
  K6: "К6 Задание в СОД",
}

export const SPINE_CALL_STATUS_LABELS: Record<SpineCallStatus, string> = {
  ok: "Успешно",
  failed: "Ошибка",
  timeout: "Таймаут",
  skipped: "Пропущено",
}

// ====== Порядок статусов ======

export const MANAGEMENT_DECISION_STATUS_ORDER: ManagementDecisionStatus[] = [
  "proposed",
  "approved",
  "sent",
  "implemented",
  "verified",
]

export const INCREMENT_STATUS_ORDER: IncrementStatus[] = [
  "draft",
  "ready",
  "presented",
  "accepted",
  "accepted_with_remarks",
  "rejected",
]

// ====== Палитра статусов (T4: семантика цвета) ======

export const STATUS_TONE = {
  neutral: "bg-muted text-foreground",
  info: "bg-blue-100 text-blue-800",
  progress: "bg-amber-100 text-amber-900",
  success: "bg-green-100 text-green-800",
  warning: "bg-amber-100 text-amber-900",
  danger: "bg-red-100 text-red-800",
  muted: "bg-zinc-200 text-zinc-800",
} as const

export type StatusTone = keyof typeof STATUS_TONE

export const INCREMENT_STATUS_TONE: Record<IncrementStatus, StatusTone> = {
  draft: "muted",
  ready: "info",
  presented: "progress",
  accepted: "success",
  accepted_with_remarks: "warning",
  rejected: "danger",
}

export const PRESENTATION_OUTCOME_TONE: Record<
  PresentationOutcomeStatus,
  StatusTone
> = {
  accepted: "success",
  accepted_with_remarks: "warning",
  rejected: "danger",
}

/**
 * Подписи статусов документа предъявления А/В/С (решение владельца).
 *
 * А — согласовано без замечаний; В — согласовано с замечаниями (неблокирующие);
 * С — не согласовано / на доработку (блокирующие замечания).
 */
export const DOCUMENT_STATUS_LABELS: Record<DocumentStatusCode, string> = {
  A: "А — согласовано без замечаний",
  B: "В — согласовано с замечаниями",
  C: "С — не согласовано, на доработку",
}

/** Палитра статусов документа: А — зелёный, В — жёлтый, С — красный. */
export const DOCUMENT_STATUS_TONE: Record<DocumentStatusCode, StatusTone> = {
  A: "success",
  B: "warning",
  C: "danger",
}

/**
 * Подписи состояния комплекта/тома.
 *
 * Финальные статусы (А/В/С) приходят из СОД уже наихудшими по документам —
 * ГИП их не пересчитывает. `under_review`/`annulled` — промежуточные
 * состояния, показываются нейтрально.
 */
export const SET_STATE_LABELS: Record<PresentationSetState, string> = {
  A: "А — согласовано без замечаний",
  B: "В — согласовано с замечаниями",
  C: "С — не согласовано, на доработку",
  under_review: "на согласовании",
  annulled: "аннулирован",
}

/** Палитра состояния комплекта/тома: финальные — по тяжести, промежуточные — нейтрально. */
export const SET_STATE_TONE: Record<PresentationSetState, StatusTone> = {
  A: "success",
  B: "warning",
  C: "danger",
  under_review: "neutral",
  annulled: "neutral",
}

export const MANAGEMENT_DECISION_STATUS_TONE: Record<
  ManagementDecisionStatus,
  StatusTone
> = {
  proposed: "neutral",
  approved: "info",
  sent: "progress",
  implemented: "success",
  verified: "success",
}

export const DECISION_STATE_TONE: Record<DecisionState, StatusTone> = {
  plan: "neutral",
  in_progress: "progress",
  proposed: "warning",
  accepted: "success",
  cancelled: "muted",
  replaced: "muted",
}

export const SEVERITY_TONE: Record<string, StatusTone> = {
  blocking: "danger",
  major: "warning",
  minor: "info",
}

export const MILESTONE_TYPE_TONE: Record<MilestoneType, StatusTone> = {
  acceptance: "info",
  expertise: "progress",
}

export const RELEASE_STAGE_STATUS_TONE: Record<ReleaseStageStatus, StatusTone> = {
  plan: "neutral",
  in_progress: "progress",
  accepted: "success",
  closed: "muted",
  cancelled: "danger",
}

export const SPINE_CALL_STATUS_TONE: Record<SpineCallStatus, StatusTone> = {
  ok: "success",
  failed: "danger",
  timeout: "warning",
  skipped: "muted",
}

/**
 * Подписи состояния раздела в строке покрытия К3 (§5.8.1 ред. 2.6).
 *
 * `missing` (К3-4 вариант (б)) — раздела нет в составе проекта: это не «архив»
 * и не «действует», человек должен видеть именно отсутствие.
 */
export const SECTION_STATE_LABELS: Record<string, string> = {
  active: "действующий",
  archived: "архив — раздел есть в проекте, не выпускается",
  missing: "раздел отсутствует в составе проекта",
}

/** Палитра состояний раздела: отсутствие заметнее архива. */
export const SECTION_STATE_TONE: Record<string, StatusTone> = {
  active: "success",
  archived: "muted",
  missing: "danger",
}

/**
 * Предикат `missing` — рядом со словарём, а не литералом на странице.
 *
 * `missing` (К3-4 вариант (б)) — раздела нет в составе проекта. Единственное
 * место, где это значение сравнивается на фронте; палитра берётся из
 * `SECTION_STATE_TONE` (один источник тона).
 */
export function sectionIsMissing(state: string | null | undefined): boolean {
  return state === "missing"
}

/**
 * Тон бейджа непокрытого раздела: отсутствие — из словаря палитры,
 * остальные непокрытые разделы — предупреждение (не ошибка).
 */
export function uncoveredSectionTone(
  state: string | null | undefined,
): StatusTone {
  if (!sectionIsMissing(state)) return "warning"
  return SECTION_STATE_TONE.missing ?? "danger"
}

export function toneClass(tone: StatusTone | undefined | null): string {
  return STATUS_TONE[tone ?? "neutral"]
}

/** Подпись по словарю; неизвестное значение выводится как есть. */
export function dictionaryLabel(
  labels: Record<string, string>,
  value: string | null | undefined,
): string {
  if (!value) return "—"
  return labels[value] ?? value
}
