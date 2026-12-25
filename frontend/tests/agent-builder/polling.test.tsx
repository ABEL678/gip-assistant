import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { act, renderHook } from "@testing-library/react"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import type { ReactNode } from "react"

const getRunEvents = vi.hoisted(() => vi.fn())

vi.mock("@/api/agentBuilderApi", () => ({
  agentBuilderApi: { getRunEvents },
}))

import { useAgentRunEvents } from "@/hooks/useAgentRuns"
import {
  buildReplaySteps,
  canonicalJson,
  describeAgentServiceError,
  deterministicIdempotencyKey,
  mergeRunEvents,
  nextCursorFromPage,
  normalizeSpans,
} from "@/lib/agentRuns"
import { bffError } from "./fixtures"

function createWrapper() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 }, mutations: { retry: false } },
  })
  return function Wrapper({ children }: { children: ReactNode }) {
    return <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  }
}

async function tick(ms = 0) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms)
  })
}

function event(seq: number, type = "node.started", payload: Record<string, unknown> = {}) {
  return { seq, type, payload, created_at: "2026-12-25T10:00:00Z" }
}

function page(overrides: Record<string, unknown>) {
  return {
    schema_version: "agent-builder-v1",
    run_id: 7,
    status: "running",
    is_terminal: false,
    events: [],
    next_after_seq: 0,
    has_more: false,
    ...overrides,
  }
}

beforeEach(() => {
  vi.useFakeTimers()
  getRunEvents.mockReset()
})

afterEach(() => {
  vi.useRealTimers()
})

describe("useAgentRunEvents: опрос after_seq через TanStack Query (6.2)", () => {
  it("шлёт after_seq=0, затем курсор следующей порции; в терминальном статусе опрос останавливается", async () => {
    let terminalCalls = 0
    getRunEvents.mockImplementation((_projectId: string, _runId: number, afterSeq: number) => {
      if (afterSeq === 0) {
        return Promise.resolve(
          page({
            events: [event(1, "run.started"), event(2, "node.started", { node_id: "llm_1" })],
            next_after_seq: 2,
          }),
        )
      }
      terminalCalls += 1
      if (terminalCalls === 1) {
        // Первая проверка после курсора 2: новых событий нет, статус активный.
        return Promise.resolve(page({ events: [], next_after_seq: 2 }))
      }
      return Promise.resolve(
        page({
          status: "succeeded",
          is_terminal: true,
          events: [event(3, "run.finished", { status: "succeeded" })],
          next_after_seq: 3,
        }),
      )
    })

    const { result, unmount } = renderHook(
      () => useAgentRunEvents("p1", 7, { pollIntervalMs: 1000 }),
      { wrapper: createWrapper() },
    )

    await tick(1)
    await tick(1)
    // после первой порции курсор сдвинулся на 2 → следующая проверка сразу с after_seq=2
    expect(getRunEvents.mock.calls.map((call) => call[2])).toEqual([0, 2])
    expect(result.current.events.map((item) => item.seq)).toEqual([1, 2])
    expect(result.current.status).toBe("running")
    expect(result.current.isTerminal).toBe(false)

    await tick(1000)
    await tick(1)
    expect(getRunEvents.mock.calls.map((call) => call[2])).toEqual([0, 2, 2])
    expect(result.current.events.map((item) => item.seq)).toEqual([1, 2, 3])
    expect(result.current.status).toBe("succeeded")
    expect(result.current.isTerminal).toBe(true)

    await tick(6000)
    expect(getRunEvents).toHaveBeenCalledTimes(3)
    unmount()
  })

  it("has_more: следующая порция запрашивается сразу, дубли seq склеиваются", async () => {
    getRunEvents.mockImplementation((_projectId: string, _runId: number, afterSeq: number) => {
      if (afterSeq === 0) {
        return Promise.resolve(
          page({ events: [event(1, "run.started")], next_after_seq: 1, has_more: true }),
        )
      }
      if (afterSeq === 1) {
        return Promise.resolve(
          page({
            events: [event(1, "run.started"), event(2, "node.started", { node_id: "llm_1" })],
            next_after_seq: 2,
            has_more: false,
          }),
        )
      }
      return Promise.resolve(
        page({
          status: "succeeded",
          is_terminal: true,
          events: [event(3, "run.finished", { status: "succeeded" })],
          next_after_seq: 3,
        }),
      )
    })

    const { result } = renderHook(
      () => useAgentRunEvents("p1", 7, { pollIntervalMs: 1000 }),
      { wrapper: createWrapper() },
    )
    await tick(1)
    await tick(1)
    await tick(1)
    await tick(1)

    expect(getRunEvents.mock.calls.map((call) => call[2])).toEqual([0, 1, 2])
    expect(result.current.events.map((item) => item.seq)).toEqual([1, 2, 3])
    expect(result.current.isTerminal).toBe(true)
    await tick(5000)
    expect(getRunEvents).toHaveBeenCalledTimes(3)
  })

  it("сбой сети: ошибка и остановка опроса; повтор с последнего seq без дублей", async () => {
    let attemptsAfterCursor = 0
    getRunEvents.mockImplementation((_projectId: string, _runId: number, afterSeq: number) => {
      if (afterSeq === 0) {
        return Promise.resolve(
          page({ events: [event(1, "run.started"), event(2, "node.started")], next_after_seq: 2 }),
        )
      }
      attemptsAfterCursor += 1
      if (attemptsAfterCursor === 1) return Promise.reject(new Error("network down"))
      return Promise.resolve(
        page({
          status: "succeeded",
          is_terminal: true,
          events: [event(3, "run.finished", { status: "succeeded" })],
          next_after_seq: 3,
        }),
      )
    })

    const { result } = renderHook(
      () => useAgentRunEvents("p1", 7, { pollIntervalMs: 1000 }),
      { wrapper: createWrapper() },
    )
    await tick(1)
    await tick(1)
    await tick(1)
    // после курсора 2 запрос упал: ошибка, опрос остановлен
    expect(getRunEvents).toHaveBeenCalledTimes(2)
    expect(getRunEvents.mock.calls.map((call) => call[2])).toEqual([0, 2])
    expect(result.current.isError).toBe(true)
    expect(String(result.current.error)).toContain("network down")
    expect(result.current.lastSeq).toBe(2)
    expect(result.current.events.map((item) => item.seq)).toEqual([1, 2])

    // Опрос остановлен: без ручного повтора запросов больше нет.
    await tick(5000)
    expect(getRunEvents).toHaveBeenCalledTimes(2)

    await act(async () => {
      result.current.refetch()
      await vi.advanceTimersByTimeAsync(1)
    })
    await tick(1)
    expect(getRunEvents).toHaveBeenCalledTimes(3)
    expect(getRunEvents.mock.calls[2]?.[2]).toBe(2)
    expect(result.current.events.map((item) => item.seq)).toEqual([1, 2, 3])
    expect(result.current.isError).toBe(false)
    expect(result.current.isTerminal).toBe(true)

    await tick(5000)
    expect(getRunEvents).toHaveBeenCalledTimes(3)
  })

  it("терминальный initialStatus: опрос не запускается вовсе", async () => {
    const { result } = renderHook(
      () => useAgentRunEvents("p1", 7, { initialStatus: "succeeded", pollIntervalMs: 1000 }),
      { wrapper: createWrapper() },
    )
    await tick(3000)
    expect(getRunEvents).not.toHaveBeenCalled()
    expect(result.current.isTerminal).toBe(true)
    expect(result.current.status).toBe("succeeded")
  })
})

describe("Чистые помощники запусков", () => {
  it("Idempotency-Key детерминирован по черновику и не зависит от порядка ключей входа", () => {
    const first = deterministicIdempotencyKey({
      projectId: "p1",
      target: "graph:7",
      version: 2,
      input: { query: "x", nested: { a: 1, b: 2 } },
    })
    const same = deterministicIdempotencyKey({
      projectId: "p1",
      target: "graph:7",
      version: 2,
      input: { nested: { b: 2, a: 1 }, query: "x" },
    })
    const otherInput = deterministicIdempotencyKey({
      projectId: "p1",
      target: "graph:7",
      version: 2,
      input: { query: "y" },
    })
    const otherVersion = deterministicIdempotencyKey({
      projectId: "p1",
      target: "graph:7",
      version: 3,
      input: { query: "x", nested: { a: 1, b: 2 } },
    })
    expect(first).toBe(same)
    expect(first).not.toBe(otherInput)
    expect(first).not.toBe(otherVersion)
    expect(first.length).toBeLessThanOrEqual(100)
    expect(first).toMatch(/^gip-run-[0-9a-f]+$/)
    expect(canonicalJson({ b: 1, a: 2 })).toBe('{"a":2,"b":1}')
  })

  it("курсор не уменьшается, события склеиваются без дублей по seq", () => {
    expect(nextCursorFromPage(5, { events: [event(4), event(3)], next_after_seq: 4 })).toBe(5)
    expect(nextCursorFromPage(2, { events: [event(4)], next_after_seq: 4 })).toBe(4)
    expect(nextCursorFromPage(0, { events: [], next_after_seq: 0 })).toBe(0)
    const merged = mergeRunEvents([event(2), event(1)], [event(2), event(3)])
    expect(merged.map((item) => item.seq)).toEqual([1, 2, 3])
  })

  it("buildReplaySteps строит шаги из событий/спанов и подтягивает токены/длительность спана", () => {
    const spans = normalizeSpans([
      {
        id: 1,
        node_id: "llm_1",
        kind: "llm",
        name: "LLM",
        status: "ok",
        duration_ms: 1200,
        tokens_in: 10,
        tokens_out: 5,
        model: "demo",
      },
    ])
    const steps = buildReplaySteps(
      [
        {
          seq: 2,
          type: "node.finished",
          payload: { node_id: "llm_1", status: "ok" },
        },
      ],
      spans,
    )
    expect(steps).toHaveLength(1)
    expect(steps[0]?.durationMs).toBe(1200)
    expect(steps[0]?.tokensTotal).toBe(15)
    expect(steps[0]?.model).toBe("demo")
    expect(steps[0]?.span?.kind).toBe("llm")
  })

  it("503/504/403/409 — человеческие сообщения и признак повтора", () => {
    const unavailable = describeAgentServiceError(
      bffError(503, { detail: "Сервис СОД недоступен", code: "agent_builder_unavailable" }),
      "fallback",
    )
    expect(unavailable.title).toContain("временно недоступен")
    expect(unavailable.canRetry).toBe(true)
    expect(unavailable.status).toBe(503)

    const timeout = describeAgentServiceError(
      bffError(504, { detail: "Таймаут СОД", code: "agent_builder_timeout" }),
      "fallback",
    )
    expect(timeout.title).toContain("не ответил вовремя")
    expect(timeout.canRetry).toBe(true)

    const forbidden = describeAgentServiceError(bffError(403, { detail: "нет прав" }), "fallback")
    expect(forbidden.canRetry).toBe(false)
    expect(forbidden.status).toBe(403)

    const conflict = describeAgentServiceError(
      bffError(409, { detail: "пауза завершена", reason: "human_timeout" }),
      "fallback",
    )
    expect(conflict.title).toContain("Время ожидания")
    expect(conflict.canRetry).toBe(false)
  })
})
