import { graphCard, makeGraph, ok, type MockedClient } from "./fixtures"

/** Общие данные/маршруты для тестов рабочего места «Агенты» (волна 2.5). */
export const PROJECT = "p1"
export const BASE = `/agent-builder/projects/${PROJECT}`
export const project = { id: PROJECT, name: "Объект 1", code: "P-1", stage: "PD" }
export const template = {
  id: "builtin:qa",
  name: "QA-агент",
  description: "Проверки",
  mode: "workflow",
  builtin: true,
  graph_json: makeGraph("t", "QA-агент"),
}
export { graphCard }

export type ApiResult = Promise<{ data: unknown }>
type GetConfig = { params?: Record<string, unknown>; headers?: Record<string, string> } | undefined
type PostConfig = { params?: Record<string, unknown>; headers?: Record<string, string> } | undefined

export interface ClientRoutes {
  get?: (url: string, config?: GetConfig) => ApiResult | undefined
  post?: (url: string, body?: unknown, config?: PostConfig) => ApiResult | undefined
  put?: (url: string, body?: unknown, config?: PostConfig) => ApiResult | undefined
}

/** Подменяет методы apiClient: незаданный маршрут → отклонённый промис. */
export function installClient(client: MockedClient, routes: ClientRoutes): void {
  client.get.mockReset()
  client.post.mockReset()
  client.put.mockReset()
  client.patch.mockReset()
  client.delete.mockReset()
  client.get.mockImplementation((url: string, config?: GetConfig) => {
    const result = routes.get?.(url, config)
    return result ?? Promise.reject(new Error(`unexpected GET ${url}`))
  })
  client.post.mockImplementation((url: string, body?: unknown, config?: PostConfig) => {
    const result = routes.post?.(url, body, config)
    return result ?? Promise.reject(new Error(`unexpected POST ${url}`))
  })
  client.put.mockImplementation((url: string, body?: unknown, config?: PostConfig) => {
    const result = routes.put?.(url, body, config)
    return result ?? Promise.reject(new Error(`unexpected PUT ${url}`))
  })
  client.patch.mockImplementation(() => Promise.reject(new Error("unexpected PATCH")))
  client.delete.mockImplementation(() => Promise.reject(new Error("unexpected DELETE")))
}

export interface RunRow {
  id: number
  status: string
  graph_id?: number
  graph_version?: number
  input?: Record<string, unknown>
  output?: Record<string, unknown>
  error_code?: string
  error_message?: string
  tokens_in?: number
  tokens_out?: number
  created_at?: string
}

export function makeRun(overrides: Partial<RunRow> = {}): RunRow {
  return {
    id: 7,
    status: "running",
    graph_id: 7,
    graph_version: 2,
    input: { query: "Проверь" },
    tokens_in: 0,
    tokens_out: 0,
    created_at: "2026-12-25T10:00:00Z",
    ...overrides,
  }
}

const TERMINAL_EVENTS = [
  { seq: 1, type: "run.started", payload: {} },
  { seq: 2, type: "node.started", payload: { node_id: "llm_1" } },
  {
    seq: 3,
    type: "token.usage",
    payload: {
      node_id: "llm_1",
      prompt_tokens: 10,
      completion_tokens: 5,
      total_tokens: 15,
      duration_ms: 1200,
      model: "demo-model",
    },
  },
  { seq: 4, type: "node.finished", payload: { node_id: "llm_1", status: "ok", duration_ms: 1200 } },
  {
    seq: 5,
    type: "run.finished",
    payload: { status: "succeeded", total_tokens: 15, prompt_tokens: 10, completion_tokens: 5 },
  },
]

export function terminalEvents(runId = 7, status = "succeeded") {
  return {
    schema_version: "agent-builder-v1",
    run_id: runId,
    status,
    is_terminal: true,
    events: TERMINAL_EVENTS.map((event) =>
      event.type === "run.finished" ? { ...event, payload: { ...event.payload, status } } : event,
    ),
    next_after_seq: 5,
    has_more: false,
  }
}

export function terminalTrace(runId = 7) {
  return {
    schema_version: "agent-builder-v1",
    run_id: runId,
    run: { id: runId, status: "succeeded", graph_id: 7 },
    events: TERMINAL_EVENTS,
    spans: [
      {
        id: 1,
        parent_id: null,
        node_id: "llm_1",
        kind: "llm",
        name: "LLM-шаг",
        status: "ok",
        duration_ms: 1200,
        model: "demo-model",
        tokens_in: 10,
        tokens_out: 5,
        meta: { prompt: "[masked]" },
      },
      {
        id: 2,
        parent_id: 1,
        node_id: "llm_1",
        kind: "node",
        name: "Узел ответа",
        status: "ok",
        duration_ms: 1250,
        tokens_in: null,
        tokens_out: null,
        meta: {},
      },
    ],
    summary: { tokens_in: 10, tokens_out: 5 },
  }
}

export function pausedEvents(runId = 7) {
  return {
    schema_version: "agent-builder-v1",
    run_id: runId,
    status: "paused_human",
    is_terminal: false,
    events: [
      { seq: 1, type: "run.started", payload: {} },
      {
        seq: 2,
        type: "human.requested",
        payload: {
          node_id: "human_1",
          message: "Проверьте ответ агента",
          options: ["approve", "reject", "edit"],
          data: { answer: "черновик" },
        },
      },
    ],
    next_after_seq: 2,
    has_more: false,
  }
}

export function resumedEvents(runId = 7, status = "succeeded") {
  return {
    schema_version: "agent-builder-v1",
    run_id: runId,
    status,
    is_terminal: status !== "running",
    events: [
      { seq: 3, type: "human.decision", payload: { node_id: "human_1", decision: "approve" } },
      { seq: 4, type: "node.started", payload: { node_id: "end" } },
      { seq: 5, type: "run.finished", payload: { status } },
    ],
    next_after_seq: 5,
    has_more: false,
  }
}

export interface WorkspaceState {
  graphs?: unknown[]
  templates?: unknown[]
  runs?: RunRow[]
  meta?: unknown
  events?: (runId: number, afterSeq: number) => unknown
  trace?: (runId: number) => unknown
  runDetail?: (runId: number, callIndex: number) => RunRow
  runsError?: unknown
  graphsError?: unknown
  templatesError?: unknown
}

/** Базовый GET-обработчик рабочего места: проект, meta, графы, шаблоны, запуски, события, трасса. */
export function workspaceGet(state: WorkspaceState = {}) {
  let detailCalls = 0
  return (url: string, config?: GetConfig): ApiResult | undefined => {
    if (url === `/projects/${PROJECT}`) return ok(project)
    if (url === "/agent-builder/meta") return state.meta ? ok(state.meta) : ok({ enabled: true, schema_version: "1" })
    if (url === `${BASE}/graphs`) {
      if (state.graphsError) return Promise.reject(state.graphsError)
      const graphs = state.graphs ?? [graphCard]
      return ok({ schema_version: "1", graphs, count: graphs.length })
    }
    if (url === `${BASE}/templates`) {
      if (state.templatesError) return Promise.reject(state.templatesError)
      const templates = state.templates ?? [template]
      return ok({ schema_version: "1", templates, count: templates.length })
    }
    if (url === `${BASE}/runs`) {
      if (state.runsError) return Promise.reject(state.runsError)
      const runs = state.runs ?? []
      return ok({ schema_version: "1", runs, count: runs.length })
    }
    const events = url.match(new RegExp(`^${escapeRegExp(BASE)}/runs/(\\d+)/events$`))
    if (events) {
      const runId = Number(events[1])
      const afterSeq = Number(config?.params?.after_seq ?? 0)
      return ok(state.events ? state.events(runId, afterSeq) : terminalEvents(runId))
    }
    const trace = url.match(new RegExp(`^${escapeRegExp(BASE)}/runs/(\\d+)/trace$`))
    if (trace) {
      const runId = Number(trace[1])
      return ok(state.trace ? state.trace(runId) : terminalTrace(runId))
    }
    const detail = url.match(new RegExp(`^${escapeRegExp(BASE)}/runs/(\\d+)$`))
    if (detail) {
      const runId = Number(detail[1])
      detailCalls += 1
      const row = state.runDetail
        ? state.runDetail(runId, detailCalls)
        : makeRun({
            id: runId,
            status: "succeeded",
            tokens_in: 10,
            tokens_out: 5,
            output: { answer: "Готово" },
          })
      return ok({ schema_version: "1", run: row })
    }
    return undefined
  }
}

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")
}

/** Конфиг-обёртка: параметры axios-вызова apiClient.get(url, config). */
export function getCallConfig(client: MockedClient, index: number): GetConfig {
  return client.get.mock.calls[index]?.[1] as GetConfig
}

/** Параметры GET-вызова к маршруту истории запусков. */
export function runsListParams(client: MockedClient): Record<string, unknown>[] {
  return client.get.mock.calls
    .filter((call) => call[0] === `${BASE}/runs` && !String(call[0]).match(/\/runs\/\d+/))
    .map((call) => ((call[1] as GetConfig)?.params ?? {}) as Record<string, unknown>)
}
