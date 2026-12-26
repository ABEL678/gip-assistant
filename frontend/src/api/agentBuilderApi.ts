import { apiClient } from "./client"

/**
 * BFF конструктора агентов СОД (К7) — `/api/agent-builder/*` (волна 2.4B, 5.5).
 *
 * Тонкий типизированный слой над `apiClient` GIP: JWT, refresh и baseURL `/api`
 * живут в `client.ts`; проект и инициатор подставляет backend GIP. Эндпоинты и
 * конверт ошибок — `docs/AGENT_BUILDER_INTEGRATION.md` §3.
 */

export interface AgentBuilderMeta {
  enabled: boolean
  schema_version?: string
}

/** Карточка графа СОД (+ `graph_json` в detail-ответе). */
export interface AgentBuilderGraphCard {
  id: number
  name: string
  description?: string | null
  mode?: string | null
  current_version?: number | null
  versions_count?: number
  created_at?: string | null
  updated_at?: string | null
  created_by?: string | null
  graph_json?: unknown
  [key: string]: unknown
}

export interface AgentBuilderGraphListResponse {
  schema_version?: string
  graphs: AgentBuilderGraphCard[]
  count: number
}

export interface AgentBuilderGraphResponse {
  schema_version?: string
  graph: AgentBuilderGraphCard
  version: number | null
}

export interface AgentBuilderGraphCreatePayload {
  name: string
  description?: string | null
  mode?: string | null
  graph: unknown
}

export interface AgentBuilderGraphUpdatePayload {
  graph_json: unknown
  base_version: number
}

/** Метаданные шаблона должности института (К7, волна 2 СОД); у builtin отсутствуют. */
export interface AgentBuilderTemplateMetadata {
  position_code?: string
  title?: string
  origin?: string
  functions?: string[]
  disciplines?: string[]
  stages?: string[]
  catalog_url?: string
  [key: string]: unknown
}

export interface AgentBuilderTemplate {
  id: string
  name: string
  description?: string | null
  mode?: string | null
  builtin?: boolean
  graph_json: unknown
  /** Ключ появился в новых institute-шаблонах; старый ответ из 3 builtin его не содержит. */
  metadata?: AgentBuilderTemplateMetadata | null
  [key: string]: unknown
}

export interface AgentBuilderTemplateListResponse {
  schema_version?: string
  templates: AgentBuilderTemplate[]
  count: number
}

export interface AgentBuilderValidateResponse {
  schema_version?: string
  valid: boolean
  errors: unknown[]
  warnings: unknown[]
}

export interface AgentBuilderRunCreatePayload {
  /** Номер (id) графа СОД — целое число (К7: `IntegerField`, не строка). */
  graph?: number
  version?: number
  graph_version?: number
  input: Record<string, unknown>
}

export interface AgentBuilderRunResponse {
  schema_version?: string
  run: Record<string, unknown>
}

export interface AgentBuilderRunListResponse {
  schema_version?: string
  runs: Record<string, unknown>[]
  count: number
}

export interface AgentBuilderEventsResponse {
  schema_version?: string
  run_id: number
  status: string
  is_terminal: boolean
  events: Record<string, unknown>[]
  next_after_seq: number
  has_more: boolean
}

export interface AgentBuilderTraceResponse {
  schema_version?: string
  run_id?: number
  run: Record<string, unknown>
  spans: Record<string, unknown>[]
  events: Record<string, unknown>[]
  summary: Record<string, unknown>
}

export interface AgentBuilderResumePayload {
  decision: "approve" | "reject" | "edit"
  data?: Record<string, unknown> | null
  comment?: string | null
}

function projectBase(projectId: string): string {
  return `/agent-builder/projects/${encodeURIComponent(projectId)}`
}

function graphPath(projectId: string, graphId: string | number): string {
  return `${projectBase(projectId)}/graphs/${encodeURIComponent(String(graphId))}`
}

function runPath(projectId: string, runId: number | string): string {
  return `${projectBase(projectId)}/runs/${encodeURIComponent(String(runId))}`
}

export const agentBuilderApi = {
  async getMeta(): Promise<AgentBuilderMeta> {
    const { data } = await apiClient.get<AgentBuilderMeta>("/agent-builder/meta")
    return data
  },

  async listGraphs(projectId: string, signal?: AbortSignal): Promise<AgentBuilderGraphListResponse> {
    const { data } = await apiClient.get<AgentBuilderGraphListResponse>(
      `${projectBase(projectId)}/graphs`,
      { signal },
    )
    return data
  },

  async getGraph(
    projectId: string,
    graphId: string | number,
    options?: { version?: number; signal?: AbortSignal },
  ): Promise<AgentBuilderGraphResponse> {
    const { data } = await apiClient.get<AgentBuilderGraphResponse>(
      graphPath(projectId, graphId),
      {
        params: options?.version !== undefined ? { version: options.version } : undefined,
        signal: options?.signal,
      },
    )
    return data
  },

  async createGraph(
    projectId: string,
    payload: AgentBuilderGraphCreatePayload,
    signal?: AbortSignal,
  ): Promise<AgentBuilderGraphResponse> {
    const { data } = await apiClient.post<AgentBuilderGraphResponse>(
      `${projectBase(projectId)}/graphs`,
      payload,
      { signal },
    )
    return data
  },

  async updateGraph(
    projectId: string,
    graphId: string | number,
    payload: AgentBuilderGraphUpdatePayload,
    signal?: AbortSignal,
  ): Promise<AgentBuilderGraphResponse> {
    const { data } = await apiClient.put<AgentBuilderGraphResponse>(
      graphPath(projectId, graphId),
      payload,
      { signal },
    )
    return data
  },

  async listTemplates(
    projectId: string,
    signal?: AbortSignal,
  ): Promise<AgentBuilderTemplateListResponse> {
    const { data } = await apiClient.get<AgentBuilderTemplateListResponse>(
      `${projectBase(projectId)}/templates`,
      { signal },
    )
    return data
  },

  async validateGraph(
    projectId: string,
    payload: { graph_json: unknown },
    signal?: AbortSignal,
  ): Promise<AgentBuilderValidateResponse> {
    const { data } = await apiClient.post<AgentBuilderValidateResponse>(
      `${projectBase(projectId)}/validate`,
      payload,
      { signal },
    )
    return data
  },

  async createRun(
    projectId: string,
    payload: AgentBuilderRunCreatePayload,
    idempotencyKey: string,
    signal?: AbortSignal,
  ): Promise<AgentBuilderRunResponse> {
    const { data } = await apiClient.post<AgentBuilderRunResponse>(
      `${projectBase(projectId)}/runs`,
      payload,
      { signal, headers: { "Idempotency-Key": idempotencyKey } },
    )
    return data
  },

  async listRuns(
    projectId: string,
    params?: { graph?: string; status?: string },
    signal?: AbortSignal,
  ): Promise<AgentBuilderRunListResponse> {
    const { data } = await apiClient.get<AgentBuilderRunListResponse>(
      `${projectBase(projectId)}/runs`,
      { params, signal },
    )
    return data
  },

  async getRun(
    projectId: string,
    runId: number | string,
    signal?: AbortSignal,
  ): Promise<AgentBuilderRunResponse> {
    const { data } = await apiClient.get<AgentBuilderRunResponse>(runPath(projectId, runId), {
      signal,
    })
    return data
  },

  async getRunEvents(
    projectId: string,
    runId: number | string,
    afterSeq: number,
    signal?: AbortSignal,
  ): Promise<AgentBuilderEventsResponse> {
    const { data } = await apiClient.get<AgentBuilderEventsResponse>(
      `${runPath(projectId, runId)}/events`,
      { params: { after_seq: Math.max(0, Math.floor(afterSeq)) }, signal },
    )
    return data
  },

  async getRunTrace(
    projectId: string,
    runId: number | string,
    signal?: AbortSignal,
  ): Promise<AgentBuilderTraceResponse> {
    const { data } = await apiClient.get<AgentBuilderTraceResponse>(
      `${runPath(projectId, runId)}/trace`,
      { signal },
    )
    return data
  },

  async cancelRun(
    projectId: string,
    runId: number | string,
    signal?: AbortSignal,
  ): Promise<AgentBuilderRunResponse> {
    const { data } = await apiClient.post<AgentBuilderRunResponse>(
      `${runPath(projectId, runId)}/cancel`,
      {},
      { signal },
    )
    return data
  },

  async resumeRun(
    projectId: string,
    runId: number | string,
    payload: AgentBuilderResumePayload,
    signal?: AbortSignal,
  ): Promise<AgentBuilderRunResponse> {
    const { data } = await apiClient.post<AgentBuilderRunResponse>(
      `${runPath(projectId, runId)}/resume`,
      payload,
      { signal },
    )
    return data
  },
}
