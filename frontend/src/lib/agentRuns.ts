import axios from "axios"
import type { HumanDecision, RunEvent, RunSummary, TraceSpan } from "@sod/agent-builder-editor"

/**
 * Чистые помощники рабочего места «Агенты» (волна 2.5, задачи 6.1–6.6).
 *
 * Контракт запусков — `docs/AGENT_BUILDER_INTEGRATION.md` §3: статусы
 * `queued | running | paused_human | succeeded | failed | cancelled |
 * budget_exceeded | guardrail_blocked`; события `{seq, type, payload,
 * created_at}`; трасса `{run, spans, events, summary}`. Модуль не делает
 * сетевых вызовов: транспорт — только `agentBuilderApi` → `apiClient`.
 */

export const TERMINAL_RUN_STATUSES: readonly string[] = [
  "succeeded",
  "failed",
  "cancelled",
  "budget_exceeded",
  "guardrail_blocked",
]

export const RUN_STATUS_LABELS: Record<string, string> = {
  queued: "В очереди",
  running: "Выполняется",
  paused_human: "Ждёт решения человека",
  succeeded: "Успешно завершён",
  failed: "Завершён с ошибкой",
  cancelled: "Отменён",
  budget_exceeded: "Превышен бюджет",
  guardrail_blocked: "Заблокирован ограждением",
}

/** Варианты фильтра истории (значение пустое — «все статусы»). */
export const RUN_STATUS_FILTER_OPTIONS: readonly { value: string; label: string }[] = [
  { value: "", label: "Все статусы" },
  ...Object.entries(RUN_STATUS_LABELS).map(([value, label]) => ({ value, label })),
]

export function isTerminalRunStatus(status: string | null | undefined): boolean {
  return typeof status === "string" && TERMINAL_RUN_STATUSES.includes(status)
}

export function runStatusLabel(status: string | null | undefined): string {
  if (!status) return "нет запуска"
  return RUN_STATUS_LABELS[status] ?? status
}

export function asRecord(value: unknown): Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {}
}

export function asText(value: unknown): string | null {
  return typeof value === "string" && value.trim() !== "" ? value : null
}

export function asNumber(value: unknown): number | null {
  if (typeof value === "number" && Number.isFinite(value)) return value
  if (typeof value === "string" && value.trim() !== "") {
    const parsed = Number(value)
    if (Number.isFinite(parsed)) return parsed
  }
  return null
}

export function formatDuration(ms: number | null | undefined): string {
  if (ms === null || ms === undefined || !Number.isFinite(ms)) return "—"
  if (ms < 1000) return `${Math.round(ms)} мс`
  return `${(ms / 1000).toFixed(1)} с`
}

export function formatNumber(value: number | null | undefined): string {
  return value === null || value === undefined || !Number.isFinite(value) ? "—" : String(value)
}

/** Идентификатор запуска СОД — целое число (в JSON может прийти строкой). */
export function runIdOf(value: unknown): number | null {
  const raw = asRecord(value).id
  const parsed = asNumber(raw)
  return parsed !== null && Number.isInteger(parsed) && parsed >= 0 ? parsed : null
}

/** Сырой ответ BFF `run` → `RunSummary` (id числом, статус строкой). */
export function normalizeRun(raw: unknown): RunSummary {
  const source = asRecord(raw)
  const id = runIdOf(source) ?? 0
  return {
    ...source,
    id,
    status: typeof source.status === "string" ? source.status : "queued",
  } as RunSummary
}

/** Сырые события → `RunEvent[]` (без мусорных записей). */
export function normalizeEvents(raw: unknown): RunEvent[] {
  if (!Array.isArray(raw)) return []
  const events: RunEvent[] = []
  for (const item of raw) {
    const record = asRecord(item)
    const seq = asNumber(record.seq)
    const type = asText(record.type)
    if (seq === null || type === null) continue
    events.push({
      seq,
      type,
      payload: asRecord(record.payload),
      created_at: asText(record.created_at),
    })
  }
  return mergeRunEvents([], events)
}

/** Сырые спаны → `TraceSpan[]`. */
export function normalizeSpans(raw: unknown): TraceSpan[] {
  if (!Array.isArray(raw)) return []
  const spans: TraceSpan[] = []
  for (const item of raw) {
    const record = asRecord(item)
    const id = asNumber(record.id)
    if (id === null) continue
    spans.push({
      id,
      parent_id: asNumber(record.parent_id),
      node_id: asText(record.node_id),
      kind: asText(record.kind) ?? "span",
      name: asText(record.name) ?? "—",
      status: asText(record.status) ?? "—",
      started_at: asText(record.started_at),
      ended_at: asText(record.ended_at),
      duration_ms: asNumber(record.duration_ms),
      model: asText(record.model),
      tokens_in: asNumber(record.tokens_in),
      tokens_out: asNumber(record.tokens_out),
      meta: asRecord(record.meta),
    })
  }
  return spans
}

/** Склеивает порции событий: без дублей по seq, по возрастанию seq. */
export function mergeRunEvents(
  previous: readonly RunEvent[],
  incoming: readonly RunEvent[],
): RunEvent[] {
  const bySeq = new Map<number, RunEvent>()
  for (const event of previous) bySeq.set(event.seq, event)
  for (const event of incoming) bySeq.set(event.seq, event)
  return [...bySeq.values()].sort((a, b) => a.seq - b.seq)
}

export interface EventsPageLike {
  events?: readonly RunEvent[]
  next_after_seq?: number | null
  has_more?: boolean
}

/**
 * Следующий курсор `after_seq`: максимум из текущего курсора, `next_after_seq`
 * и seq полученных событий. Курсор не уменьшается — повторный запрос не
 * дублирует уже полученные события.
 */
export function nextCursorFromPage(cursor: number, page: EventsPageLike): number {
  let next = Math.max(cursor, asNumber(page.next_after_seq) ?? 0)
  for (const event of page.events ?? []) {
    if (Number.isFinite(event.seq)) next = Math.max(next, event.seq)
  }
  return next
}

export interface HumanRequest {
  nodeId: string | null
  message: string
  options: string[]
  data: unknown
  /** seq события human.requested — ключ формы (не сбрасывается на каждом опросе). */
  seq: number | null
}

/** Последний запрос human.requested (сообщение, доступные решения, данные). */
export function humanRequestFromEvents(events: readonly RunEvent[]): HumanRequest | null {
  const ordered = [...events].sort((a, b) => a.seq - b.seq)
  for (let index = ordered.length - 1; index >= 0; index -= 1) {
    const event = ordered[index]
    if (event.type !== "human.requested") continue
    const payload = asRecord(event.payload)
    const options = Array.isArray(payload.options)
      ? payload.options.filter((item): item is string => typeof item === "string")
      : []
    return {
      nodeId: asText(payload.node_id),
      message: typeof payload.message === "string" ? payload.message : "",
      options,
      data: payload.data ?? null,
      seq: event.seq,
    }
  }
  return null
}

export const HUMAN_DECISION_LABELS: Record<HumanDecision, string> = {
  approve: "Одобрить",
  reject: "Отклонить",
  edit: "Отредактировать",
}

export const HUMAN_DECISION_ORDER: readonly HumanDecision[] = ["approve", "reject", "edit"]

export const EVENT_TYPE_LABELS: Record<string, string> = {
  "run.started": "Запуск начат",
  "run.finished": "Запуск завершён",
  "node.started": "Узел запущен",
  "node.finished": "Узел завершён",
  "tool.called": "Вызов инструмента",
  "tool.result": "Результат инструмента",
  "token.usage": "Расход токенов",
  "human.requested": "Запрошено решение человека",
  "human.decision": "Решение человека принято",
  "guardrail.triggered": "Сработало ограждение",
}

export function eventTypeLabel(type: string): string {
  return EVENT_TYPE_LABELS[type] ?? type
}

export interface EventDescription {
  label: string
  nodeId: string | null
  status: string | null
  durationMs: number | null
  tokensIn: number | null
  tokensOut: number | null
  tokensTotal: number | null
  model: string | null
  errorCode: string | null
  errorMessage: string | null
}

/** Описание события для ленты и шага воспроизведения. */
export function describeRunEvent(event: RunEvent): EventDescription {
  const payload = asRecord(event.payload)
  const type = event.type
  const nodeId = asText(payload.node_id)
  let status: string | null = null
  if (type === "node.finished" || type === "run.finished") {
    status = asText(payload.status)
  } else if (type === "tool.result") {
    status =
      asText(payload.status) ??
      (payload.ok === true ? "ok" : payload.ok === false ? "error" : null)
  } else if (type === "human.decision") {
    status = asText(payload.decision)
  } else if (type === "guardrail.triggered") {
    status = asText(payload.rule) ?? asText(payload.code)
  }

  let tokensIn = asNumber(payload.prompt_tokens) ?? asNumber(payload.tokens_in)
  let tokensOut = asNumber(payload.completion_tokens) ?? asNumber(payload.tokens_out)
  let tokensTotal = asNumber(payload.total_tokens)
  if (type === "token.usage" || type === "run.finished") {
    if (tokensTotal === null && (tokensIn !== null || tokensOut !== null)) {
      tokensTotal = (tokensIn ?? 0) + (tokensOut ?? 0)
    }
  } else {
    tokensIn = null
    tokensOut = null
    tokensTotal = null
  }

  return {
    label: eventTypeLabel(type),
    nodeId,
    status,
    durationMs: asNumber(payload.duration_ms),
    tokensIn,
    tokensOut,
    tokensTotal,
    model: asText(payload.model),
    errorCode: asText(payload.error_code),
    errorMessage: asText(payload.error_message),
  }
}

/** Активный узел: последний node.started без парного node.finished. */
export function activeNodeIdFromEvents(events: readonly RunEvent[]): string | null {
  const ordered = [...events].sort((a, b) => a.seq - b.seq)
  let active: string | null = null
  for (const event of ordered) {
    if (event.type === "run.started" || event.type === "run.finished") {
      active = null
      continue
    }
    const nodeId = asText(asRecord(event.payload).node_id)
    if (!nodeId) continue
    if (event.type === "node.started") active = nodeId
    else if (event.type === "node.finished" && active === nodeId) active = null
  }
  return active
}

/** Последний узел, упомянутый в событиях (для подписи активного шага). */
export function lastNodeIdFromEvents(events: readonly RunEvent[]): string | null {
  const ordered = [...events].sort((a, b) => a.seq - b.seq)
  for (let index = ordered.length - 1; index >= 0; index -= 1) {
    const nodeId = asText(asRecord(ordered[index].payload).node_id)
    if (nodeId) return nodeId
  }
  return null
}

export interface ReplayStep extends EventDescription {
  index: number
  seq: number
  type: string
  nodeType: string | null
  input: unknown
  output: unknown
  decision: string | null
  comment: string | null
  toolName: string | null
  span: {
    kind: string
    name: string
    status: string
    durationMs: number | null
    tokensIn: number | null
    tokensOut: number | null
    model: string | null
  } | null
}

const SPAN_KIND_BY_EVENT: Record<string, string> = {
  "token.usage": "llm",
  "tool.result": "tool",
  "guardrail.triggered": "guardrail",
  "human.requested": "human",
}

function findSpan(
  spans: readonly TraceSpan[],
  nodeId: string | null,
  eventType: string,
): TraceSpan | null {
  if (!nodeId) return null
  const forNode = spans.filter((span) => span.node_id === nodeId)
  if (forNode.length === 0) return null
  const kind = SPAN_KIND_BY_EVENT[eventType]
  if (kind) {
    const matched = forNode.filter((span) => span.kind === kind)
    if (matched.length > 0) return matched[matched.length - 1]
  }
  const nodes = forNode.filter((span) => span.kind === "node")
  return nodes.length > 0 ? nodes[nodes.length - 1] : forNode[forNode.length - 1]
}

/**
 * Шаги воспроизведения по сохранённым событиям и спанам трассы.
 * Чистая функция: никаких обращений к инструментам/LLM и сети.
 */
export function buildReplaySteps(
  events: readonly RunEvent[],
  spans: readonly TraceSpan[],
): ReplayStep[] {
  const ordered = [...events].sort((a, b) => a.seq - b.seq)
  return ordered.map((event, index) => {
    const payload = asRecord(event.payload)
    const base = describeRunEvent(event)
    const span = findSpan(spans, base.nodeId, event.type)
    const spanInfo = span
      ? {
          kind: span.kind,
          name: span.name,
          status: span.status,
          durationMs: asNumber(span.duration_ms),
          tokensIn: asNumber(span.tokens_in),
          tokensOut: asNumber(span.tokens_out),
          model: asText(span.model),
        }
      : null
    const tokensIn = base.tokensIn ?? spanInfo?.tokensIn ?? null
    const tokensOut = base.tokensOut ?? spanInfo?.tokensOut ?? null
    let tokensTotal = base.tokensTotal
    if (tokensTotal === null && (tokensIn !== null || tokensOut !== null)) {
      tokensTotal = (tokensIn ?? 0) + (tokensOut ?? 0)
    }
    return {
      ...base,
      index,
      seq: event.seq,
      type: event.type,
      nodeType: asText(payload.node_type),
      durationMs: base.durationMs ?? spanInfo?.durationMs ?? null,
      tokensIn,
      tokensOut,
      tokensTotal,
      model: base.model ?? spanInfo?.model ?? null,
      input: event.type === "tool.called" ? (payload.arguments ?? null) : event.type === "human.requested" ? (payload.data ?? null) : null,
      output: event.type === "tool.result" ? (payload.output ?? null) : null,
      decision: asText(payload.decision),
      comment: asText(payload.comment),
      toolName: asText(payload.tool_name) ?? asText(payload.tool),
      span: spanInfo,
    }
  })
}

/** Детерминированный (не случайный) ключ: тот же черновик → тот же ключ. */
export function deterministicIdempotencyKey(parts: {
  projectId: string
  target: string
  version?: number | null
  input: Record<string, unknown>
}): string {
  const payload = JSON.stringify([
    parts.projectId,
    parts.target,
    parts.version ?? null,
    canonicalJson(parts.input),
  ])
  return `gip-run-${stableHash(payload)}`
}

/** Стабильная сериализация JSON: ключи объектов сортируются рекурсивно. */
export function canonicalJson(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map((item) => canonicalJson(item)).join(",")}]`
  if (typeof value === "object" && value !== null) {
    const record = value as Record<string, unknown>
    const keys = Object.keys(record).sort()
    return `{${keys.map((key) => `${JSON.stringify(key)}:${canonicalJson(record[key])}`).join(",")}}`
  }
  return JSON.stringify(value) ?? "null"
}

/** 64-битный некриптографический хеш (cyrb53-подобный) → 14 hex-символов. */
export function stableHash(text: string): string {
  let h1 = 0xdeadbeef
  let h2 = 0x41c6ce57
  for (let index = 0; index < text.length; index += 1) {
    const code = text.charCodeAt(index)
    h1 = Math.imul(h1 ^ code, 2654435761)
    h2 = Math.imul(h2 ^ code, 1597334677)
  }
  h1 = Math.imul(h1 ^ (h1 >>> 16), 2246822507) ^ Math.imul(h2 ^ (h2 >>> 13), 3266489909)
  h2 = Math.imul(h2 ^ (h2 >>> 16), 2246822507) ^ Math.imul(h1 ^ (h1 >>> 13), 3266489909)
  const value = 4294967296 * (2097151 & h2) + (h1 >>> 0)
  return value.toString(16).padStart(14, "0")
}

export type RunInputParseResult =
  | { ok: true; value: Record<string, unknown> }
  | { ok: false; message: string }

/** Вход запуска: только корректный JSON-объект. */
export function parseRunInput(text: string): RunInputParseResult {
  let parsed: unknown
  try {
    parsed = JSON.parse(text)
  } catch {
    return { ok: false, message: "Входные данные должны быть корректным JSON." }
  }
  if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) {
    return {
      ok: false,
      message: 'Входные данные должны быть JSON-объектом, например {"query": "…"}.',
    }
  }
  return { ok: true, value: parsed as Record<string, unknown> }
}

export interface AgentServiceErrorView {
  title: string
  hint?: string
  detail?: string
  canRetry: boolean
  status: number | null
}

function errorBody(error: unknown): Record<string, unknown> {
  if (!axios.isAxiosError(error)) return {}
  return asRecord(error.response?.data)
}

/** Код/причина конфликта BFF 409: `reason` (СОД) или `sod_code`/`code`. */
export function conflictReason(error: unknown): string | null {
  const body = errorBody(error)
  return asText(body.reason) ?? asText(body.sod_code) ?? asText(body.code)
}

/**
 * Ошибка BFF → человеческий вид для раздела «Агенты» (6.5):
 * 503/504/сеть — «временно недоступно» + повтор; 403/404 — без повтора;
 * 409/422 — конфликт/замечания сервера.
 */
export function describeAgentServiceError(
  error: unknown,
  fallbackTitle: string,
): AgentServiceErrorView {
  if (!axios.isAxiosError(error)) {
    return {
      title: fallbackTitle,
      hint: error instanceof Error ? error.message : undefined,
      canRetry: true,
      status: null,
    }
  }
  const status = error.response?.status ?? null
  const body = errorBody(error)
  const serverDetail =
    typeof body.detail === "string" && body.detail.trim() ? body.detail : null
  const code = asText(body.code)
  const reason = asText(body.reason) ?? asText(body.sod_code)
  const technical = [status ? `Код ${status}` : null, serverDetail, code].filter(Boolean).join(": ")

  if (status === null) {
    return {
      title: "Нет связи с сервером",
      hint: "Проверьте подключение и повторите попытку.",
      canRetry: true,
      status: null,
    }
  }
  if (status === 503) {
    return {
      title: "Сервис агентов временно недоступен",
      hint: "Сервер СОД недоступен или интеграция выключена. Повторите попытку позже.",
      detail: technical || undefined,
      canRetry: true,
      status,
    }
  }
  if (status === 504) {
    return {
      title: "Сервер СОД не ответил вовремя",
      hint: "Операция не завершена. Повторите попытку позже.",
      detail: technical || undefined,
      canRetry: true,
      status,
    }
  }
  if (status === 403) {
    return { title: "Нет доступа", hint: serverDetail ?? undefined, detail: "Код 403", canRetry: false, status }
  }
  if (status === 404) {
    return { title: "Объект не найден", detail: technical || undefined, canRetry: false, status }
  }
  if (status === 409) {
    return {
      title: conflictReason(error) === "human_timeout" ? "Время ожидания решения истекло" : "Конфликт состояния запуска",
      hint:
        conflictReason(error) === "project_not_bound"
          ? "Проект не привязан к СОД — обратитесь к администратору."
          : conflictReason(error) === "human_timeout"
            ? "Пауза уже завершена — запуск не перезапускался."
            : (serverDetail ?? "Операция конфликтует с текущим состоянием запуска."),
      detail: [technical, reason].filter(Boolean).join(" · ") || undefined,
      canRetry: false,
      status,
    }
  }
  if (status === 422) {
    return {
      title: "Сервер отклонил данные",
      hint: serverDetail ?? "Проверьте правильность заполнения полей.",
      detail: technical || undefined,
      canRetry: false,
      status,
    }
  }
  return {
    title: fallbackTitle,
    hint: serverDetail ?? undefined,
    detail: technical || undefined,
    canRetry: true,
    status,
  }
}
