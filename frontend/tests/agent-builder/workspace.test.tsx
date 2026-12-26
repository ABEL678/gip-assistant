import { beforeEach, describe, expect, it, vi } from "vitest"
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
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
  apiClient: {
    get: vi.fn(),
    post: vi.fn(),
    put: vi.fn(),
    patch: vi.fn(),
    delete: vi.fn(),
  },
}))

import { apiClient } from "@/api/client"
import { AgentWorkspacePage } from "@/pages/AgentWorkspacePage"
import { ProjectSectionNav } from "@/components/ProjectSectionNav"
import { resetAgentBuilderAvailability } from "@/lib/agentBuilderAvailability"
import { bffError, ok, type MockedClient } from "./fixtures"
import {
  BASE,
  PROJECT,
  installClient,
  makeRun,
  pausedEvents,
  template,
  terminalEvents,
  workspaceGet,
  type WorkspaceState,
} from "./workspaceFixtures"

const client = apiClient as unknown as MockedClient

function renderWorkspace(withNav = false) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 }, mutations: { retry: false } },
  })
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[`/projects/${PROJECT}/agents/runs`]}>
        {withNav ? <ProjectSectionNav /> : null}
        <Routes>
          <Route path="/projects/:projectId/agents/runs" element={<AgentWorkspacePage />} />
          <Route path="/projects/:projectId/agents" element={<div data-testid="editor-stub" />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

function submitButton(): HTMLButtonElement {
  return screen.getByTestId("agent-run-submit") as HTMLButtonElement
}

beforeEach(() => {
  auth.user = { id: "u-1", name: "ГИП", email: null, role: "GIP", is_admin: false }
  resetAgentBuilderAvailability()
})

describe("Рабочее место «Агенты»: списки, форма запуска, история и фильтры (6.1)", () => {
  it("показывает графы, шаблоны и историю; фильтры статуса и графа уходят в BFF", async () => {
    installClient(client, {
      get: workspaceGet({
        runs: [
          makeRun({ id: 7, status: "running" }),
          makeRun({ id: 8, status: "failed", graph_id: 7 }),
        ],
      }),
    })
    renderWorkspace()

    const launcher = await screen.findByTestId("agent-run-launcher")
    await waitFor(() =>
      expect(within(launcher).getByRole("option", { name: "Граф: Поддержка (v2)" })).toBeTruthy(),
    )
    expect(within(launcher).getByRole("option", { name: "Шаблон: QA-агент" })).toBeTruthy()

    const history = await screen.findByTestId("agent-runs-history")
    expect(within(history).getByTestId("agent-run-row-7")).toBeTruthy()
    expect(within(history).getByTestId("agent-run-row-status-7").textContent).toContain("Выполняется")
    expect(within(history).getByTestId("agent-run-row-8").textContent).toContain("Завершён с ошибкой")

    const urls = client.get.mock.calls.map((call) => call[0] as string)
    expect(urls).toContain("/agent-builder/meta")
    expect(urls).toContain(`${BASE}/graphs`)
    expect(urls).toContain(`${BASE}/templates`)
    expect(urls).toContain(`${BASE}/runs`)

    const user = userEvent.setup()
    await user.selectOptions(screen.getByTestId("agent-run-status-filter"), "failed")
    await waitFor(() => {
      const calls = client.get.mock.calls.filter((call) => call[0] === `${BASE}/runs`)
      const params = (calls[calls.length - 1]?.[1] as { params?: Record<string, unknown> })?.params
      expect(params).toEqual({ status: "failed" })
    })
    await user.selectOptions(screen.getByTestId("agent-run-graph-filter"), "7")
    await waitFor(() => {
      const calls = client.get.mock.calls.filter((call) => call[0] === `${BASE}/runs`)
      const params = (calls[calls.length - 1]?.[1] as { params?: Record<string, unknown> })?.params
      expect(params).toEqual({ status: "failed", graph: "7" })
    })
  })

  it("запуск графа: POST runs с детерминированным Idempotency-Key, двойной клик → один запрос, кнопка блокируется", async () => {
    let resolveRuns!: (value: { data: unknown }) => void
    const deferred = new Promise<{ data: unknown }>((resolve) => {
      resolveRuns = resolve
    })
    const state: WorkspaceState = {
      runs: [makeRun({ id: 7, status: "running" })],
      events: (runId) => terminalEvents(runId),
    }
    installClient(client, {
      get: workspaceGet(state),
      post: (url) => (url === `${BASE}/runs` ? deferred : undefined),
    })
    renderWorkspace()
    await waitFor(() => expect(screen.getByTestId("agent-run-launcher")).toBeTruthy())
    await waitFor(() => expect(submitButton().disabled).toBe(false))
    fireEvent.change(screen.getByTestId("agent-run-input"), {
      target: { value: '{"query":"Проверь"}' },
    })

    fireEvent.click(submitButton())
    fireEvent.click(submitButton())
    await waitFor(() => expect(client.post).toHaveBeenCalledTimes(1))
    expect(submitButton().disabled).toBe(true)

    const [url, body, config] = client.post.mock.calls[0] as [
      string,
      Record<string, unknown>,
      { headers: Record<string, string> },
    ]
    expect(url).toBe(`${BASE}/runs`)
    // К7: graph/version — целые числа, не строки из select/input.
    expect(body).toEqual({ graph: 7, version: 2, input: { query: "Проверь" } })
    expect(typeof (body as { graph: unknown }).graph).toBe("number")
    const key = config.headers["Idempotency-Key"]
    expect(key).toMatch(/^gip-run-[0-9a-f]+$/)
    expect(key.length).toBeLessThanOrEqual(100)

    resolveRuns({ data: { run: makeRun({ id: 7, status: "running" }) } })
    const monitor = await screen.findByTestId("agent-run-monitor")
    expect(monitor).toBeTruthy()
    await waitFor(() =>
      expect(screen.getByTestId("agent-run-status").textContent).toContain("Успешно завершён"),
    )

    // Тот же черновик после завершения запроса — тот же ключ идемпотентности.
    await waitFor(() => expect(submitButton().disabled).toBe(false))
    fireEvent.click(submitButton())
    await waitFor(() => expect(client.post).toHaveBeenCalledTimes(2))
    const secondConfig = client.post.mock.calls[1]?.[2] as { headers: Record<string, string> }
    expect(secondConfig.headers["Idempotency-Key"]).toBe(key)
  })

  it("409 и 422 при запуске показываются понятным сообщением", async () => {
    let mode: "409" | "422" = "409"
    installClient(client, {
      get: workspaceGet({ runs: [] }),
      post: (url) =>
        url === `${BASE}/runs`
          ? Promise.reject(
              mode === "409"
                ? bffError(409, {
                    detail: "Конфликт состояния запуска",
                    code: "agent_builder_conflict",
                    reason: "idempotency_conflict",
                  })
                : bffError(422, {
                    detail: "Граф не прошёл валидацию",
                    code: "agent_builder_validation_error",
                    issues: [{ code: "missing_start", message: "нет старта" }],
                  }),
            )
          : undefined,
    })
    renderWorkspace()
    await waitFor(() => expect(submitButton().disabled).toBe(false))
    fireEvent.click(submitButton())
    const error409 = await screen.findByTestId("agent-run-error")
    expect(error409.textContent).toContain("Конфликт состояния запуска")
    expect(error409.textContent).toContain("Код 409")

    mode = "422"
    await waitFor(() => expect(submitButton().disabled).toBe(false))
    fireEvent.click(submitButton())
    await waitFor(() => {
      const error = screen.getByTestId("agent-run-error")
      expect(error.textContent).toContain("Сервер отклонил данные")
      expect(error.textContent).toContain("Граф не прошёл валидацию")
      expect(error.textContent).toContain("Код 422")
    })
    expect(screen.queryByTestId("agent-run-monitor")).toBeNull()
  })

  it("запуск шаблона: создаёт граф из шаблона один раз и запускает его версию с тем же ключом", async () => {
    let graphPosts = 0
    let runPosts = 0
    const state: WorkspaceState = {
      graphs: [],
      templates: [template],
      runs: [makeRun({ id: 10, status: "running", graph_id: 9, graph_version: 1 })],
      events: (runId) => terminalEvents(runId),
      runDetail: (runId) => makeRun({ id: runId, status: "succeeded", graph_id: 9, graph_version: 1 }),
    }
    installClient(client, {
      get: workspaceGet(state),
      post: (url) => {
        if (url === `${BASE}/graphs`) {
          graphPosts += 1
          return ok({ graph: { id: 9, name: "QA-агент", current_version: 1 }, version: 1 })
        }
        if (url === `${BASE}/runs`) {
          runPosts += 1
          return ok({ run: makeRun({ id: 10, status: "running", graph_id: 9, graph_version: 1 }) })
        }
        return undefined
      },
    })
    renderWorkspace()
    await waitFor(() => expect(submitButton().disabled).toBe(false))
    expect(
      within(screen.getByTestId("agent-run-target")).getByRole("option", { name: "Шаблон: QA-агент" }),
    ).toBeTruthy()
    fireEvent.click(submitButton())
    fireEvent.click(submitButton())

    await waitFor(() => expect(runPosts).toBe(1))
    expect(graphPosts).toBe(1)
    const runCall = client.post.mock.calls.find((call) => call[0] === `${BASE}/runs`)!
    expect(runCall[1]).toEqual({ graph: 9, version: 1, input: {} })
    expect(typeof (runCall[1] as { graph: unknown }).graph).toBe("number")
    expect((runCall[2] as { headers: Record<string, string> }).headers["Idempotency-Key"]).toMatch(
      /^gip-run-/,
    )
    await screen.findByTestId("agent-run-monitor")
  })

  it("запуск institute-шаблона: цель «Шаблон (Институт)», граф должности уходит в POST .../graphs как есть", async () => {
    const instituteGraph = {
      schema_version: 1,
      name: "Агент должности: Инженер железнодорожных путей",
      mode: "workflow",
      nodes: [
        { id: "start_1", type: "start", data: {}, position: { x: 80, y: 160 } },
        {
          id: "llm_1",
          type: "llm",
          data: { model: "GigaChat-4-708B-A41", system_prompt: "Ты — ИИ-агент должности", prompt: "{{ query }}" },
          position: { x: 360, y: 160 },
        },
        { id: "end_1", type: "end", data: {}, position: { x: 660, y: 160 } },
      ],
      edges: [
        { id: "edge_1", source: "start_1", target: "llm_1" },
        { id: "edge_2", source: "llm_1", target: "end_1" },
      ],
    }
    const instituteTemplate = {
      id: "institute:rail-engineer",
      name: "Агент должности: Инженер железнодорожных путей",
      description: "Шаблон графа должности «Инженер железнодорожных путей»",
      mode: "workflow",
      builtin: true,
      graph_json: instituteGraph,
      metadata: { position_code: "rail-engineer", title: "Инженер железнодорожных путей", origin: "matrix-v2" },
    }
    let graphPosts = 0
    let runPosts = 0
    const state: WorkspaceState = {
      graphs: [],
      templates: [instituteTemplate],
      runs: [],
      events: (runId) => terminalEvents(runId),
      runDetail: (runId) => makeRun({ id: runId, status: "succeeded", graph_id: 9, graph_version: 1 }),
    }
    installClient(client, {
      get: workspaceGet(state),
      post: (url) => {
        if (url === `${BASE}/graphs`) {
          graphPosts += 1
          return ok({ graph: { id: 9, name: instituteTemplate.name, current_version: 1 }, version: 1 })
        }
        if (url === `${BASE}/runs`) {
          runPosts += 1
          return ok({ run: makeRun({ id: 10, status: "running", graph_id: 9, graph_version: 1 }) })
        }
        return undefined
      },
    })
    renderWorkspace()
    await waitFor(() => expect(submitButton().disabled).toBe(false))
    expect(
      within(screen.getByTestId("agent-run-target")).getByRole("option", {
        name: "Шаблон (Институт): Агент должности: Инженер железнодорожных путей",
      }),
    ).toBeTruthy()
    fireEvent.click(submitButton())

    await waitFor(() => expect(runPosts).toBe(1))
    expect(graphPosts).toBe(1)
    const graphCall = client.post.mock.calls.find((call) => call[0] === `${BASE}/graphs`)!
    const graphBody = graphCall[1] as { name: string; description: string; mode: string; graph: unknown }
    expect(graphBody.name).toBe(instituteTemplate.name)
    expect(graphBody.mode).toBe("workflow")
    expect(graphBody.graph).toEqual(instituteGraph)
    expect(graphBody).not.toHaveProperty("id")
    const runCall = client.post.mock.calls.find((call) => call[0] === `${BASE}/runs`)!
    expect(runCall[1]).toEqual({ graph: 9, version: 1, input: {} })
    await screen.findByTestId("agent-run-monitor")
  })
})

describe("Деградация и права рабочего места (6.5–6.6)", () => {
  it("meta 503: сообщение о недоступности, повтор, без запросов графов/запусков до восстановления", async () => {
    let metaFailed = true
    const base = workspaceGet({ runs: [] })
    installClient(client, {
      get: (url, config) => {
        if (url === "/agent-builder/meta") {
          return metaFailed
            ? Promise.reject(
                bffError(503, {
                  detail: "Сервис СОД недоступен",
                  code: "agent_builder_unavailable",
                }),
              )
            : ok({ enabled: true, schema_version: "1" })
        }
        return base(url, config)
      },
    })
    renderWorkspace()
    const error = await screen.findByTestId("agent-workspace-meta-error")
    expect(error.textContent).toContain("Сервис агентов временно недоступен")
    const urls = client.get.mock.calls.map((call) => call[0] as string)
    expect(urls.some((url) => url.includes("/graphs") || url.endsWith("/runs"))).toBe(false)

    metaFailed = false
    fireEvent.click(within(error).getByRole("button", { name: /Повторить/ }))
    await screen.findByTestId("agent-run-launcher")
    expect(
      client.get.mock.calls.filter((call) => call[0] === "/agent-builder/meta").length,
    ).toBe(2)
  })

  it("meta 504: сообщение о таймауте СОД, без бесконечной загрузки", async () => {
    const base = workspaceGet({ runs: [] })
    installClient(client, {
      get: (url, config) => {
        if (url === "/agent-builder/meta") {
          return Promise.reject(
            bffError(504, { detail: "Таймаут СОД", code: "agent_builder_timeout" }),
          )
        }
        return base(url, config)
      },
    })
    renderWorkspace()
    const error = await screen.findByTestId("agent-workspace-meta-error")
    expect(error.textContent).toContain("Сервер СОД не ответил вовремя")
    expect(error.textContent).toContain("Код 504")
    const urls = client.get.mock.calls.map((call) => call[0] as string)
    expect(urls.some((url) => url.includes("/graphs") || url.endsWith("/runs"))).toBe(false)
  })

  it("графы недоступны (503): сообщение в разделе, история и вкладки проекта продолжают работать", async () => {
    installClient(client, {
      get: workspaceGet({
        graphsError: bffError(503, {
          detail: "Сервис СОД недоступен",
          code: "agent_builder_unavailable",
        }),
        runs: [makeRun({ id: 7, status: "succeeded" })],
      }),
    })
    renderWorkspace()
    const graphsError = await screen.findByTestId("agent-graphs-error")
    expect(graphsError.textContent).toContain("Сервис агентов временно недоступен")
    expect(graphsError.textContent).toContain("Код 503")
    expect(await screen.findByTestId("agent-run-row-7")).toBeTruthy()
    expect(screen.getByTestId("agent-runs-history")).toBeTruthy()
    const editorTab = screen.getByTestId("agent-workspace-tab-editor")
    expect(editorTab.getAttribute("href")).toBe(`/projects/${PROJECT}/agents`)
    expect(screen.getByTestId("agent-workspace-tab-runs").getAttribute("aria-current")).toBe("page")
  })

  it("интеграция выключена: сообщение, вкладка «Агенты» скрыта, остальные разделы и запросы не затронуты", async () => {
    installClient(client, { get: workspaceGet({ meta: { enabled: false } }) })
    renderWorkspace(true)
    const disabled = await screen.findByTestId("agent-workspace-disabled")
    expect(disabled.textContent).toContain("Сервис агентов не подключён")
    await waitFor(() => expect(screen.queryByRole("link", { name: "Агенты" })).toBeNull())
    expect(screen.getByRole("link", { name: "Цели" })).toBeTruthy()
    const urls = client.get.mock.calls.map((call) => call[0] as string)
    expect(urls).not.toContain(`${BASE}/graphs`)
    expect(urls).not.toContain(`${BASE}/templates`)
    expect(urls).not.toContain(`${BASE}/runs`)
  })

  it("OBSERVER: запуск и HITL-решение недоступны, POST-запросы не уходят", async () => {
    auth.user = { ...auth.user, role: "OBSERVER" }
    const pausedRun = makeRun({ id: 7, status: "paused_human" })
    installClient(client, {
      get: workspaceGet({
        runs: [pausedRun],
        events: () => pausedEvents(7),
      }),
    })
    renderWorkspace()
    await waitFor(() => expect(screen.getByTestId("agent-run-launcher")).toBeTruthy())
    expect(screen.getByTestId("agent-builder-readonly").textContent).toContain("Только просмотр")
    expect(screen.getByTestId("agent-launcher-readonly").textContent).toContain("OBSERVER")
    expect(submitButton().disabled).toBe(true)
    fireEvent.click(submitButton())

    fireEvent.click(await screen.findByTestId("agent-run-open-7"))
    await screen.findByTestId("agent-hitl-form")
    const hitlSubmit = screen.getByTestId("agent-hitl-submit") as HTMLButtonElement
    expect(hitlSubmit.disabled).toBe(true)
    expect(screen.getByTestId("agent-hitl-readonly").textContent).toContain("Только просмотр")
    fireEvent.click(hitlSubmit)
    expect(screen.queryByTestId("agent-cancel-run")).toBeNull()
    expect(client.post).not.toHaveBeenCalled()
    expect(screen.getByTestId("agent-run-status").textContent).toContain("Ждёт решения человека")
  })

  it("нет доступа к проекту (404): экран ошибки, ни одного запроса в BFF", async () => {
    installClient(client, {
      get: (url) =>
        url === `/projects/${PROJECT}`
          ? Promise.reject(bffError(404, { detail: "Объект не найден" }))
          : undefined,
    })
    renderWorkspace()
    expect((await screen.findAllByText("Объект не найден")).length).toBeGreaterThan(0)
    const urls = client.get.mock.calls.map((call) => call[0] as string)
    expect(urls).toEqual([`/projects/${PROJECT}`])
    expect(client.post).not.toHaveBeenCalled()
    expect(screen.queryByTestId("agent-workspace")).toBeNull()
  })
})

describe("Памятка «Как создать агента: 5 шагов» на вкладке «Агенты»", () => {
  it("сворачиваемый блок с пятью шагами и фразой про общее хранилище СОД", async () => {
    installClient(client, { get: workspaceGet({}) })
    renderWorkspace()

    const guide = await screen.findByTestId("agent-builder-guide")
    expect(guide.tagName).toBe("DETAILS")
    expect((guide as HTMLDetailsElement).open).toBe(true)
    expect(guide.textContent).toContain("Как создать агента: 5 шагов")

    const steps = within(guide).getAllByRole("listitem")
    expect(steps).toHaveLength(5)
    expect(steps[0].textContent).toContain("Выберите шаблон или создайте граф")
    expect(steps[1].textContent).toContain("Отредактируйте узлы и связи в редакторе и сохраните")
    expect(steps[2].textContent).toContain("Заполните вход и нажмите «Запустить»")
    expect(steps[3].textContent).toContain("При паузе HITL одобрите, отклоните или отредактируйте")
    expect(steps[4].textContent).toContain("Смотрите статус, трассу и replay")
    expect(guide.textContent).toContain(
      "Графы и запуски хранятся в СОД: созданное в СОД видно здесь, а созданное здесь — в СОД.",
    )

    // Сворачивается/раскрывается пользователем (нативный details + summary).
    const summary = guide.querySelector("summary") as HTMLElement
    expect(summary).toBeTruthy()
    const user = userEvent.setup()
    await user.click(summary)
    expect((guide as HTMLDetailsElement).open).toBe(false)
    await user.click(summary)
    expect((guide as HTMLDetailsElement).open).toBe(true)
  })
})
