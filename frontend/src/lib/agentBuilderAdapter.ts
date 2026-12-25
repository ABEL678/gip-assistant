import axios from "axios"
import { EditorApiError } from "@sod/agent-builder-editor"
import type {
  ApiIssue,
  CreateRunPayload,
  EditorApi,
  EventsResponse,
  GraphDetailResponse,
  HumanResumePayload,
  ImportPayload,
  ImportResponse,
  RunListResponse,
  RunSummary,
  SaveVersionResponse,
  TraceResponse,
  ValidationResponse,
  VersionDetail,
} from "@sod/agent-builder-editor"
import type { EditorGraphJson } from "@sod/agent-builder-editor"
import { agentBuilderApi, type AgentBuilderGraphCard, type AgentBuilderGraphResponse } from "@/api/agentBuilderApi"
import { canonicalJson } from "@/lib/agentRuns"

/**
 * GIP-адаптер `EditorApi` (волна 2.4B, задача 5.5): ядро
 * `@sod/agent-builder-editor` не знает URL и токенов — все вызовы идут через
 * `agentBuilderApi` → `apiClient` GIP → BFF `/api/agent-builder/*` → СОД К7.
 *
 * Маппинг контрактов:
 * - `validateGraph` → `POST .../validate {graph_json}` → `{is_valid, issues}`;
 * - `saveGraphVersion` → `PUT .../graphs/{id} {graph_json, base_version}`;
 *   SOD 409 `state_conflict` (`reason=version_conflict`) → `EditorApiError`
 *   со `status=409`, `code='version_conflict'` (ядро само показывает выбор
 *   «Загрузить актуальную версию» / «Сохранить как новую»);
 * - 422 `invalid_graph` → `EditorApiError` c `issues[]` СОД (ядро подсвечивает
 *   узлы/поля и сохраняет введённые данные — граф остаётся в состоянии);
 * - `getGraphDetail/getGraphVersion` → `GET .../graphs/{id}[?version=N]`
 *   (`graph.graph_json` + `version` → `VersionDetail`);
 * - `importGraph` — `POST .../graphs` (новый граф из шаблона) или
 *   `PUT .../graphs/{target}` (новая версия открытого графа);
 * - запуски — `POST .../runs` `{graph: number, version, input}`; заголовок
 *   `Idempotency-Key` мемоизируется по отпечатку действия (граф + версия +
 *   канонический вход): повтор после ошибки/таймаута и одновременный двойной
 *   клик несут тот же ключ (и один запрос), изменённый запрос — новый ключ,
 *   успешный ответ закрывает действие,
 *   `GET .../runs?graph=`, `GET .../runs/{id}/events?after_seq=`,
 *   `GET .../runs/{id}/trace`, `POST .../runs/{id}/cancel|resume`.
 */

export interface GipEditorApiOptions {
  projectId: string
  /** id открытого графа СОД (number — как требует `EditorConfig.graphId`). */
  graphId: number
  /** Переход приложения (React Router navigate); иначе — `location.assign`. */
  onNavigate?: (url: string) => void
}

/** Маршрут вкладки «Агенты» (GIP): `/projects/:projectId/agents[?graph=<id>]`. */
export function agentBuilderRoute(projectId: string, graphId?: number): string {
  const base = `/projects/${encodeURIComponent(projectId)}/agents`
  return graphId === undefined ? base : `${base}?graph=${encodeURIComponent(String(graphId))}`
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value)
}

function asString(value: unknown): string | null {
  return typeof value === "string" && value.trim() ? value : null
}

/** Замечания СОД → `ApiIssue[]` ядра (сохраняем node_id/path/nodes для подсветки). */
export function normalizeIssues(raw: unknown): ApiIssue[] {
  if (!Array.isArray(raw)) return []
  const issues: ApiIssue[] = []
  for (const item of raw) {
    if (!isRecord(item)) continue
    const message = asString(item.message)
    if (!message) continue
    issues.push({
      ...item,
      severity: asString(item.severity) ?? "error",
      code: asString(item.code) ?? "validation_error",
      message,
    } as ApiIssue)
  }
  return issues
}

function httpFallbackMessage(status: number): string {
  if (status === 403) return "Недостаточно прав для этой операции."
  if (status === 404) return "Объект не найден."
  if (status === 409) return "Конфликт версий: граф на сервере изменён."
  if (status === 422) return "Сервер отклонил граф: проверьте замечания."
  if (status === 503) return "Конструктор агентов недоступен. Повторите попытку позже."
  return `Сервер вернул ошибку ${status}.`
}

/**
 * Ошибка транспорта GIP → `EditorApiError` ядра.
 *
 * Конверт BFF: `{detail, code, sod_code?, reason?, issues?}`. Для конфликта
 * версий (`409` + `reason/sod_code = version_conflict`) код приводится к
 * `version_conflict` — именно его ждёт ядро для выбора «Загрузить актуальную
 * версию / Сохранить как новую».
 */
export function toEditorApiError(error: unknown): EditorApiError {
  if (error instanceof EditorApiError) return error
  if (axios.isAxiosError(error)) {
    const status = error.response?.status ?? 0
    if (status === 0) {
      return new EditorApiError(0, "network_error", "Сервер недоступен. Повторите попытку позже.")
    }
    const data: Record<string, unknown> = isRecord(error.response?.data) ? error.response.data : {}
    const issues = normalizeIssues(data.issues)
    const sodCode = asString(data.sod_code)
    const reason = asString(data.reason)
    const bffCode = asString(data.code)
    const isVersionConflict =
      status === 409 && (reason === "version_conflict" || sodCode === "version_conflict")
    const code = isVersionConflict
      ? "version_conflict"
      : status === 422 && (sodCode === "invalid_graph" || reason === "invalid_graph")
        ? "invalid_graph"
        : (bffCode ?? `http_${status}`)
    const detail = asString(data.detail) ?? (isRecord(error.response?.data) ? asString(error.response?.data.message) : null)
    return new EditorApiError(status, code, detail ?? httpFallbackMessage(status), issues)
  }
  return new EditorApiError(
    0,
    "network_error",
    error instanceof Error ? error.message : "Не удалось выполнить запрос к конструктору агентов.",
  )
}

async function call<T>(fn: () => Promise<T>): Promise<T> {
  try {
    return await fn()
  } catch (error) {
    // Отмена запроса (AbortSignal) не ошибка для UI — пробрасываем как есть.
    if (axios.isCancel(error)) throw error
    throw toEditorApiError(error)
  }
}

function graphVersionNumber(res: AgentBuilderGraphResponse): number | null {
  if (typeof res.version === "number") return res.version
  const graph = res.graph
  if (typeof graph.current_version === "number") return graph.current_version
  if (typeof graph.version === "number") return graph.version
  return null
}

/** Ответ BFF `{graph, version}` → `VersionDetail` ядра (нужен `graph_json`). */
export function toVersionDetail(res: AgentBuilderGraphResponse, version?: number): VersionDetail {
  const graph: AgentBuilderGraphCard = res.graph
  const number = version ?? graphVersionNumber(res) ?? 0
  return {
    version: number,
    graph_json: graph.graph_json as VersionDetail["graph_json"],
    graph_id: typeof graph.id === "number" ? graph.id : undefined,
    created_at: typeof graph.updated_at === "string" ? graph.updated_at : null,
    created_by: typeof graph.created_by === "string" ? graph.created_by : null,
  }
}

function newIdempotencyKey(): string {
  const cryptoApi = globalThis.crypto as Crypto | undefined
  if (cryptoApi && typeof cryptoApi.randomUUID === "function") {
    return cryptoApi.randomUUID()
  }
  return `ab-${Date.now()}-${Math.random().toString(16).slice(2)}`
}

/** Строит GIP-адаптер `EditorApi` поверх BFF `/api/agent-builder/*`. */
export function createGipEditorApi(options: GipEditorApiOptions): EditorApi {
  const { projectId, graphId, onNavigate } = options
  const numericGraphId = graphId
  // Идемпотентность запуска — свойство действия, а не HTTP-вызова.
  // `runKeys`: отпечаток действия → ключ (живёт до успешного ответа, на ошибке
  // не сбрасывается); `runsInFlight`: одновременные одинаковые вызовы
  // разделяют один POST (двойной клик → один запуск).
  const runKeys = new Map<string, string>()
  const runsInFlight = new Map<string, Promise<{ run: RunSummary }>>()

  function runFingerprint(graph: number, version: number, input: Record<string, unknown>): string {
    return canonicalJson({ projectId, graph, version, input })
  }

  async function currentGraphDetail(signal?: AbortSignal): Promise<GraphDetailResponse> {
    const res = await call(() => agentBuilderApi.getGraph(projectId, numericGraphId, { signal }))
    const current = graphVersionNumber(res)
    return {
      graph: res.graph as unknown as Record<string, unknown>,
      current_version: current,
      versions: current !== null ? [{ version: current }] : [],
    }
  }

  return {
    async validateGraph(graph: EditorGraphJson, signal?: AbortSignal): Promise<ValidationResponse> {
      const res = await call(() =>
        agentBuilderApi.validateGraph(projectId, { graph_json: graph }, signal),
      )
      const errors = normalizeIssues(res.errors)
      const warnings = normalizeIssues(res.warnings)
      return { is_valid: Boolean(res.valid), issues: [...errors, ...warnings] }
    },

    async saveGraphVersion(
      graph: EditorGraphJson,
      baseVersion: number,
      signal?: AbortSignal,
    ): Promise<SaveVersionResponse> {
      const res = await call(() =>
        agentBuilderApi.updateGraph(
          projectId,
          numericGraphId,
          { graph_json: graph, base_version: baseVersion },
          signal,
        ),
      )
      const detail = toVersionDetail(res)
      return {
        graph: res.graph as unknown as Record<string, unknown>,
        version: {
          version: detail.version,
          created_at: detail.created_at ?? null,
          created_by: detail.created_by ?? null,
        },
      }
    },

    getGraphDetail(signal?: AbortSignal): Promise<GraphDetailResponse> {
      return currentGraphDetail(signal)
    },

    async getGraphVersion(
      version: number,
      signal?: AbortSignal,
    ): Promise<{ version: VersionDetail }> {
      const res = await call(() =>
        agentBuilderApi.getGraph(projectId, numericGraphId, { version, signal }),
      )
      return { version: toVersionDetail(res, version) }
    },

    async importGraph(payload: ImportPayload, signal?: AbortSignal): Promise<ImportResponse> {
      const target = payload.target_graph_id
      if (typeof target === "number") {
        let base = typeof payload.base_version === "number" && payload.base_version >= 1
          ? payload.base_version
          : null
        if (base === null) {
          const detail = await currentGraphDetail(signal)
          base = detail.current_version ?? 1
        }
        const res = await call(() =>
          agentBuilderApi.updateGraph(
            projectId,
            target,
            { graph_json: payload.graph, base_version: base as number },
            signal,
          ),
        )
        return {
          graph: res.graph as unknown as Record<string, unknown>,
          version: toVersionDetail(res),
          created: false,
        }
      }
      const graphName =
        asString(payload.name) ??
        (isRecord(payload.graph) ? asString(payload.graph.name) : null) ??
        "Импортированный граф"
      const mode = isRecord(payload.graph) ? asString(payload.graph.mode) : null
      const res = await call(() =>
        agentBuilderApi.createGraph(
          projectId,
          { name: graphName, mode, graph: payload.graph },
          signal,
        ),
      )
      return {
        graph: res.graph as unknown as Record<string, unknown>,
        version: toVersionDetail(res),
        created: true,
      }
    },

    createRun(payload: CreateRunPayload, signal?: AbortSignal): Promise<{ run: RunSummary }> {
      const graph = Number(payload.graph)
      const version = Number(payload.version)
      if (!Number.isInteger(graph) || graph < 1 || !Number.isInteger(version) || version < 1) {
        return Promise.reject(
          new EditorApiError(
            422,
            "invalid_run_selector",
            "Номер графа и версии должны быть целыми положительными числами.",
          ),
        )
      }
      const fingerprint = runFingerprint(graph, version, payload.input ?? {})
      const inFlight = runsInFlight.get(fingerprint)
      if (inFlight) return inFlight
      let key = runKeys.get(fingerprint)
      if (!key) {
        key = newIdempotencyKey()
        runKeys.set(fingerprint, key)
      }
      const request: Promise<{ run: RunSummary }> = call(() =>
        agentBuilderApi.createRun(
          projectId,
          { graph, version, input: payload.input },
          key as string,
          signal,
        ),
      )
        .then((res) => {
          // Успех (201 или повторный 200 с тем же run) закрывает действие:
          // следующий явный запуск с теми же данными — новое действие.
          runKeys.delete(fingerprint)
          return { run: res.run as unknown as RunSummary }
        })
        .finally(() => {
          if (runsInFlight.get(fingerprint) === request) runsInFlight.delete(fingerprint)
        })
      runsInFlight.set(fingerprint, request)
      return request
    },

    async listRuns(signal?: AbortSignal): Promise<RunListResponse> {
      const res = await call(() =>
        agentBuilderApi.listRuns(projectId, { graph: String(numericGraphId) }, signal),
      )
      return {
        runs: res.runs as unknown as RunSummary[],
        count: typeof res.count === "number" ? res.count : res.runs.length,
      }
    },

    async getRunEvents(
      runId: number,
      afterSeq: number,
      signal?: AbortSignal,
    ): Promise<EventsResponse> {
      const res = await call(() =>
        agentBuilderApi.getRunEvents(projectId, runId, afterSeq, signal),
      )
      return res as unknown as EventsResponse
    },

    async cancelRun(runId: number, signal?: AbortSignal): Promise<{ run: RunSummary }> {
      const res = await call(() => agentBuilderApi.cancelRun(projectId, runId, signal))
      return { run: res.run as unknown as RunSummary }
    },

    async resumeRun(
      runId: number,
      payload: HumanResumePayload,
      signal?: AbortSignal,
    ): Promise<{ run: RunSummary }> {
      const data = isRecord(payload.data) ? payload.data : null
      const res = await call(() =>
        agentBuilderApi.resumeRun(
          projectId,
          runId,
          {
            decision: payload.decision,
            data,
            comment: typeof payload.comment === "string" ? payload.comment : null,
          },
          signal,
        ),
      )
      return { run: res.run as unknown as RunSummary }
    },

    async getRunTrace(runId: number, signal?: AbortSignal): Promise<TraceResponse> {
      const res = await call(() => agentBuilderApi.getRunTrace(projectId, runId, signal))
      return res as unknown as TraceResponse
    },

    editorUrlForGraph(id: number): string {
      return agentBuilderRoute(projectId, id)
    },

    navigate(url: string): void {
      if (onNavigate) {
        onNavigate(url)
        return
      }
      window.location.assign(url)
    },
  }
}
