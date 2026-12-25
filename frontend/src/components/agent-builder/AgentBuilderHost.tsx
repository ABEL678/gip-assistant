import { useCallback, useMemo, useState } from "react"
import { AgentBuilderEditor } from "@sod/agent-builder-editor"
import type {
  ApiErrorReport,
  EditorConfig,
  GraphJson,
  GraphMode,
} from "@sod/agent-builder-editor"
import "@sod/agent-builder-editor/style.css"
import "./agent-builder-theme.css"
import { createGipEditorApi } from "@/lib/agentBuilderAdapter"

/**
 * Хост конструктора агентов GIP (волна 2.4B, задачи 5.4–5.6).
 *
 * Тонкая обёртка над ядром `@sod/agent-builder-editor`: подключает стили ядра и
 * тему GIP (`data-ab-theme="gip"`, см. agent-builder-theme.css — переменные
 * `--ab-*` → токены GIP/shadcn, без Bootstrap), собирает GIP-адаптер
 * `EditorApi` поверх BFF `/api/agent-builder/*` и показывает последнюю ошибку
 * API, дошедшую до `onApiError` (плюс редактор рисует её сам у себя).
 *
 * Вся логика (холст, инспектор, валидация, 409/422, черновик) — в пакете.
 */
export interface AgentBuilderHostProps {
  projectId: string
  graphId: number
  graphName: string
  graphMode: GraphMode
  /** Номер текущей сохранённой версии (null — граф ещё не сохранён). */
  graphVersion: number | null
  initialGraph: GraphJson | null
  userRole: string
  /** Роль записи GIP (OBSERVER → только чтение: ядро скрывает сохранение/HITL). */
  canWrite: boolean
  onNavigate?: (url: string) => void
}

export function AgentBuilderHost({
  projectId,
  graphId,
  graphName,
  graphMode,
  graphVersion,
  initialGraph,
  userRole,
  canWrite,
  onNavigate,
}: AgentBuilderHostProps) {
  const [hostErrors, setHostErrors] = useState<ApiErrorReport[]>([])

  const api = useMemo(
    () => createGipEditorApi({ projectId, graphId, onNavigate }),
    [projectId, graphId, onNavigate],
  )

  const config = useMemo<EditorConfig>(
    () => ({
      graphId,
      graphName,
      graphMode,
      graphVersion,
      userRole,
      canWrite,
    }),
    [graphId, graphName, graphMode, graphVersion, userRole, canWrite],
  )

  const handleApiError = useCallback((report: ApiErrorReport) => {
    setHostErrors((previous) => [...previous.slice(-2), report])
  }, [])

  const lastError = hostErrors.length > 0 ? hostErrors[hostErrors.length - 1] : null

  return (
    <div data-testid="agent-builder-host">
      {lastError ? (
        <div
          role="alert"
          data-testid="agent-builder-host-error"
          data-operation={lastError.operation}
          className="mb-3 rounded-md border border-status-attention bg-status-attention-subtle px-3 py-2 text-body text-status-attention-on"
        >
          Конструктор агентов: ошибка API ({lastError.operation}) — {lastError.message}
        </div>
      ) : null}
      <AgentBuilderEditor
        api={api}
        config={config}
        initialGraph={initialGraph}
        canWrite={canWrite}
        onNavigate={onNavigate}
        onApiError={handleApiError}
        theme="gip"
      />
    </div>
  )
}
