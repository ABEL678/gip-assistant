/**
 * Журнал вызовов LLM (T16, R1): подписи, форматирование, пагинация.
 *
 * Модуль чистый (без React и axios), чтобы отображение проверялось через
 * `node --test` (`frontend/tests/llm-call-log.test.ts`) — в проекте нет
 * тестового раннера React, а новые зависимости добавлять нельзя.
 *
 * Неизвестные коды не роняют экран: показываются как есть; `null`/пусто — «—».
 */

import type {
  LLMCallLogParams,
  LLMCallOutcome,
  LLMProviderName,
} from "../api/adminLlmApi"

/** Строк на страницу журнала (default backend — 50). */
export const LLM_CALL_LOG_LIMIT = 50

/** Подписи провайдеров (Спека T16 §9): + `mock` для dev/CI. */
export const LLM_PROVIDER_LABELS: Record<LLMProviderName, string> = {
  qwen: "Qwen (локальная)",
  openai_compatible: "OpenAI-совместимый",
  mock: "Mock (dev/CI)",
}

/** Значения `LLMProviderName` в порядке отображения (в т.ч. для zod-enum). */
export const LLM_PROVIDER_VALUES = [
  "qwen",
  "openai_compatible",
  "mock",
] as const satisfies readonly LLMProviderName[]

/** Уровни чувствительности → человекочитаемые подписи. */
export const LLM_SENSITIVITY_LABELS: Record<string, string> = {
  green: "Зелёный",
  yellow: "Жёлтый",
  red: "Красный",
}

export type LlmSensitivityTone = "done" | "review" | "attention" | "wait"

const LLM_SENSITIVITY_TONES: Record<string, LlmSensitivityTone> = {
  green: "done",
  yellow: "review",
  red: "attention",
}

/** Исходы вызова → русские подписи. */
export const LLM_CALL_OUTCOME_LABELS: Record<LLMCallOutcome, string> = {
  ok: "Успех",
  refused: "Отказ",
  error: "Ошибка",
}

export type LlmOutcomeBadgeVariant =
  | "secondary"
  | "default"
  | "destructive"
  | "outline"

const LLM_CALL_OUTCOME_VARIANTS: Record<string, LlmOutcomeBadgeVariant> = {
  ok: "secondary",
  refused: "default",
  error: "destructive",
}

/** Коды причин → человекочитаемые подписи (Спека T16 §9). */
export const LLM_CALL_REASON_LABELS: Record<string, string> = {
  yellow_external_forbidden:
    "Жёлтый уровень × внешний LLM запрещён (ОВ-1)",
  red_external_forbidden: "Красный уровень: внешний LLM запрещён",
  settings_unavailable: "Нет активной настройки LLM",
  adapter_unavailable: "Не удалось подготовить провайдер (ключ/адаптер)",
  provider_error: "Ошибка провайдера",
}

/** Пустое значение ячейки/подписи. */
export const EMPTY_VALUE = "—"

function labelOrRaw(
  value: string | null | undefined,
  labels: Record<string, string>,
): string {
  if (value == null) return EMPTY_VALUE
  const trimmed = value.trim()
  if (!trimmed) return EMPTY_VALUE
  return labels[trimmed] ?? trimmed
}

export function providerLabel(value: string | null | undefined): string {
  return labelOrRaw(value, LLM_PROVIDER_LABELS)
}

export function sensitivityLabel(value: string | null | undefined): string {
  return labelOrRaw(value, LLM_SENSITIVITY_LABELS)
}

export function sensitivityTone(
  value: string | null | undefined,
): LlmSensitivityTone {
  if (value == null) return "wait"
  return LLM_SENSITIVITY_TONES[value.trim()] ?? "wait"
}

export function outcomeLabel(value: string | null | undefined): string {
  return labelOrRaw(value, LLM_CALL_OUTCOME_LABELS)
}

/** Тон `Badge` для исхода: ok — обычный, refused — заметный, error — destructive. */
export function outcomeBadgeVariant(value: string): LlmOutcomeBadgeVariant {
  return LLM_CALL_OUTCOME_VARIANTS[value] ?? "outline"
}

export function reasonLabel(value: string | null | undefined): string {
  return labelOrRaw(value, LLM_CALL_REASON_LABELS)
}

/** Модель: снимок имени на момент вызова; пусто → «—». */
export function modelLabel(value: string | null | undefined): string {
  if (value == null) return EMPTY_VALUE
  const trimmed = value.trim()
  return trimmed || EMPTY_VALUE
}

/** Время записи в `ru-RU` (как `formatDate` админки); невалидная дата → «—». */
export function formatCallTime(value: string | null | undefined): string {
  if (!value) return EMPTY_VALUE
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return EMPTY_VALUE
  return date.toLocaleString("ru-RU")
}

/** Короткий идентификатор проекта для таблицы (полный UUID — в `title`). */
export function shortProjectId(value: string | null | undefined): string {
  if (value == null) return EMPTY_VALUE
  const trimmed = value.trim()
  if (!trimmed) return EMPTY_VALUE
  return trimmed.length > 8 ? `${trimmed.slice(0, 8)}…` : trimmed
}

/** UUID в каноническом формате 8-4-4-4-12 (как принимает backend `UUID`). */
export function isValidUuid(value: string): boolean {
  return /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(
    value.trim(),
  )
}

/**
 * Query для `GET /admin/llm/calls` без лишних значений: `undefined`, пустой
 * `project_id`, `offset <= 0` (default backend) не отправляются.
 */
export function normalizeCallLogParams(
  params: LLMCallLogParams,
): Record<string, string | number> {
  const query: Record<string, string | number> = {}
  const projectId = params.project_id?.trim()
  if (projectId) query.project_id = projectId
  if (params.outcome) query.outcome = params.outcome
  if (params.limit !== undefined && Number.isFinite(params.limit)) {
    query.limit = params.limit
  }
  if (
    params.offset !== undefined &&
    Number.isFinite(params.offset) &&
    params.offset > 0
  ) {
    query.offset = params.offset
  }
  return query
}

export function canGoPrev(offset: number): boolean {
  return offset > 0
}

export function canGoNext(offset: number, limit: number, total: number): boolean {
  return limit > 0 && offset + limit < total
}

export function nextCallLogOffset(offset: number, limit: number): number {
  return Math.max(0, offset) + Math.max(1, limit)
}

export function prevCallLogOffset(offset: number, limit: number): number {
  return Math.max(0, offset - Math.max(1, limit))
}

/** Счётчик под таблицей: сколько строк реально показано из всего `total`. */
export function callLogRangeLabel(shown: number, total: number): string {
  return `Показано ${shown} из ${total}`
}
