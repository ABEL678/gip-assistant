import { DEFAULT_GRAPH_SETTINGS } from "@sod/agent-builder-editor"
import type { EditorGraphJson, GraphJson } from "@sod/agent-builder-editor"
import type { Mock } from "vitest"

export interface MockedClient {
  get: Mock
  post: Mock
  put: Mock
  patch: Mock
  delete: Mock
}

/** Ответ «успеха» axios: `{ data }`. */
export function ok<T>(data: T): Promise<{ data: T }> {
  return Promise.resolve({ data })
}

/** Ошибка-конверт BFF в том виде, в каком её видит `toApiError`/адаптер. */
export function bffError(status: number, data: Record<string, unknown>) {
  return Object.assign(new Error(`Request failed with status code ${status}`), {
    isAxiosError: true,
    response: { status, data },
  })
}

export function makeNodes(prompt = "p"): EditorGraphJson["nodes"] {
  return [
    { id: "start", type: "start", data: {}, position: { x: 0, y: 0 } },
    { id: "llm_1", type: "llm", data: { model: "m", prompt }, position: { x: 300, y: 0 } },
    { id: "end", type: "end", data: {}, position: { x: 600, y: 0 } },
  ]
}

export function makeGraph(prompt = "p", name = "Поддержка"): GraphJson {
  return {
    schema_version: 1,
    id: "7",
    name,
    mode: "workflow",
    nodes: makeNodes(prompt),
    edges: [],
    settings: { ...DEFAULT_GRAPH_SETTINGS },
  }
}

export const graphCard = {
  id: 7,
  name: "Поддержка",
  description: null,
  mode: "workflow",
  current_version: 2,
  versions_count: 2,
  updated_at: "2026-12-25T10:00:00Z",
  created_by: null,
}
