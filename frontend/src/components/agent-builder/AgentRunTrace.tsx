import { useMemo, useState } from "react"
import { useQuery } from "@tanstack/react-query"
import type { TraceSpan } from "@sod/agent-builder-editor"
import { agentBuilderApi } from "@/api/agentBuilderApi"
import {
  asNumber,
  asRecord,
  asText,
  buildReplaySteps,
  formatDuration,
  formatNumber,
  normalizeEvents,
  normalizeSpans,
  runStatusLabel,
  type ReplayStep,
} from "@/lib/agentRuns"
import { Button } from "@/components/ui/button"
import { ErrorState } from "@/components/ErrorState"

/**
 * Трасса и пошаговое воспроизведение запуска (волна 2.5, задача 6.3).
 *
 * Данные — только `GET .../runs/{id}/trace` (сохранённые события и спаны;
 * payload/meta маскированы сервером СОД). Воспроизведение — чистые функции
 * над этим снимком: шаги вперёд/назад, выбор шага, подсветка текущего.
 * Никаких POST запуска/cancel/resume и вызовов инструментов/LLM здесь нет —
 * кнопки меняют только локальный индекс шага.
 *
 * Панели ядра `@sod/agent-builder-editor` (ReplayPanel/ExecutionPanel) не
 * входят в публичный экспорт пакета (только `useRunExecution`/`buildReplaySteps`),
 * поэтому рабочее место GIP реализует трассу на TanStack Query и чистых
 * помощниках `@/lib/agentRuns`.
 */
export interface AgentRunTraceProps {
  projectId: string
  runId: number | string
}

function stepRows(step: ReplayStep): Array<[string, string]> {
  const rows: Array<[string, string]> = [
    ["Событие", `${step.label} (${step.type})`],
    ["seq", String(step.seq)],
    ["Узел", step.nodeId ? `${step.nodeId}${step.nodeType ? ` · ${step.nodeType}` : ""}` : "—"],
    ["Статус", step.status ?? "—"],
    ["Длительность", formatDuration(step.durationMs)],
    [
      "Токены",
      step.tokensTotal !== null
        ? `${step.tokensTotal} (вход ${formatNumber(step.tokensIn)}, выход ${formatNumber(step.tokensOut)})`
        : "—",
    ],
  ]
  if (step.model) rows.push(["Модель", step.model])
  if (step.toolName) rows.push(["Инструмент", step.toolName])
  if (step.decision) rows.push(["Решение", step.decision])
  if (step.comment) rows.push(["Комментарий", step.comment])
  if (step.errorCode) {
    rows.push(["Ошибка", `${step.errorCode}${step.errorMessage ? `: ${step.errorMessage}` : ""}`])
  }
  if (step.span) {
    rows.push(["Спан", `${step.span.kind} · ${step.span.name} · ${step.span.status}`])
  }
  return rows
}

function jsonText(value: unknown): string {
  return JSON.stringify(value, null, 2)
}

function spanTokens(span: TraceSpan): string {
  const total = (span.tokens_in ?? 0) + (span.tokens_out ?? 0)
  if (span.tokens_in == null && span.tokens_out == null) return "—"
  return `${total} (вход ${formatNumber(span.tokens_in)}, выход ${formatNumber(span.tokens_out)})`
}

export function AgentRunTrace({ projectId, runId }: AgentRunTraceProps) {
  const [index, setIndex] = useState(0)
  const traceQuery = useQuery({
    queryKey: ["agent-builder", "trace", projectId, runId],
    queryFn: ({ signal }) => agentBuilderApi.getRunTrace(projectId, runId, signal),
    retry: false,
    refetchOnWindowFocus: false,
  })

  const trace = traceQuery.data
  const events = useMemo(() => normalizeEvents(trace?.events ?? []), [trace])
  const spans = useMemo(() => normalizeSpans(trace?.spans ?? []), [trace])
  const steps = useMemo(() => buildReplaySteps(events, spans), [events, spans])
  const safeIndex = steps.length > 0 ? Math.min(index, steps.length - 1) : 0
  const current = steps.length > 0 ? steps[safeIndex] : null
  const run = asRecord(trace?.run)
  const summary = asRecord(trace?.summary)
  const summaryTokensIn =
    asNumber(summary.tokens_in) ?? spans.reduce((sum, span) => sum + (span.tokens_in ?? 0), 0)
  const summaryTokensOut =
    asNumber(summary.tokens_out) ?? spans.reduce((sum, span) => sum + (span.tokens_out ?? 0), 0)

  return (
    <section
      className="space-y-3 rounded-lg border border-border bg-card p-4"
      aria-labelledby="agent-trace-title"
      data-testid="agent-trace-panel"
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="space-y-1">
          <h3 id="agent-trace-title" className="text-subhead">
            Трасса и воспроизведение
          </h3>
          <p className="text-caption text-muted-foreground">
            Только сохранённые события и спаны (данные маскированы сервером). Воспроизведение
            не запускает инструменты и LLM и не отправляет POST-запросы.
          </p>
        </div>
        <Button
          type="button"
          size="sm"
          variant="outline"
          data-testid="agent-trace-refresh"
          disabled={traceQuery.isFetching}
          onClick={() => void traceQuery.refetch()}
        >
          {traceQuery.isFetching ? "Загрузка…" : "Обновить трассу"}
        </Button>
      </div>

      {traceQuery.isPending ? (
        <p className="text-body text-muted-foreground" role="status" data-testid="agent-trace-loading">
          Загрузка трассы…
        </p>
      ) : traceQuery.isError ? (
        <div data-testid="agent-trace-error">
          <ErrorState
            message="Не удалось загрузить трассу запуска"
            hint="Трасса строится только по сохранённым данным. Повторите запрос позже."
            detail={
              traceQuery.error instanceof Error ? traceQuery.error.message : undefined
            }
            onRetry={() => void traceQuery.refetch()}
          />
        </div>
      ) : !trace || (steps.length === 0 && spans.length === 0) ? (
        <p
          className="rounded-md border border-dashed border-border px-3 py-4 text-body text-muted-foreground"
          data-testid="agent-trace-empty"
        >
          В трассе пока нет сохранённых событий и спанов.
        </p>
      ) : (
        <>
          <div
            className="flex flex-wrap gap-x-6 gap-y-1 rounded-md bg-muted px-3 py-2 text-body"
            data-testid="agent-trace-summary"
          >
            <span>
              Статус запуска: <strong>{runStatusLabel(asText(run.status))}</strong>
            </span>
            <span>
              Токены: вход {formatNumber(summaryTokensIn)}, выход {formatNumber(summaryTokensOut)}
            </span>
            <span>Событий: {events.length}</span>
            <span>Спанов: {spans.length}</span>
          </div>

          {current ? (
            <div className="space-y-3" data-testid="agent-replay">
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  data-testid="agent-replay-prev"
                  disabled={safeIndex <= 0}
                  onClick={() => setIndex(Math.max(0, safeIndex - 1))}
                >
                  Назад
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  data-testid="agent-replay-next"
                  disabled={safeIndex >= steps.length - 1}
                  onClick={() => setIndex(Math.min(steps.length - 1, safeIndex + 1))}
                >
                  Вперёд
                </Button>
                <span className="text-caption text-muted-foreground" data-testid="agent-replay-position">
                  Шаг {safeIndex + 1} из {steps.length}
                </span>
              </div>

              <div
                className="rounded-md border border-border p-3"
                data-testid="agent-replay-current"
                data-step-index={current.index}
                data-step-seq={current.seq}
              >
                <dl className="grid gap-x-4 gap-y-1 text-body sm:grid-cols-[max-content_1fr]">
                  {stepRows(current).map(([label, value]) => (
                    <div key={label} className="contents">
                      <dt className="text-muted-foreground">{label}</dt>
                      <dd className="break-words">{value}</dd>
                    </div>
                  ))}
                  {current.input !== null && current.input !== undefined ? (
                    <div className="contents">
                      <dt className="text-muted-foreground">Вход (маскировано)</dt>
                      <dd>
                        <pre className="max-h-48 overflow-auto rounded bg-muted p-2 text-caption">
                          {jsonText(current.input)}
                        </pre>
                      </dd>
                    </div>
                  ) : null}
                  {current.output !== null && current.output !== undefined ? (
                    <div className="contents">
                      <dt className="text-muted-foreground">Выход (маскировано)</dt>
                      <dd>
                        <pre className="max-h-48 overflow-auto rounded bg-muted p-2 text-caption">
                          {jsonText(current.output)}
                        </pre>
                      </dd>
                    </div>
                  ) : null}
                </dl>
              </div>

              <ol className="space-y-1" aria-label="Шаги воспроизведения">
                {steps.map((step) => {
                  const active = step.index === safeIndex
                  return (
                    <li key={step.seq}>
                      <button
                        type="button"
                        data-testid={`agent-replay-step-${step.index}`}
                        aria-current={active ? "step" : undefined}
                        className={
                          active
                            ? "w-full rounded-md border border-primary bg-secondary px-3 py-1.5 text-left text-body"
                            : "w-full rounded-md border border-border px-3 py-1.5 text-left text-body hover:bg-muted"
                        }
                        onClick={() => setIndex(step.index)}
                      >
                        <span className="font-mono text-caption text-muted-foreground">#{step.seq}</span>{" "}
                        {step.label}
                        {step.nodeId ? (
                          <span className="text-caption text-muted-foreground"> · {step.nodeId}</span>
                        ) : null}
                      </button>
                    </li>
                  )
                })}
              </ol>
            </div>
          ) : null}

          {spans.length > 0 ? (
            <div className="space-y-2" data-testid="agent-trace-spans">
              <h4 className="text-body font-medium">Спаны</h4>
              <div className="overflow-x-auto rounded-md border border-border">
                <table className="w-full text-caption" aria-label="Спаны трассы запуска">
                  <thead className="bg-muted text-left text-muted-foreground">
                    <tr>
                      <th scope="col" className="px-2 py-1.5 font-medium">kind / name</th>
                      <th scope="col" className="px-2 py-1.5 font-medium">Узел</th>
                      <th scope="col" className="px-2 py-1.5 font-medium">Статус</th>
                      <th scope="col" className="px-2 py-1.5 font-medium">Длительность</th>
                      <th scope="col" className="px-2 py-1.5 font-medium">Токены</th>
                      <th scope="col" className="px-2 py-1.5 font-medium">Модель / данные</th>
                    </tr>
                  </thead>
                  <tbody>
                    {spans.map((span) => (
                      <tr key={span.id} className="border-t border-border" data-testid={`agent-span-${span.id}`}>
                        <td className="px-2 py-1.5">
                          <span className="font-mono">{span.kind}</span> · {span.name}
                        </td>
                        <td className="px-2 py-1.5">{span.node_id ?? "—"}</td>
                        <td className="px-2 py-1.5">{span.status}</td>
                        <td className="px-2 py-1.5">{formatDuration(span.duration_ms)}</td>
                        <td className="px-2 py-1.5">{spanTokens(span)}</td>
                        <td className="px-2 py-1.5">
                          {span.model ?? "—"}
                          {span.meta && Object.keys(span.meta).length > 0 ? (
                            <details className="mt-1">
                              <summary className="w-fit cursor-pointer text-muted-foreground">meta</summary>
                              <pre className="max-h-40 overflow-auto rounded bg-muted p-2">
                                {jsonText(span.meta)}
                              </pre>
                            </details>
                          ) : null}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : null}
        </>
      )}
    </section>
  )
}
