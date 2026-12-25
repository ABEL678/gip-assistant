import type { RunSummary } from "@sod/agent-builder-editor"
import type { AgentBuilderGraphCard } from "@/api/agentBuilderApi"
import {
  RUN_STATUS_FILTER_OPTIONS,
  describeAgentServiceError,
  formatNumber,
  runStatusLabel,
} from "@/lib/agentRuns"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { ErrorState } from "@/components/ErrorState"

/**
 * История запусков проекта (волна 2.5, задача 6.1): фильтры «статус» и
 * «граф» уходят в BFF `GET .../runs?status=&graph=` (сервер фильтрует сам),
 * список обновляется по кнопке и после действий с запусками.
 */
export interface AgentRunHistoryProps {
  runs: RunSummary[]
  graphs: AgentBuilderGraphCard[]
  statusFilter: string
  graphFilter: string
  onStatusFilterChange: (value: string) => void
  onGraphFilterChange: (value: string) => void
  loading: boolean
  error: unknown
  onRetry: () => void
  onRefresh: () => void
  refreshing: boolean
  selectedRunId: number | null
  onOpen: (run: RunSummary) => void
}

const SELECT_CLASS =
  "h-9 rounded-md border border-input bg-background px-3 text-body focus-visible:outline-none focus-visible:shadow-ring"

function formatDateTime(value: string | null | undefined): string {
  if (!value) return "—"
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString("ru-RU")
}

export function AgentRunHistory({
  runs,
  graphs,
  statusFilter,
  graphFilter,
  onStatusFilterChange,
  onGraphFilterChange,
  loading,
  error,
  onRetry,
  onRefresh,
  refreshing,
  selectedRunId,
  onOpen,
}: AgentRunHistoryProps) {
  const graphName = (graphId: number | null | undefined): string => {
    if (graphId === null || graphId === undefined) return "—"
    const found = graphs.find((graph) => String(graph.id) === String(graphId))
    return found ? found.name : `#${graphId}`
  }

  const view = error
    ? describeAgentServiceError(error, "Не удалось загрузить историю запусков")
    : null

  return (
    <section className="space-y-3" aria-labelledby="agent-runs-title" data-testid="agent-runs-history">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="space-y-1">
          <h2 id="agent-runs-title" className="text-subhead">
            История запусков
          </h2>
          <p className="text-body text-muted-foreground">
            Запуски проекта. Выберите запуск, чтобы наблюдать статус, события, трассу и решения HITL.
          </p>
        </div>
        <Button
          type="button"
          variant="outline"
          size="sm"
          data-testid="agent-runs-refresh"
          disabled={refreshing}
          onClick={onRefresh}
        >
          {refreshing ? "Обновление…" : "Обновить"}
        </Button>
      </div>

      <div className="flex flex-wrap items-end gap-3">
        <div className="space-y-1">
          <label className="block text-caption text-muted-foreground" htmlFor="agent-run-status-filter">
            Статус
          </label>
          <select
            id="agent-run-status-filter"
            data-testid="agent-run-status-filter"
            className={SELECT_CLASS}
            value={statusFilter}
            onChange={(event) => onStatusFilterChange(event.target.value)}
          >
            {RUN_STATUS_FILTER_OPTIONS.map((option) => (
              <option key={option.value || "all"} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </div>
        <div className="space-y-1">
          <label className="block text-caption text-muted-foreground" htmlFor="agent-run-graph-filter">
            Граф
          </label>
          <select
            id="agent-run-graph-filter"
            data-testid="agent-run-graph-filter"
            className={SELECT_CLASS}
            value={graphFilter}
            onChange={(event) => onGraphFilterChange(event.target.value)}
          >
            <option value="">Все графы</option>
            {graphs.map((graph) => (
              <option key={String(graph.id)} value={String(graph.id)}>
                {graph.name}
              </option>
            ))}
          </select>
        </div>
      </div>

      {loading ? (
        <p className="text-body text-muted-foreground" role="status" data-testid="agent-runs-loading">
          Загрузка истории запусков…
        </p>
      ) : view ? (
        <div data-testid="agent-runs-error">
          <ErrorState
            message={view.title}
            hint={view.hint}
            detail={view.detail}
            onRetry={view.canRetry ? onRetry : undefined}
          />
        </div>
      ) : runs.length === 0 ? (
        <p
          className="rounded-lg border border-dashed border-border px-4 py-6 text-body text-muted-foreground"
          data-testid="agent-runs-empty"
        >
          {statusFilter || graphFilter
            ? "Запусков с такими фильтрами нет."
            : "Запусков пока нет — запустите граф или шаблон выше."}
        </p>
      ) : (
        <div className="overflow-x-auto rounded-lg border border-border">
          <table className="w-full text-body" aria-label="История запусков агентов">
            <thead className="bg-muted text-left text-caption text-muted-foreground">
              <tr>
                <th scope="col" className="px-3 py-2 font-medium">Запуск</th>
                <th scope="col" className="px-3 py-2 font-medium">Статус</th>
                <th scope="col" className="px-3 py-2 font-medium">Граф</th>
                <th scope="col" className="px-3 py-2 font-medium">Создан</th>
                <th scope="col" className="px-3 py-2 font-medium">Токены</th>
                <th scope="col" className="px-3 py-2 font-medium">Действие</th>
              </tr>
            </thead>
            <tbody>
              {runs.map((run) => {
                const tokens = (run.tokens_in ?? 0) + (run.tokens_out ?? 0)
                const selected = run.id === selectedRunId
                return (
                  <tr
                    key={run.id}
                    data-testid={`agent-run-row-${run.id}`}
                    className={selected ? "border-t border-border bg-muted/50" : "border-t border-border"}
                  >
                    <td className="px-3 py-2 font-mono">#{run.id}</td>
                    <td className="px-3 py-2">
                      <Badge variant="outline" data-testid={`agent-run-row-status-${run.id}`}>
                        {runStatusLabel(run.status)}
                      </Badge>
                    </td>
                    <td className="px-3 py-2">{graphName(run.graph_id)}</td>
                    <td className="px-3 py-2 text-muted-foreground">{formatDateTime(run.created_at)}</td>
                    <td className="px-3 py-2 tabular-nums">{formatNumber(tokens)}</td>
                    <td className="px-3 py-2">
                      <Button
                        type="button"
                        size="sm"
                        variant={selected ? "default" : "outline"}
                        data-testid={`agent-run-open-${run.id}`}
                        aria-pressed={selected}
                        onClick={() => onOpen(run)}
                      >
                        {selected ? "Выбран" : "Открыть"}
                      </Button>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}
