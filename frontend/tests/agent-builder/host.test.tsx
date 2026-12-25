import { beforeAll, describe, expect, it, vi } from "vitest"
import { fireEvent, render, screen, within } from "@testing-library/react"

vi.mock("@/api/client", () => ({
  apiClient: {
    get: vi.fn(),
    post: vi.fn(),
    put: vi.fn(),
    patch: vi.fn(),
    delete: vi.fn(),
  },
}))

import { AgentBuilderHost } from "@/components/agent-builder/AgentBuilderHost"
import { installFlowMocks } from "./flowMocks"
import { makeGraph } from "./fixtures"

beforeAll(() => installFlowMocks())

const PROJECT = "11111111-2222-3333-4444-555555555555"

function renderHost(overrides: Partial<Parameters<typeof AgentBuilderHost>[0]> = {}) {
  const props: Parameters<typeof AgentBuilderHost>[0] = {
    projectId: PROJECT,
    graphId: 7,
    graphName: "Поддержка",
    graphMode: "workflow",
    graphVersion: 2,
    initialGraph: makeGraph("Привет"),
    userRole: "GIP",
    canWrite: true,
    onNavigate: vi.fn(),
    ...overrides,
  }
  return render(<AgentBuilderHost {...props} />)
}

describe("AgentBuilderHost: тема shadcn/UI-кит GIP, холст и инспектор", () => {
  it("рендерит ядро в обёртке GIP с data-ab-theme=gip и классами хоста", () => {
    renderHost()
    const root = screen.getByTestId("agent-builder")
    expect(root.className).toContain("agent-builder")
    expect(root.getAttribute("data-ab-theme")).toBe("gip")
    expect(screen.getByTestId("agent-builder-host")).toBeTruthy()
  })

  it("холст React Flow и узлы графа отрисованы", () => {
    renderHost()
    expect(document.querySelector(".react-flow")).not.toBeNull()
    expect(document.querySelector(".agent-builder__canvas")).not.toBeNull()
    expect(screen.getByTestId("agent-node-llm_1")).toBeTruthy()
    expect(screen.getByTestId("agent-node-start")).toBeTruthy()
    expect(screen.getByTestId("agent-node-end")).toBeTruthy()
    expect(document.querySelector(".agent-builder__palette")).not.toBeNull()
    expect(document.querySelector(".agent-palette__list")).not.toBeNull()
    // стартовый узел не редактируется, инспектор пуст до выбора
    expect(screen.queryByRole("form", { name: "Свойства узла llm_1" })).toBeNull()
  })

  it("выбор узла открывает инспектор с полем «Промпт» и значением из graph_json", () => {
    renderHost()
    fireEvent.click(screen.getByTestId("agent-node-llm_1"))
    const form = screen.getByRole("form", { name: "Свойства узла llm_1" })
    expect(within(form).getByLabelText("Промпт")).toBeTruthy()
    expect((within(form).getByLabelText("Промпт") as HTMLInputElement | HTMLTextAreaElement).value).toBe("Привет")
    expect(document.querySelector(".agent-inspector")).not.toBeNull()
  })

  it("роль только чтения (canWrite=false): сохранение недоступно, показано «только просмотр»", () => {
    renderHost({ userRole: "OBSERVER", canWrite: false })
    const root = screen.getByTestId("agent-builder")
    expect(root.textContent).toContain("только просмотр")
    // ядро скрывает кнопку сохранения для роли только чтения
    expect(screen.queryByRole("button", { name: "Сохранить" })).toBeNull()
    // холст при этом доступен для просмотра
    expect(screen.getByTestId("agent-node-llm_1")).toBeTruthy()
  })
})
