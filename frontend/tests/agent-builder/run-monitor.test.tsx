import { beforeEach, describe, expect, it, vi } from "vitest"
import { fireEvent, render, screen, waitFor } from "@testing-library/react"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { MemoryRouter, Route, Routes } from "react-router-dom"

const auth = vi.hoisted(() => ({
  user: { id: "u-1", name: "ГИП", email: null, role: "GIP", is_admin: false } as {
    id: string
    name: string
    email: string | null
    role: string
    is_admin: boolean
  },
}))

vi.mock("@/auth/AuthContext", () => ({
  useAuth: () => ({
    user: auth.user,
    isAuthenticated: true,
    isAdmin: false,
    isBootstrapping: false,
    login: vi.fn(),
    register: vi.fn(),
    logout: vi.fn(),
  }),
}))

vi.mock("@/api/client", () => ({
  apiClient: { get: vi.fn(), post: vi.fn(), put: vi.fn(), patch: vi.fn(), delete: vi.fn() },
}))

import { apiClient } from "@/api/client"
import { AgentWorkspacePage } from "@/pages/AgentWorkspacePage"
import { resetAgentBuilderAvailability } from "@/lib/agentBuilderAvailability"
import { bffError, ok, type MockedClient } from "./fixtures"
import {
  BASE,
  PROJECT,
  installClient,
  makeRun,
  pausedEvents,
  terminalEvents,
  terminalTrace,
  workspaceGet,
  type ApiResult,
  type WorkspaceState,
} from "./workspaceFixtures"

const client = apiClient as unknown as MockedClient

function renderWorkspace() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 }, mutations: { retry: false } },
  })
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[`/projects/${PROJECT}/agents/runs`]}>
        <Routes>
          <Route path="/projects/:projectId/agents/runs" element={<AgentWorkspacePage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

interface PausedOptions {
  /** Ответ на POST resume; по умолчанию — running. */
  resume?: (body: unknown) => ApiResult
  /** 409 human_timeout: запуск уже завершился с ошибкой. */
  conflict?: boolean
}

function installPaused(options: PausedOptions = {}) {
  let decided = false
  const state: WorkspaceState = {
    runs: [makeRun({ id: 7, status: "paused_human" })],
    events: (_runId, _after) =>
      decided ? terminalEvents(7, options.conflict ? "failed" : "succeeded") : pausedEvents(7),
    runDetail: () =>
      makeRun({
        id: 7,
        status: decided ? (options.conflict ? "failed" : "succeeded") : "paused_human",
        tokens_in: decided ? 10 : 0,
        tokens_out: decided ? 5 : 0,
        output: decided && !options.conflict ? { answer: "Готово" } : undefined,
        error_code: options.conflict ? "human_timeout" : undefined,
        error_message: options.conflict ? "Время ожидания решения истекло" : undefined,
      }),
    trace: () => terminalTrace(7),
  }
  installClient(client, {
    get: workspaceGet(state),
    post: (url, body) => {
      if (url === `${BASE}/runs/7/resume`) {
        decided = true
        return options.resume ? options.resume(body) : ok({ run: makeRun({ id: 7, status: "running" }) })
      }
      return undefined
    },
  })
}

async function openPausedRun() {
  renderWorkspace()
  fireEvent.click(await screen.findByTestId("agent-run-open-7"))
  await screen.findByTestId("agent-hitl-form")
  await screen.findByText("Проверьте ответ агента")
}

function resumeCalls() {
  return client.post.mock.calls.filter((call) => call[0] === `${BASE}/runs/7/resume`)
}

beforeEach(() => {
  auth.user = { id: "u-1", name: "ГИП", email: null, role: "GIP", is_admin: false }
  resetAgentBuilderAvailability()
})

describe("HITL-форма и resume через BFF (6.4)", () => {
  it("approve: POST resume {decision: approve}, затем опрос до succeeded и итог", async () => {
    installPaused()
    await openPausedRun()
    expect(screen.getByTestId("agent-hitl-data-preview").textContent).toContain("черновик")

    fireEvent.click(screen.getByTestId("agent-hitl-submit"))
    await waitFor(() => expect(resumeCalls().length).toBe(1))
    const [url, body] = resumeCalls()[0] as [string, Record<string, unknown>]
    expect(url).toBe(`${BASE}/runs/7/resume`)
    expect(body).toEqual({ decision: "approve", data: null, comment: null })

    await waitFor(() =>
      expect(screen.getByTestId("agent-run-status").textContent).toContain("Успешно завершён"),
    )
    expect(screen.queryByTestId("agent-hitl-form")).toBeNull()
    expect(screen.getByTestId("agent-run-output").textContent).toContain("Готово")
    expect(screen.getByTestId("agent-run-tokens").textContent).toContain("всего 15")
    // опрос после решения пошёл с последнего seq (after_seq=2), а не с нуля
    const eventCalls = client.get.mock.calls.filter((call) =>
      String(call[0]).endsWith("/runs/7/events"),
    )
    const seqs = eventCalls.map((call) => (call[1] as { params?: { after_seq?: number } })?.params?.after_seq)
    expect(seqs).toContain(2)
    expect(client.post.mock.calls.some((call) => String(call[0]).endsWith("/runs"))).toBe(false)
  })

  it("reject: POST resume {decision: reject, comment}", async () => {
    installPaused()
    await openPausedRun()
    fireEvent.click(screen.getByTestId("agent-hitl-decision-reject"))
    fireEvent.change(screen.getByTestId("agent-hitl-comment"), { target: { value: "не подходит" } })
    fireEvent.click(screen.getByTestId("agent-hitl-submit"))
    await waitFor(() => expect(resumeCalls().length).toBe(1))
    expect((resumeCalls()[0] as [string, Record<string, unknown>])[1]).toEqual({
      decision: "reject",
      data: null,
      comment: "не подходит",
    })
    await waitFor(() => expect(screen.queryByTestId("agent-hitl-form")).toBeNull())
  })

  it("edit: невалидный JSON не отправляется, валидные данные уходят в data", async () => {
    installPaused()
    await openPausedRun()
    fireEvent.click(screen.getByTestId("agent-hitl-decision-edit"))
    const dataArea = screen.getByTestId("agent-hitl-data") as HTMLTextAreaElement
    expect(dataArea.value).toContain("черновик")

    fireEvent.change(dataArea, { target: { value: "{" } })
    fireEvent.click(screen.getByTestId("agent-hitl-submit"))
    expect(screen.getByTestId("agent-hitl-data-error").textContent).toContain("корректным JSON")
    expect(resumeCalls().length).toBe(0)

    fireEvent.change(dataArea, { target: { value: '{"answer":"исправлено"}' } })
    fireEvent.change(screen.getByTestId("agent-hitl-comment"), { target: { value: "поправил" } })
    fireEvent.click(screen.getByTestId("agent-hitl-submit"))
    await waitFor(() => expect(resumeCalls().length).toBe(1))
    expect((resumeCalls()[0] as [string, Record<string, unknown>])[1]).toEqual({
      decision: "edit",
      data: { answer: "исправлено" },
      comment: "поправил",
    })
    await waitFor(() =>
      expect(screen.getByTestId("agent-run-status").textContent).toContain("Успешно завершён"),
    )
  })

  it("409 human_timeout: сообщение, актуальный статус failed, без повторного запуска", async () => {
    installPaused({
      conflict: true,
      resume: () =>
        Promise.reject(
          bffError(409, {
            detail: "Время ожидания решения истекло",
            code: "agent_builder_conflict",
            sod_code: "human_timeout",
            reason: "human_timeout",
          }),
        ),
    })
    await openPausedRun()
    fireEvent.click(screen.getByTestId("agent-hitl-submit"))

    const conflict = await screen.findByTestId("agent-resume-error")
    expect(conflict.textContent).toContain("Время ожидания решения истекло")
    expect(conflict.textContent).toContain("актуальный статус")
    await waitFor(() => {
      const badge = screen.getByTestId("agent-run-status")
      expect(badge.getAttribute("data-status")).toBe("failed")
      expect(badge.textContent).toContain("Завершён с ошибкой")
    })
    expect(screen.queryByTestId("agent-hitl-form")).toBeNull()
    expect(screen.getByTestId("agent-run-error").textContent).toContain("human_timeout")
    expect(screen.getByTestId("agent-run-final-status").textContent).toContain("Завершён с ошибкой")
    // Актуальный статус получен GET-запросом; запуск не пересоздавался.
    expect(resumeCalls().length).toBe(1)
    expect(client.post.mock.calls.some((call) => String(call[0]).endsWith("/runs"))).toBe(false)
    const detailGets = client.get.mock.calls.filter((call) => call[0] === `${BASE}/runs/7`)
    expect(detailGets.length).toBeGreaterThan(0)
  })
})

describe("Трасса и replay по сохранённым событиям (6.3)", () => {
  it("шаги вперёд/назад и выбор шага; во время replay только GET, без POST и вызовов инструментов/LLM", async () => {
    const trace = terminalTrace(7)
    installClient(client, {
      get: workspaceGet({
        runs: [
          makeRun({
            id: 7,
            status: "succeeded",
            tokens_in: 10,
            tokens_out: 5,
            output: { answer: "Готово" },
          }),
        ],
        trace: () => trace,
      }),
    })
    renderWorkspace()
    fireEvent.click(await screen.findByTestId("agent-run-open-7"))

    const monitor = await screen.findByTestId("agent-run-monitor")
    expect(monitor).toBeTruthy()
    await waitFor(() =>
      expect(screen.getByTestId("agent-run-status").textContent).toContain("Успешно завершён"),
    )
    expect(screen.getByTestId("agent-run-output").textContent).toContain("Готово")
    expect(screen.getByTestId("agent-run-tokens").textContent).toContain("вход 10")
    expect(screen.getByTestId("agent-run-active-step").textContent).toBe("—")

    const spans = await screen.findByTestId("agent-trace-spans")
    expect(spans.textContent).toContain("LLM-шаг")
    expect(spans.textContent).toContain("1.2 с")
    expect(spans.textContent).toContain("15 (вход 10, выход 5)")
    expect(spans.textContent).toContain("demo-model")
    expect(spans.textContent).toContain("[masked]")
    expect(screen.getByTestId("agent-trace-summary").textContent).toContain("вход 10, выход 5")

    const current = () => screen.getByTestId("agent-replay-current")
    expect(screen.getByTestId("agent-replay-position").textContent).toBe("Шаг 1 из 5")
    expect(current().getAttribute("data-step-seq")).toBe("1")
    expect((screen.getByTestId("agent-replay-prev") as HTMLButtonElement).disabled).toBe(true)

    const marker = client.get.mock.calls.length
    client.post.mockClear()
    client.put.mockClear()
    client.patch.mockClear()
    client.delete.mockClear()

    fireEvent.click(screen.getByTestId("agent-replay-next"))
    expect(current().getAttribute("data-step-seq")).toBe("2")
    fireEvent.click(screen.getByTestId("agent-replay-next"))
    expect(screen.getByTestId("agent-replay-position").textContent).toBe("Шаг 3 из 5")
    expect(current().textContent).toContain("Расход токенов")
    expect(current().textContent).toContain("15 (вход 10, выход 5)")
    expect(current().textContent).toContain("demo-model")
    fireEvent.click(screen.getByTestId("agent-replay-next"))
    expect(current().getAttribute("data-step-seq")).toBe("4")
    fireEvent.click(screen.getByTestId("agent-replay-next"))
    expect(current().getAttribute("data-step-seq")).toBe("5")
    expect(screen.getByTestId("agent-replay-position").textContent).toBe("Шаг 5 из 5")
    expect((screen.getByTestId("agent-replay-next") as HTMLButtonElement).disabled).toBe(true)
    fireEvent.click(screen.getByTestId("agent-replay-prev"))
    expect(current().getAttribute("data-step-seq")).toBe("4")

    fireEvent.click(screen.getByTestId("agent-replay-step-2"))
    expect(current().getAttribute("data-step-seq")).toBe("3")
    expect(screen.getByTestId("agent-replay-step-2").getAttribute("aria-current")).toBe("step")
    expect(screen.getByTestId("agent-replay-step-1").getAttribute("aria-current")).toBeNull()

    // Перечитывание трассы — тоже только GET.
    fireEvent.click(screen.getByTestId("agent-trace-refresh"))
    await waitFor(() =>
      expect(client.get.mock.calls.length).toBeGreaterThan(marker),
    )
    const afterMarker = client.get.mock.calls.slice(marker).map((call) => call[0] as string)
    expect(afterMarker.every((url) => url === `${BASE}/runs/7/trace`)).toBe(true)
    expect(client.post).not.toHaveBeenCalled()
    expect(client.put).not.toHaveBeenCalled()
    expect(client.patch).not.toHaveBeenCalled()
    expect(client.delete).not.toHaveBeenCalled()
  })
})
