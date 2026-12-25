import { beforeAll, beforeEach, describe, expect, it, vi } from "vitest"
import { fireEvent, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"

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
import { EditorApiError } from "@sod/agent-builder-editor"
import { createGipEditorApi } from "@/lib/agentBuilderAdapter"
import { AgentBuilderHost } from "@/components/agent-builder/AgentBuilderHost"
import { installFlowMocks } from "./flowMocks"
import { bffError, graphCard, makeGraph, ok, type MockedClient } from "./fixtures"
import { render } from "@testing-library/react"

beforeAll(() => installFlowMocks())

const client = apiClient as unknown as MockedClient
const PROJECT = "11111111-2222-3333-4444-555555555555"
const GRAPH_URL = `/agent-builder/projects/${PROJECT}/graphs/7`
const VALIDATE_URL = `/agent-builder/projects/${PROJECT}/validate`

interface ServerOptions {
  validate?: () => Promise<{ data: unknown }>
  getGraph?: () => Promise<{ data: unknown }>
  update: (body: Record<string, unknown>, attempt: number) => Promise<{ data: unknown }>
}

let putAttempts = 0

function installServer(options: ServerOptions) {
  putAttempts = 0
  client.get.mockImplementation((url: string) => {
    if (url === GRAPH_URL && options.getGraph) return options.getGraph()
    return Promise.reject(new Error(`unexpected GET ${url}`))
  })
  client.post.mockImplementation((url: string) => {
    if (url === VALIDATE_URL) {
      return options.validate ? options.validate() : ok({ valid: true, errors: [], warnings: [] })
    }
    return Promise.reject(new Error(`unexpected POST ${url}`))
  })
  client.put.mockImplementation((url: string, body: Record<string, unknown>) => {
    if (url !== GRAPH_URL) return Promise.reject(new Error(`unexpected PUT ${url}`))
    putAttempts += 1
    return options.update(body, putAttempts)
  })
}

function renderHost() {
  return render(
    <AgentBuilderHost
      projectId={PROJECT}
      graphId={7}
      graphName="Поддержка"
      graphMode="workflow"
      graphVersion={1}
      initialGraph={makeGraph("Исходный промпт")}
      userRole="GIP"
      canWrite
      onNavigate={vi.fn()}
    />,
  )
}

function editPrompt(value: string) {
  fireEvent.click(screen.getByTestId("agent-node-llm_1"))
  const form = screen.getByRole("form", { name: "Свойства узла llm_1" })
  fireEvent.change(within(form).getByLabelText("Промпт"), { target: { value } })
}

function promptValue(): string {
  const form = screen.getByRole("form", { name: "Свойства узла llm_1" })
  return (within(form).getByLabelText("Промпт") as HTMLTextAreaElement).value
}

beforeEach(() => {
  client.get.mockReset()
  client.post.mockReset()
  client.put.mockReset()
})

describe("Сохранение графа через BFF /api/agent-builder/*", () => {
  it("успех: PUT .../graphs/{id} {graph_json, base_version}, новая версия и dirty сброшен", async () => {
    installServer({
      update: () =>
        ok({
          schema_version: "1",
          graph: { ...graphCard, current_version: 2, graph_json: makeGraph("Новый промпт") },
          version: 2,
        }),
    })
    renderHost()
    editPrompt("Новый промпт")
    expect(screen.getByTestId("dirty-status").textContent).toBe("Есть несохранённые изменения")

    const user = userEvent.setup()
    await user.click(screen.getByRole("button", { name: "Сохранить" }))

    await waitFor(() => expect(screen.getByTestId("save-result").textContent).toContain("версия 2"))
    expect(screen.getByTestId("dirty-status").textContent).toBe("Изменений нет")
    expect(putAttempts).toBe(1)
    const [url, body] = client.put.mock.calls[0]
    expect(url).toBe(GRAPH_URL)
    expect((body as { base_version: number }).base_version).toBe(1)
    const saved = (body as { graph_json: { nodes: { id: string; data: { prompt?: string } }[] } }).graph_json
    expect(saved.nodes.find((n) => n.id === "llm_1")?.data.prompt).toBe("Новый промпт")
    expect(screen.queryByTestId("agent-builder-host-error")).toBeNull()
    expect(screen.queryByTestId("version-conflict")).toBeNull()
  })

  it("409 version_conflict: выбор «Загрузить актуальную версию / Сохранить как новую», введённые данные не теряются", async () => {
    installServer({
      update: (_body, attempt) => {
        if (attempt === 1) {
          return Promise.reject(
            bffError(409, {
              detail: "Конфликт версий: граф на сервере уже изменён.",
              code: "agent_builder_conflict",
              sod_code: "state_conflict",
              reason: "version_conflict",
            }),
          )
        }
        return ok({
          schema_version: "1",
          graph: { ...graphCard, current_version: 6, graph_json: makeGraph("Локальная правка") },
          version: 6,
        })
      },
      getGraph: () => ok({ graph: { ...graphCard, graph_json: makeGraph("Промпт с сервера") }, version: 5 }),
    })
    renderHost()
    editPrompt("Локальная правка")

    const user = userEvent.setup()
    await user.click(screen.getByRole("button", { name: "Сохранить" }))

    const conflict = await screen.findByTestId("version-conflict")
    expect(conflict.getAttribute("role")).toBe("alertdialog")
    expect(within(conflict).getByRole("button", { name: "Загрузить актуальную версию" })).toBeTruthy()
    expect(within(conflict).getByRole("button", { name: "Сохранить как новую" })).toBeTruthy()
    // ошибка дошла до хоста (onApiError → баннер)
    expect(screen.getByTestId("agent-builder-host-error").getAttribute("data-operation")).toBe("save")
    // введённые данные остались в редакторе
    expect(promptValue()).toBe("Локальная правка")
    expect(screen.getByTestId("dirty-status").textContent).toBe("Есть несохранённые изменения")

    // «Сохранить как новую»: base_version = актуальная версия с сервера (5), правки не потеряны
    await user.click(within(conflict).getByRole("button", { name: "Сохранить как новую" }))
    await waitFor(() => expect(screen.getByTestId("save-result").textContent).toContain("версия 6"))
    expect(putAttempts).toBe(2)
    const [secondUrl, secondBody] = client.put.mock.calls[1]
    expect(secondUrl).toBe(GRAPH_URL)
    const body = secondBody as { base_version: number; graph_json: { nodes: { id: string; data: { prompt?: string } }[] } }
    expect(body.base_version).toBe(5)
    expect(body.graph_json.nodes.find((n) => n.id === "llm_1")?.data.prompt).toBe("Локальная правка")
    expect(screen.getByTestId("save-result").textContent).toContain("новая версия")
    expect(screen.getByTestId("dirty-status").textContent).toBe("Изменений нет")
    expect(promptValue()).toBe("Локальная правка")
  })

  it("409: «Загрузить актуальную версию» подставляет graph_json актуальной версии с сервера", async () => {
    const actual = makeGraph("Промпт с сервера")
    installServer({
      update: () =>
        Promise.reject(
          bffError(409, {
            detail: "Конфликт версий.",
            code: "agent_builder_conflict",
            sod_code: "state_conflict",
            reason: "version_conflict",
          }),
        ),
      getGraph: () => ok({ graph: { ...graphCard, graph_json: actual }, version: 5 }),
    })
    renderHost()
    editPrompt("Локальная правка")
    const user = userEvent.setup()
    await user.click(screen.getByRole("button", { name: "Сохранить" }))

    const conflict = await screen.findByTestId("version-conflict")
    await user.click(within(conflict).getByRole("button", { name: "Загрузить актуальную версию" }))

    await waitFor(() => expect(screen.getByTestId("dirty-status").textContent).toBe("Изменений нет"))
    expect(screen.queryByTestId("version-conflict")).toBeNull()
    // после замены графа выделение сброшено — выбираем узел заново и видим промпт сервера
    fireEvent.click(screen.getByTestId("agent-node-llm_1"))
    expect(promptValue()).toBe("Промпт с сервера")
    // GET детали → GET версии 5 (оба — один и тот же маршрут BFF с ?version=5)
    const detailCalls = client.get.mock.calls.filter(([url]) => url === GRAPH_URL)
    expect(detailCalls.length).toBeGreaterThanOrEqual(2)
    expect(detailCalls[1][1]).toMatchObject({ params: { version: 5 } })
  })

  it("422 invalid_graph: сообщение и замечания СОД показаны, поле подсвечено, граф и введённые данные целы", async () => {
    const issue = {
      severity: "error",
      code: "invalid_field",
      message: "Сервер отклонил промпт",
      node_id: "llm_1",
      path: "data.prompt",
    }
    installServer({
      validate: () => ok({ valid: false, errors: [issue], warnings: [] }),
      update: () =>
        Promise.reject(
          bffError(422, {
            detail: "Граф не прошёл валидацию: Сервер отклонил промпт.",
            code: "agent_builder_validation_error",
            sod_code: "invalid_graph",
            issues: [issue],
          }),
        ),
    })
    renderHost()
    editPrompt("Плохой промпт")
    const user = userEvent.setup()
    await user.click(screen.getByRole("button", { name: "Сохранить" }))

    await waitFor(() =>
      expect(screen.getByTestId("save-error").textContent).toContain("Граф не прошёл валидацию"),
    )
    // замечание СОД подсвечивает поле инспектора (node_id + path)
    const form = screen.getByRole("form", { name: "Свойства узла llm_1" })
    expect(within(form).getByTestId("field-error-llm_1-prompt").textContent).toContain("Сервер отклонил промпт")
    // данные не потеряны: правка на месте, dirty не сброшен, узел графа не заменён
    expect(promptValue()).toBe("Плохой промпт")
    expect(screen.getByTestId("dirty-status").textContent).toBe("Есть несохранённые изменения")
    expect(screen.getByTestId("agent-node-llm_1")).toBeTruthy()
    // ошибка API дошла до хоста
    const hostError = screen.getByTestId("agent-builder-host-error")
    expect(hostError.getAttribute("data-operation")).toBe("save")
    expect(hostError.textContent).toContain("Граф не прошёл валидацию")
    expect(putAttempts).toBe(1)
  })

  it("адаптер отдаёт ядру EditorApiError(409, 'version_conflict') и EditorApiError(422, issues)", async () => {
    const api = createGipEditorApi({ projectId: PROJECT, graphId: 7 })
    client.put.mockRejectedValueOnce(
      bffError(409, { detail: "Конфликт", code: "agent_builder_conflict", reason: "version_conflict" }),
    )
    const conflict = await api.saveGraphVersion(makeGraph("x") as never, 1).catch((e: unknown) => e)
    expect(conflict).toBeInstanceOf(EditorApiError)
    expect((conflict as EditorApiError).code).toBe("version_conflict")
    expect((conflict as EditorApiError).status).toBe(409)

    client.put.mockRejectedValueOnce(
      bffError(422, {
        detail: "Невалидно",
        code: "agent_builder_validation_error",
        sod_code: "invalid_graph",
        issues: [{ severity: "error", code: "missing_start", message: "Нет старта", node_id: "llm_1" }],
      }),
    )
    const invalid = await api.saveGraphVersion(makeGraph("x") as never, 1).catch((e: unknown) => e)
    expect(invalid).toBeInstanceOf(EditorApiError)
    expect((invalid as EditorApiError).status).toBe(422)
    expect((invalid as EditorApiError).issues[0]).toMatchObject({ code: "missing_start", node_id: "llm_1" })
  })
})
