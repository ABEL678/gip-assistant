import { beforeEach, describe, expect, it, vi } from "vitest"
import { EditorApiError } from "@sod/agent-builder-editor"
import type { EditorGraphJson } from "@sod/agent-builder-editor"

vi.mock("@/api/client", () => ({
  apiClient: {
    get: vi.fn(),
    post: vi.fn(),
    put: vi.fn(),
    patch: vi.fn(),
    delete: vi.fn(),
  },
}))

import { apiClient } from "@/api/client"
import {
  agentBuilderRoute,
  createGipEditorApi,
  normalizeIssues,
  toEditorApiError,
} from "@/lib/agentBuilderAdapter"
import { bffError, graphCard, makeGraph, ok, type MockedClient } from "./fixtures"

const client = apiClient as unknown as MockedClient
const PROJECT = "11111111-2222-3333-4444-555555555555"
const graph = makeGraph("Привет") as unknown as EditorGraphJson

function makeApi(onNavigate?: (url: string) => void) {
  return createGipEditorApi({ projectId: PROJECT, graphId: 7, onNavigate })
}

beforeEach(() => {
  client.get.mockReset()
  client.post.mockReset()
  client.put.mockReset()
})

describe("GIP-адаптер EditorApi: маршруты BFF и маппинг ответов", () => {
  it("validateGraph → POST .../validate, {valid, errors, warnings} → {is_valid, issues}", async () => {
    client.post.mockReturnValue(
      ok({
        valid: false,
        errors: [
          { severity: "error", code: "invalid_field", message: "Пустой промпт", node_id: "llm_1", path: "data.prompt" },
        ],
        warnings: [{ severity: "warning", code: "soft", message: "Предупреждение" }],
      }),
    )
    const res = await makeApi().validateGraph(graph)
    expect(client.post).toHaveBeenCalledTimes(1)
    const [url, body] = client.post.mock.calls[0]
    expect(url).toBe(`/agent-builder/projects/${PROJECT}/validate`)
    expect(body).toEqual({ graph_json: graph })
    expect(res.is_valid).toBe(false)
    expect(res.issues).toHaveLength(2)
    expect(res.issues[0]).toMatchObject({ code: "invalid_field", node_id: "llm_1", path: "data.prompt" })
  })

  it("saveGraphVersion → PUT .../graphs/{id} {graph_json, base_version} → {graph, version{...}}", async () => {
    client.put.mockReturnValue(
      ok({
        schema_version: "1",
        graph: { ...graphCard, current_version: 5, graph_json: graph },
        version: 5,
      }),
    )
    const res = await makeApi().saveGraphVersion(graph, 4)
    const [url, body] = client.put.mock.calls[0]
    expect(url).toBe(`/agent-builder/projects/${PROJECT}/graphs/7`)
    expect(body).toEqual({ graph_json: graph, base_version: 4 })
    expect(res.version.version).toBe(5)
    expect(res.version.created_at).toBe("2026-12-25T10:00:00Z")
    expect(res.graph).toMatchObject({ id: 7, name: "Поддержка" })
  })

  it("getGraphDetail → GET .../graphs/{id} → current_version/versions", async () => {
    client.get.mockReturnValue(
      ok({ graph: { ...graphCard, graph_json: graph }, version: 4 }),
    )
    const res = await makeApi().getGraphDetail()
    expect(client.get.mock.calls[0][0]).toBe(`/agent-builder/projects/${PROJECT}/graphs/7`)
    expect(res.current_version).toBe(4)
    expect(res.versions).toEqual([{ version: 4 }])
    expect(res.graph).toMatchObject({ id: 7, graph_json: graph })
  })

  it("getGraphVersion(n) → GET .../graphs/{id}?version=n → {version: VersionDetail}", async () => {
    client.get.mockReturnValue(
      ok({ graph: { ...graphCard, graph_json: graph }, version: 3 }),
    )
    const res = await makeApi().getGraphVersion(3)
    const [url, config] = client.get.mock.calls[0]
    expect(url).toBe(`/agent-builder/projects/${PROJECT}/graphs/7`)
    expect(config).toMatchObject({ params: { version: 3 } })
    expect(res.version.version).toBe(3)
    expect(res.version.graph_json).toEqual(graph)
  })

  it("importGraph без target → POST .../graphs (новый граф, created: true)", async () => {
    client.post.mockReturnValue(
      ok({ graph: { ...graphCard, id: 9, name: "Из шаблона", graph_json: graph }, version: 1 }),
    )
    const res = await makeApi().importGraph({ graph: graph as unknown as Record<string, unknown>, name: "Из шаблона" })
    const [url, body] = client.post.mock.calls[0]
    expect(url).toBe(`/agent-builder/projects/${PROJECT}/graphs`)
    expect(body).toEqual({ name: "Из шаблона", mode: "workflow", graph })
    expect(res.created).toBe(true)
    expect(res.graph).toMatchObject({ id: 9 })
    expect(res.version.version).toBe(1)
  })

  it("importGraph с target_graph_id → PUT .../graphs/{id} с base_version (created: false)", async () => {
    client.put.mockReturnValue(
      ok({ graph: { ...graphCard, graph_json: graph }, version: 3 }),
    )
    const res = await makeApi().importGraph({ graph: graph as unknown as Record<string, unknown>, target_graph_id: 7, base_version: 2 })
    const [url, body] = client.put.mock.calls[0]
    expect(url).toBe(`/agent-builder/projects/${PROJECT}/graphs/7`)
    expect(body).toEqual({ graph_json: graph, base_version: 2 })
    expect(res.created).toBe(false)
    expect(res.version.version).toBe(3)
  })

  it("importGraph с base_version=0 берёт актуальную версию из GET .../graphs/{id}", async () => {
    client.get.mockReturnValue(ok({ graph: { ...graphCard, current_version: 4 }, version: 4 }))
    client.put.mockReturnValue(ok({ graph: { ...graphCard, graph_json: graph }, version: 5 }))
    const res = await makeApi().importGraph({ graph: graph as unknown as Record<string, unknown>, target_graph_id: 7, base_version: 0 })
    expect(client.put.mock.calls[0][1]).toEqual({ graph_json: graph, base_version: 4 })
    expect(res.version.version).toBe(5)
  })

  it("createRun → POST .../runs с Idempotency-Key, {graph: number, version, input}", async () => {
    client.post.mockReturnValue(ok({ run: { id: 12, status: "queued" } }))
    const res = await makeApi().createRun({ graph: 7, version: 5, input: { query: "Проверь RFI" } })
    const [url, body, config] = client.post.mock.calls[0]
    expect(url).toBe(`/agent-builder/projects/${PROJECT}/runs`)
    // К7: graph/version — целые числа; строка даёт 422 invalid_field в СОД.
    expect(body).toEqual({ graph: 7, version: 5, input: { query: "Проверь RFI" } })
    expect(typeof (body as { graph: unknown }).graph).toBe("number")
    expect(typeof (body as { version: unknown }).version).toBe("number")
    const key = (config as { headers?: Record<string, string> }).headers?.["Idempotency-Key"]
    expect(typeof key).toBe("string")
    expect((key as string).length).toBeGreaterThan(0)
    expect(res.run).toMatchObject({ id: 12, status: "queued" })
  })

  it("listRuns/events/trace/cancel/resume → маршруты BFF запусков", async () => {
    const api = makeApi()
    client.get.mockReturnValueOnce(ok({ runs: [{ id: 12, status: "succeeded" }], count: 1 }))
    const runs = await api.listRuns()
    expect(client.get.mock.calls[0][0]).toBe(`/agent-builder/projects/${PROJECT}/runs`)
    expect(client.get.mock.calls[0][1]).toMatchObject({ params: { graph: "7" } })
    expect(runs).toMatchObject({ count: 1 })

    client.get.mockReturnValueOnce(
      ok({ run_id: 12, status: "running", is_terminal: false, events: [], next_after_seq: 4, has_more: false }),
    )
    await api.getRunEvents(12, 3)
    expect(client.get.mock.calls[1][0]).toBe(`/agent-builder/projects/${PROJECT}/runs/12/events`)
    expect(client.get.mock.calls[1][1]).toMatchObject({ params: { after_seq: 3 } })

    client.get.mockReturnValueOnce(ok({ run: { id: 12, status: "succeeded" }, spans: [], events: [], summary: {} }))
    await api.getRunTrace(12)
    expect(client.get.mock.calls[2][0]).toBe(`/agent-builder/projects/${PROJECT}/runs/12/trace`)

    client.post.mockReturnValueOnce(ok({ run: { id: 12, status: "cancelled" } }))
    await api.cancelRun(12)
    expect(client.post.mock.calls[0][0]).toBe(`/agent-builder/projects/${PROJECT}/runs/12/cancel`)
    expect(client.post.mock.calls[0][1]).toEqual({})

    client.post.mockReturnValueOnce(ok({ run: { id: 12, status: "running" } }))
    await api.resumeRun(12, { decision: "approve", data: { ok: true }, comment: "годно" })
    expect(client.post.mock.calls[1][0]).toBe(`/agent-builder/projects/${PROJECT}/runs/12/resume`)
    expect(client.post.mock.calls[1][1]).toEqual({ decision: "approve", data: { ok: true }, comment: "годно" })
  })

  it("editorUrlForGraph/navigate → маршрут вкладки «Агенты» и onNavigate хоста", () => {
    const onNavigate = vi.fn()
    const api = makeApi(onNavigate)
    expect(agentBuilderRoute(PROJECT, 9)).toBe(`/projects/${PROJECT}/agents?graph=9`)
    expect(agentBuilderRoute(PROJECT)).toBe(`/projects/${PROJECT}/agents`)
    expect(api.editorUrlForGraph(9)).toBe(`/projects/${PROJECT}/agents?graph=9`)
    api.navigate("/projects/x/agents?graph=1")
    expect(onNavigate).toHaveBeenCalledWith("/projects/x/agents?graph=1")
  })
})

describe("GIP-адаптер EditorApi: ошибки BFF → EditorApiError", () => {
  it("409 state_conflict/version_conflict → EditorApiError(409, 'version_conflict')", async () => {
    client.put.mockRejectedValue(
      bffError(409, {
        detail: "Конфликт версий: граф на сервере изменён.",
        code: "agent_builder_conflict",
        sod_code: "state_conflict",
        reason: "version_conflict",
      }),
    )
    const error = await makeApi().saveGraphVersion(graph, 1).catch((e: unknown) => e)
    expect(error).toBeInstanceOf(EditorApiError)
    const apiError = error as EditorApiError
    expect(apiError.status).toBe(409)
    expect(apiError.code).toBe("version_conflict")
    expect(apiError.message).toContain("Конфликт версий")
    expect(apiError.issues).toEqual([])
  })

  it("422 invalid_graph → EditorApiError(422, 'invalid_graph', issues СОД с node_id/path)", async () => {
    client.put.mockRejectedValue(
      bffError(422, {
        detail: "Граф не прошёл валидацию.",
        code: "agent_builder_validation_error",
        sod_code: "invalid_graph",
        issues: [
          { severity: "error", code: "invalid_field", message: "Сервер отклонил промпт", node_id: "llm_1", path: "data.prompt" },
        ],
      }),
    )
    const error = await makeApi().saveGraphVersion(graph, 1).catch((e: unknown) => e)
    expect(error).toBeInstanceOf(EditorApiError)
    const apiError = error as EditorApiError
    expect(apiError.status).toBe(422)
    expect(apiError.code).toBe("invalid_graph")
    expect(apiError.issues).toHaveLength(1)
    expect(apiError.issues[0]).toMatchObject({
      severity: "error",
      code: "invalid_field",
      message: "Сервер отклонил промпт",
      node_id: "llm_1",
      path: "data.prompt",
    })
  })

  it("прочие статусы: 403/404/503 → код BFF и человеческий текст", () => {
    const forbidden = toEditorApiError(
      bffError(403, { detail: "Недостаточно прав", code: "agent_builder_forbidden", sod_code: "forbidden" }),
    )
    expect(forbidden.status).toBe(403)
    expect(forbidden.code).toBe("agent_builder_forbidden")
    expect(forbidden.message).toBe("Недостаточно прав")

    const notFound = toEditorApiError(bffError(404, { detail: "Объект не найден", code: "agent_builder_not_found" }))
    expect(notFound.code).toBe("agent_builder_not_found")

    const disabled = toEditorApiError(bffError(503, { detail: "Конструктор отключён", code: "agent_builder_disabled" }))
    expect(disabled.status).toBe(503)
    expect(disabled.message).toBe("Конструктор отключён")
  })

  it("сетевая ошибка (без response) → EditorApiError(0, 'network_error')", async () => {
    client.get.mockRejectedValue(Object.assign(new Error("Network Error"), { isAxiosError: true }))
    const error = await makeApi().getGraphDetail().catch((e: unknown) => e)
    expect(error).toBeInstanceOf(EditorApiError)
    expect((error as EditorApiError).status).toBe(0)
    expect((error as EditorApiError).code).toBe("network_error")
  })

  it("отмена запроса (AbortSignal) пробрасывается как есть, не EditorApiError", async () => {
    const canceled = Object.assign(new Error("canceled"), { isAxiosError: true, __CANCEL__: true })
    client.get.mockRejectedValue(canceled)
    const error = await makeApi().getGraphDetail().catch((e: unknown) => e)
    expect(error).toBe(canceled)
    expect(error).not.toBeInstanceOf(EditorApiError)
  })

  it("normalizeIssues: неподходящие элементы отбрасываются, обязательные поля восполняются", () => {
    const issues = normalizeIssues([
      null,
      "text",
      { message: "Без кода" },
      { code: "x", message: "" },
      { severity: "warning", code: "w", message: "Ок" },
    ])
    expect(issues).toHaveLength(2)
    expect(issues[0]).toMatchObject({ severity: "error", code: "validation_error", message: "Без кода" })
    expect(issues[1]).toMatchObject({ severity: "warning", code: "w", message: "Ок" })
  })
})

function idempotencyKeyOf(call: unknown[] | undefined): string {
  const config = call?.[2] as { headers?: Record<string, string> } | undefined
  return config?.headers?.["Idempotency-Key"] ?? ""
}

describe("GIP-адаптер EditorApi: идемпотентность запуска редактора", () => {
  it("createRun шлёт номер графа числом, даже если вызывающий передал строку", async () => {
    client.post.mockReturnValue(ok({ run: { id: 12, status: "queued" } }))
    const api = makeApi()
    await api.createRun({ graph: "7" as unknown as number, version: "5" as unknown as number, input: {} })
    const body = client.post.mock.calls[0][1] as { graph: unknown; version: unknown }
    expect(body.graph).toBe(7)
    expect(body.version).toBe(5)
    expect(typeof body.graph).toBe("number")
    expect(typeof body.version).toBe("number")
  })

  it("нечисловой селектор → EditorApiError(422) без запроса в BFF", async () => {
    const api = makeApi()
    const error = await api
      .createRun({ graph: "g-1" as unknown as number, version: 5, input: {} })
      .catch((e: unknown) => e)
    expect(error).toBeInstanceOf(EditorApiError)
    expect((error as EditorApiError).status).toBe(422)
    expect((error as EditorApiError).code).toBe("invalid_run_selector")
    expect(client.post).not.toHaveBeenCalled()
  })

  it("ретрай после таймаута (504) → тот же ключ; повторный ответ 200 с тем же run обрабатывается; явный новый запуск после успеха → новый ключ", async () => {
    client.post.mockRejectedValueOnce(
      bffError(504, { detail: "Таймаут СОД", code: "agent_builder_timeout" }),
    )
    // SOD уже создал запуск: повтор с тем же ключом отвечает 200 с тем же run.
    client.post.mockReturnValueOnce(ok({ run: { id: 12, status: "queued" } }))
    client.post.mockReturnValueOnce(ok({ run: { id: 13, status: "queued" } }))
    const api = makeApi()
    const payload = { graph: 7, version: 5, input: { query: "Проверь RFI" } }

    const failed = await api.createRun(payload).catch((e: unknown) => e)
    expect(failed).toBeInstanceOf(EditorApiError)
    expect((failed as EditorApiError).status).toBe(504)

    const replayed = await api.createRun({ graph: 7, version: 5, input: { query: "Проверь RFI" } })
    expect(replayed.run).toMatchObject({ id: 12, status: "queued" })
    expect(client.post).toHaveBeenCalledTimes(2)
    expect(idempotencyKeyOf(client.post.mock.calls[1])).toBe(idempotencyKeyOf(client.post.mock.calls[0]))
    expect(client.post.mock.calls[1][1]).toEqual(payload)

    // Ответ получен — действие закрыто: следующий явный запуск тех же данных
    // получает новый ключ и новый запуск.
    const explicitAgain = await api.createRun(payload)
    expect(explicitAgain.run).toMatchObject({ id: 13 })
    expect(client.post).toHaveBeenCalledTimes(3)
    expect(idempotencyKeyOf(client.post.mock.calls[2])).not.toBe(idempotencyKeyOf(client.post.mock.calls[0]))
  })

  it("изменённый запрос (ввод / версия / граф) → новый Idempotency-Key", async () => {
    client.post.mockRejectedValue(bffError(504, { detail: "Таймаут СОД", code: "agent_builder_timeout" }))
    const api = makeApi()
    const base = { graph: 7, version: 5, input: { query: "Проверь RFI" } }
    await api.createRun(base).catch(() => undefined)
    await api.createRun({ ...base, input: { query: "Другой запрос" } }).catch(() => undefined)
    await api.createRun({ ...base, version: 6 }).catch(() => undefined)
    await api.createRun({ ...base, graph: 8 }).catch(() => undefined)
    expect(client.post).toHaveBeenCalledTimes(4)
    const keys = client.post.mock.calls.map((call) => idempotencyKeyOf(call))
    expect(keys.every((key) => key.length > 0)).toBe(true)
    expect(new Set(keys).size).toBe(4)
  })

  it("тот же запрос с другим порядком ключей input → тот же ключ", async () => {
    client.post.mockRejectedValueOnce(
      bffError(504, { detail: "Таймаут СОД", code: "agent_builder_timeout" }),
    )
    client.post.mockReturnValueOnce(ok({ run: { id: 12, status: "queued" } }))
    const api = makeApi()
    await api.createRun({ graph: 7, version: 5, input: { query: "q", depth: 2 } }).catch(() => undefined)
    await api.createRun({ graph: 7, version: 5, input: { depth: 2, query: "q" } })
    expect(idempotencyKeyOf(client.post.mock.calls[1])).toBe(idempotencyKeyOf(client.post.mock.calls[0]))
  })

  it("двойной клик: два одновременных createRun с тем же телом → один POST и один запуск", async () => {
    let resolvePost!: (value: { data: unknown }) => void
    client.post.mockReturnValueOnce(
      new Promise<{ data: unknown }>((resolve) => {
        resolvePost = resolve
      }),
    )
    const api = makeApi()
    const payload = { graph: 7, version: 5, input: { query: "Проверь RFI" } }
    const first = api.createRun(payload)
    const second = api.createRun(payload)
    expect(client.post).toHaveBeenCalledTimes(1)
    resolvePost({ data: { run: { id: 12, status: "queued" } } })
    const [a, b] = await Promise.all([first, second])
    expect(a.run).toMatchObject({ id: 12, status: "queued" })
    expect(b.run).toMatchObject({ id: 12, status: "queued" })
    expect(client.post).toHaveBeenCalledTimes(1)
    expect(client.post.mock.calls[0][1]).toEqual(payload)
    expect(idempotencyKeyOf(client.post.mock.calls[0]).length).toBeGreaterThan(0)
  })

  it("после ошибки одновременный повтор использует тот же ключ (один in-flight POST)", async () => {
    client.post.mockRejectedValueOnce(
      bffError(504, { detail: "Таймаут СОД", code: "agent_builder_timeout" }),
    )
    let resolveRetry!: (value: { data: unknown }) => void
    client.post.mockReturnValueOnce(
      new Promise<{ data: unknown }>((resolve) => {
        resolveRetry = resolve
      }),
    )
    const api = makeApi()
    const payload = { graph: 7, version: 5, input: { query: "Проверь RFI" } }
    await api.createRun(payload).catch(() => undefined)
    const retryA = api.createRun(payload)
    const retryB = api.createRun(payload)
    expect(client.post).toHaveBeenCalledTimes(2)
    resolveRetry({ data: { run: { id: 12, status: "queued" } } })
    const [a, b] = await Promise.all([retryA, retryB])
    expect(a.run).toMatchObject({ id: 12 })
    expect(b.run).toMatchObject({ id: 12 })
    expect(idempotencyKeyOf(client.post.mock.calls[1])).toBe(idempotencyKeyOf(client.post.mock.calls[0]))
  })
})
