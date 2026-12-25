import { beforeEach, describe, expect, it, vi } from "vitest"
import { render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom"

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

vi.mock("@/components/agent-builder/AgentBuilderHost", () => ({
  AgentBuilderHost: (props: Record<string, unknown>) => {
    const graph = props.initialGraph as { nodes?: { id: string; data: { prompt?: string } }[] } | null
    const prompt = graph?.nodes?.find((n) => n.id === "llm_1")?.data?.prompt ?? ""
    return (
      <div
        data-testid="host-stub"
        data-graph-id={String(props.graphId)}
        data-graph-version={String(props.graphVersion)}
        data-graph-mode={String(props.graphMode)}
        data-can-write={String(props.canWrite)}
        data-user-role={String(props.userRole)}
        data-initial-prompt={prompt}
      />
    )
  },
}))

import { apiClient } from "@/api/client"
import { AgentBuilderPage } from "@/pages/AgentBuilderPage"
import { ProjectSectionNav } from "@/components/ProjectSectionNav"
import { bffError, graphCard, makeGraph, ok, type MockedClient } from "./fixtures"

const client = apiClient as unknown as MockedClient
const PROJECT = "p1"
const BASE = `/agent-builder/projects/${PROJECT}`

type ApiHandler = (url: string, arg?: unknown) => Promise<{ data: unknown }>

interface Routes {
  get: ApiHandler
  post?: ApiHandler
  put?: ApiHandler
}

function installRoutes(routes: Routes) {
  client.get.mockImplementation((url: string) => routes.get(url))
  client.post.mockImplementation((url: string, body: unknown) => {
    if (routes.post) return routes.post(url, body)
    return Promise.reject(new Error(`unexpected POST ${url}`))
  })
  client.put.mockImplementation((url: string, body: unknown) => {
    if (routes.put) return routes.put(url, body)
    return Promise.reject(new Error(`unexpected PUT ${url}`))
  })
}

function LocationProbe() {
  const location = useLocation()
  return <div data-testid="location">{`${location.pathname}${location.search}`}</div>
}

function renderPage(initialEntry = `/projects/${PROJECT}/agents`) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 }, mutations: { retry: false } },
  })
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[initialEntry]}>
        <Routes>
          <Route
            path="/projects/:projectId/agents"
            element={
              <>
                <AgentBuilderPage />
                <LocationProbe />
              </>
            }
          />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

const project = { id: PROJECT, name: "Объект 1", code: "P-1", stage: "PD" }

beforeEach(() => {
  auth.user = { id: "u-1", name: "ГИП", email: null, role: "GIP", is_admin: false }
  client.get.mockReset()
  client.post.mockReset()
  client.put.mockReset()
})

describe("Страница «Агенты» /projects/:projectId/agents", () => {
  it("загружает проект, meta, графы и шаблоны через BFF и открывает выбранный граф", async () => {
    const template = { id: "builtin:qa", name: "QA-агент", description: "Проверки", mode: "workflow", builtin: true, graph_json: makeGraph("t", "QA-агент") }
    installRoutes({
      get: (url) => {
        if (url === `/projects/${PROJECT}`) return ok(project)
        if (url === "/agent-builder/meta") return ok({ enabled: true, schema_version: "1" })
        if (url === `${BASE}/graphs`) return ok({ graphs: [graphCard], count: 1 })
        if (url === `${BASE}/graphs/7`) {
          return ok({ graph: { ...graphCard, graph_json: makeGraph("Привет") }, version: 2 })
        }
        if (url === `${BASE}/templates`) return ok({ templates: [template], count: 1 })
        return Promise.reject(new Error(`unexpected GET ${url}`))
      },
    })
    renderPage()

    const host = await screen.findByTestId("host-stub")
    expect(host.getAttribute("data-graph-id")).toBe("7")
    expect(host.getAttribute("data-graph-version")).toBe("2")
    expect(host.getAttribute("data-graph-mode")).toBe("workflow")
    expect(host.getAttribute("data-can-write")).toBe("true")
    expect(host.getAttribute("data-user-role")).toBe("GIP")
    expect(host.getAttribute("data-initial-prompt")).toBe("Привет")
    expect(screen.getByTestId("location").textContent).toBe(`/projects/${PROJECT}/agents`)

    const urls = client.get.mock.calls.map((call) => call[0] as string)
    expect(urls).toContain(`/projects/${PROJECT}`)
    expect(urls).toContain("/agent-builder/meta")
    expect(urls).toContain(`${BASE}/graphs`)
    expect(urls).toContain(`${BASE}/templates`)
    expect(urls).toContain(`${BASE}/graphs/7`)
    expect(screen.queryByTestId("agent-builder-readonly")).toBeNull()
    expect(screen.getByRole("heading", { name: /Агенты/ })).toBeTruthy()
  })

  it("нет доступа к проекту (404): экран ошибки, ни одного запроса в BFF/СОД", async () => {
    installRoutes({
      get: (url) => {
        if (url === `/projects/${PROJECT}`) {
          return Promise.reject(bffError(404, { detail: "Объект не найден" }))
        }
        return Promise.reject(new Error(`unexpected GET ${url}`))
      },
    })
    renderPage()

    expect(await screen.findByText("Объект не найден")).toBeTruthy()
    const urls = client.get.mock.calls.map((call) => call[0] as string)
    expect(urls).toEqual([`/projects/${PROJECT}`])
    expect(urls.some((url) => url.includes("/agent-builder/"))).toBe(false)
    expect(screen.queryByTestId("host-stub")).toBeNull()
    expect(client.post).not.toHaveBeenCalled()
  })

  it("интеграция К7 выключена (meta.enabled=false): заглушка без запросов графов/шаблонов", async () => {
    installRoutes({
      get: (url) => {
        if (url === `/projects/${PROJECT}`) return ok(project)
        if (url === "/agent-builder/meta") return ok({ enabled: false })
        return Promise.reject(new Error(`unexpected GET ${url}`))
      },
    })
    renderPage()

    expect(await screen.findByText("Конструктор агентов не подключён")).toBeTruthy()
    const urls = client.get.mock.calls.map((call) => call[0] as string)
    expect(urls).not.toContain(`${BASE}/graphs`)
    expect(urls).not.toContain(`${BASE}/templates`)
    expect(screen.queryByTestId("host-stub")).toBeNull()
  })

  it("OBSERVER без графов: шаблоны видны, кнопки создания нет, бейдж «Только просмотр»", async () => {
    auth.user = { ...auth.user, role: "OBSERVER" }
    const template = { id: "builtin:qa", name: "QA-агент", description: "Проверки", mode: "workflow", builtin: true, graph_json: makeGraph("t") }
    installRoutes({
      get: (url) => {
        if (url === `/projects/${PROJECT}`) return ok(project)
        if (url === "/agent-builder/meta") return ok({ enabled: true })
        if (url === `${BASE}/graphs`) return ok({ graphs: [], count: 0 })
        if (url === `${BASE}/templates`) return ok({ templates: [template], count: 1 })
        return Promise.reject(new Error(`unexpected GET ${url}`))
      },
    })
    renderPage()

    expect(await screen.findByTestId("agent-template-builtin:qa")).toBeTruthy()
    expect(screen.getByTestId("agent-builder-readonly").textContent).toContain("Только просмотр")
    expect(screen.queryByRole("button", { name: /Создать граф/ })).toBeNull()
    expect(client.post).not.toHaveBeenCalled()
    expect(screen.queryByTestId("host-stub")).toBeNull()
  })

  it("роль записи: «Создать граф» из шаблона → POST .../graphs, переход на ?graph=9 и загрузка графа", async () => {
    const template = { id: "builtin:qa", name: "Новый агент", description: "QA-агент", mode: "workflow", builtin: true, graph_json: makeGraph("t", "Новый агент") }
    let created = false
    installRoutes({
      get: (url) => {
        if (url === `/projects/${PROJECT}`) return ok(project)
        if (url === "/agent-builder/meta") return ok({ enabled: true })
        if (url === `${BASE}/graphs`) {
          return ok(
            created
              ? { graphs: [{ ...graphCard, id: 9, name: "Новый агент", current_version: 1 }], count: 1 }
              : { graphs: [], count: 0 },
          )
        }
        if (url === `${BASE}/graphs/9`) {
          return ok({
            graph: { ...graphCard, id: 9, name: "Новый агент", current_version: 1, graph_json: makeGraph("t", "Новый агент") },
            version: 1,
          })
        }
        if (url === `${BASE}/templates`) return ok({ templates: [template], count: 1 })
        return Promise.reject(new Error(`unexpected GET ${url}`))
      },
      post: (url, body) => {
        if (url === `${BASE}/graphs`) {
          created = true
          expect(body).toMatchObject({ name: "Новый агент", description: "QA-агент", mode: "workflow" })
          expect((body as { graph: { nodes: unknown[] } }).graph.nodes.length).toBeGreaterThan(0)
          return ok({
            graph: { ...graphCard, id: 9, name: "Новый агент", current_version: 1, graph_json: makeGraph("t", "Новый агент") },
            version: 1,
          })
        }
        return Promise.reject(new Error(`unexpected POST ${url}`))
      },
    })
    renderPage()

    const user = userEvent.setup()
    await user.click(await screen.findByRole("button", { name: /Создать граф/ }))

    await waitFor(() => expect(screen.getByTestId("location").textContent).toBe(`/projects/${PROJECT}/agents?graph=9`))
    const host = await screen.findByTestId("host-stub")
    expect(host.getAttribute("data-graph-id")).toBe("9")
    expect(host.getAttribute("data-graph-version")).toBe("1")
    expect(client.post).toHaveBeenCalledTimes(1)
    expect(client.post.mock.calls[0][0]).toBe(`${BASE}/graphs`)
  })

  it("вкладка «Агенты» есть в навигации проекта и активна на /projects/:id/agents", () => {
    render(
      <MemoryRouter initialEntries={[`/projects/${PROJECT}/agents`]}>
        <ProjectSectionNav />
      </MemoryRouter>,
    )
    const link = screen.getByRole("link", { name: "Агенты" })
    expect(link.getAttribute("href")).toBe(`/projects/${PROJECT}/agents`)
    expect(link.getAttribute("aria-current")).toBe("page")
  })
})
