import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import type {
  HumanResumePayload,
  RunEvent,
  RunSummary,
} from "@sod/agent-builder-editor"
import { agentBuilderApi } from "@/api/agentBuilderApi"
import { RUN_POLL_INTERVAL_MS, useAgentRunEvents } from "@/hooks/useAgentRuns"
import {
  activeNodeIdFromEvents,
  asRecord,
  conflictReason,
  describeAgentServiceError,
  describeRunEvent,
  formatNumber,
  humanRequestFromEvents,
  isTerminalRunStatus,
  lastNodeIdFromEvents,
  normalizeRun,
  runStatusLabel,
  type AgentServiceErrorView,
  type HumanRequest,
} from "@/lib/agentRuns"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { ErrorState } from "@/components/ErrorState"
import { AgentHitlForm } from "./AgentHitlForm"
import { AgentRunTrace } from "./AgentRunTrace"

/**
 * Наблюдение за выбранным запуском (волна 2.5, задачи 6.2/6.4): статус,
 * активный шаг, токены, итог/ошибка, лента событий (опрос `after_seq` через
 * TanStack Query), форма HITL при `paused_human`, отмена, трасса/replay.
 *
 * 409 на resume (`human_timeout` / `run_not_paused` / `run_terminal`): показываем
 * сообщение и актуальный статус из `GET .../runs/{id}`, повторный запуск не
 * выполняется. На время мутаций кнопки блокируются (плюс ref-замок от
 * двойной отправки в одном тике).
 */
export interface AgentRunMonitorProps {
  projectId: string
  runId: number
  initialRun: RunSummary | null
  canWrite: boolean
  userRole: string
  pollIntervalMs?: number
  onRunUpdated?: (run: RunSummary) => void
  onTerminal?: (runId: number) => void
}

const EMPTY_HUMAN_REQUEST: HumanRequest = {
  nodeId: null,
  message: "",
  options: [],
  data: null,
  seq: null,
}

interface TokenTotals {
  tokensIn: number | null
  tokensOut: number | null
  tokensTotal: number | null
}

function tokenTotalsFromEvents(events: readonly RunEvent[]): TokenTotals {
  let totals: TokenTotals = { tokensIn: null, tokensOut: null, tokensTotal: null }
  for (const event of events) {
    if (event.type !== "token.usage" && event.type !== "run.finished") continue
    const described = describeRunEvent(event)
    if (
      described.tokensIn === null &&
      described.tokensOut === null &&
      described.tokensTotal === null
    ) {
      continue
    }
    totals = {
      tokensIn: described.tokensIn,
      tokensOut: described.tokensOut,
      tokensTotal: described.tokensTotal,
    }
  }
  return totals
}

/** Итог запуска: output из run или из события run.finished. */
function runOutputFrom(events: readonly RunEvent[], run: RunSummary | null): unknown {
  const fromRun = run?.output
  if (fromRun && typeof fromRun === "object" && Object.keys(fromRun).length > 0) return fromRun
  for (let index = events.length - 1; index >= 0; index -= 1) {
    const event = events[index]
    if (event.type !== "run.finished") continue
    const payload = asRecord(event.payload)
    const output = payload.output ?? payload.result
    if (output !== null && output !== undefined) return output
    break
  }
  return null
}

function runErrorFrom(
  events: readonly RunEvent[],
  run: RunSummary | null,
): { code: string | null; message: string | null } {
  if (run?.error_code || run?.error_message) {
    return { code: run.error_code ?? null, message: run.error_message ?? null }
  }
  for (let index = events.length - 1; index >= 0; index -= 1) {
    const described = describeRunEvent(events[index])
    if (described.errorCode || described.errorMessage) {
      return { code: described.errorCode, message: described.errorMessage }
    }
  }
  return { code: null, message: null }
}

export function AgentRunMonitor({
  projectId,
  runId,
  initialRun,
  canWrite,
  pollIntervalMs = RUN_POLL_INTERVAL_MS,
  onRunUpdated,
  onTerminal,
}: AgentRunMonitorProps) {
  const queryClient = useQueryClient()
  const initialStatus = initialRun?.status ?? null
  const poll = useAgentRunEvents(projectId, runId, { pollIntervalMs, initialStatus })

  const [overrideRun, setOverrideRun] = useState<RunSummary | null>(null)
  const [optimisticStatus, setOptimisticStatus] = useState<string | null>(null)
  const [resumeError, setResumeError] = useState<string | null>(null)
  const [actionError, setActionError] = useState<AgentServiceErrorView | null>(null)
  const resumeInFlightRef = useRef(false)
  const cancelInFlightRef = useRef(false)
  const notifiedTerminalRef = useRef(false)

  // Оптимистичная подпись (например, «running» после resume) действует, пока
  // события не подтвердили этот статус или терминальный исход.
  const optimisticActive =
    optimisticStatus !== null && poll.status !== optimisticStatus && !poll.isTerminal
  const status: string | null =
    (optimisticActive ? optimisticStatus : null) ?? overrideRun?.status ?? poll.status ?? initialStatus
  const terminal = poll.isTerminal || isTerminalRunStatus(status)

  // Актуальные детали запуска (итог/токены/ошибка) — после терминального статуса.
  const runQuery = useQuery({
    queryKey: ["agent-builder", "run", projectId, runId],
    queryFn: ({ signal }) => agentBuilderApi.getRun(projectId, runId, signal),
    enabled: terminal,
    retry: false,
    refetchOnWindowFocus: false,
  })
  const detailRun = useMemo(
    () => (runQuery.data ? normalizeRun(runQuery.data.run) : null),
    [runQuery.data],
  )
  const run: RunSummary | null = overrideRun ?? detailRun ?? initialRun

  useEffect(() => {
    if (!terminal || notifiedTerminalRef.current) return
    notifiedTerminalRef.current = true
    onTerminal?.(runId)
    void queryClient.invalidateQueries({ queryKey: ["agent-builder", "runs", projectId] })
  }, [terminal, runId, onTerminal, queryClient, projectId])

  const refreshActualRun = useCallback(async () => {
    try {
      const res = await queryClient.fetchQuery({
        queryKey: ["agent-builder", "run", projectId, runId],
        queryFn: () => agentBuilderApi.getRun(projectId, runId),
        staleTime: 0,
      })
      const actual = normalizeRun(res.run)
      setOverrideRun(actual)
      setOptimisticStatus(null)
      onRunUpdated?.(actual)
      if (isTerminalRunStatus(actual.status)) {
        void queryClient.invalidateQueries({ queryKey: ["agent-builder", "runs", projectId] })
      }
    } catch {
      // Не удалось уточнить статус — сообщение о конфликте уже показано,
      // пользователь может повторить запрос кнопкой «Обновить» в истории.
    }
  }, [queryClient, projectId, runId, onRunUpdated])

  const resumeMutation = useMutation({
    mutationFn: (payload: HumanResumePayload) => {
      const data =
        typeof payload.data === "object" &&
        payload.data !== null &&
        !Array.isArray(payload.data)
          ? (payload.data as Record<string, unknown>)
          : null
      return agentBuilderApi.resumeRun(projectId, runId, {
        decision: payload.decision,
        data,
        comment: typeof payload.comment === "string" ? payload.comment : null,
      })
    },
    onSuccess: (res) => {
      const updated = normalizeRun(res.run)
      setResumeError(null)
      setActionError(null)
      setOverrideRun(null)
      setOptimisticStatus(updated.status || "running")
      onRunUpdated?.(updated)
      void queryClient.invalidateQueries({ queryKey: ["agent-builder", "runs", projectId] })
      poll.refetch()
    },
    onError: (error) => {
      const view = describeAgentServiceError(error, "Не удалось отправить решение")
      const reason = conflictReason(error)
      if (view.status === 409 || reason === "human_timeout") {
        const message =
          reason === "human_timeout"
            ? "Время ожидания решения истекло — пауза уже завершена. Запуск не перезапускался; показан актуальный статус."
            : "Пауза уже завершена или запуск изменил состояние. Повторный запуск не выполнялся; показан актуальный статус."
        setResumeError(message)
        void refreshActualRun()
        poll.refetch()
        return
      }
      setResumeError(view.hint ? `${view.title}: ${view.hint}` : view.title)
    },
  })

  const cancelMutation = useMutation({
    mutationFn: () => agentBuilderApi.cancelRun(projectId, runId),
    onSuccess: (res) => {
      const updated = normalizeRun(res.run)
      setActionError(null)
      setOverrideRun(null)
      setOptimisticStatus(updated.status || "cancelled")
      onRunUpdated?.(updated)
      void queryClient.invalidateQueries({ queryKey: ["agent-builder", "runs", projectId] })
      poll.refetch()
    },
    onError: (error) => {
      const view = describeAgentServiceError(error, "Не удалось отменить запуск")
      setActionError(view)
      if (view.status === 409) void refreshActualRun()
    },
  })

  function handleResume(payload: HumanResumePayload) {
    if (!canWrite || resumeInFlightRef.current || resumeMutation.isPending) return
    resumeInFlightRef.current = true
    setResumeError(null)
    resumeMutation.mutate(payload, {
      onSettled: () => {
        resumeInFlightRef.current = false
      },
    })
  }

  function handleCancel() {
    if (!canWrite || cancelInFlightRef.current || cancelMutation.isPending) return
    cancelInFlightRef.current = true
    setActionError(null)
    cancelMutation.mutate(undefined, {
      onSettled: () => {
        cancelInFlightRef.current = false
      },
    })
  }

  const humanRequest = useMemo(() => humanRequestFromEvents(poll.events), [poll.events])
  const usage = useMemo(() => tokenTotalsFromEvents(poll.events), [poll.events])
  const tokensIn = usage.tokensIn ?? run?.tokens_in ?? null
  const tokensOut = usage.tokensOut ?? run?.tokens_out ?? null
  const tokensTotal =
    usage.tokensTotal ?? (tokensIn !== null || tokensOut !== null ? (tokensIn ?? 0) + (tokensOut ?? 0) : null)
  const activeNode = activeNodeIdFromEvents(poll.events)
  const lastNode = lastNodeIdFromEvents(poll.events)
  const activeStep =
    status === "paused_human"
      ? (humanRequest?.nodeId ?? activeNode ?? lastNode)
      : terminal
        ? null
        : (activeNode ?? lastNode)
  const output = runOutputFrom(poll.events, overrideRun ?? detailRun)
  const runError = runErrorFrom(poll.events, overrideRun ?? detailRun)
  const pollErrorView = poll.isError
    ? describeAgentServiceError(poll.error, "Не удалось получить события запуска")
    : null
  const showHitl = status === "paused_human" && !terminal

  return (
    <section
      className="space-y-4 rounded-lg border border-border bg-card p-4"
      aria-labelledby="agent-run-monitor-title"
      data-testid="agent-run-monitor"
      data-run-id={runId}
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <h2 id="agent-run-monitor-title" className="text-subhead">
            Наблюдение за запуском <span className="font-mono">#{runId}</span>
          </h2>
          <p className="text-caption text-muted-foreground" data-testid="agent-poll-state">
            {terminal
              ? "Опрос остановлен: запуск в терминальном статусе."
              : poll.isFetching
                ? "Опрос событий…"
                : "Опрос событий с курсором after_seq."}
          </p>
        </div>
        {canWrite && !terminal ? (
          <Button
            type="button"
            size="sm"
            variant="outline"
            data-testid="agent-cancel-run"
            disabled={cancelMutation.isPending}
            onClick={handleCancel}
          >
            {cancelMutation.isPending ? "Отмена…" : "Отменить запуск"}
          </Button>
        ) : null}
      </div>

      <dl className="grid gap-x-4 gap-y-2 text-body sm:grid-cols-[max-content_1fr]">
        <dt className="text-muted-foreground">Статус</dt>
        <dd>
          <Badge variant="outline" data-testid="agent-run-status" data-status={status ?? ""}>
            {runStatusLabel(status)}
          </Badge>
        </dd>
        <dt className="text-muted-foreground">Активный шаг</dt>
        <dd data-testid="agent-run-active-step">{activeStep ?? "—"}</dd>
        <dt className="text-muted-foreground">Токены</dt>
        <dd data-testid="agent-run-tokens" className="tabular-nums">
          вход {formatNumber(tokensIn)} · выход {formatNumber(tokensOut)} · всего{" "}
          {formatNumber(tokensTotal)}
        </dd>
        {runError.code || runError.message ? (
          <>
            <dt className="text-muted-foreground">Ошибка запуска</dt>
            <dd data-testid="agent-run-error" className="break-words text-destructive">
              {[runError.code, runError.message].filter(Boolean).join(": ")}
            </dd>
          </>
        ) : null}
      </dl>

      {resumeError ? (
        <p
          className="rounded-md border border-status-attention bg-status-attention-subtle px-3 py-2 text-body text-status-attention-on"
          role="alert"
          data-testid="agent-resume-error"
        >
          {resumeError}
        </p>
      ) : null}

      {actionError ? (
        <div data-testid="agent-action-error">
          <ErrorState message={actionError.title} hint={actionError.hint} detail={actionError.detail} />
        </div>
      ) : null}

      {pollErrorView ? (
        <div data-testid="agent-poll-error">
          <ErrorState
            message={pollErrorView.title}
            hint={`${pollErrorView.hint ?? ""} Опрос остановлен; «Повторить» продолжит с seq ${poll.lastSeq}.`.trim()}
            detail={pollErrorView.detail}
            onRetry={poll.refetch}
          />
        </div>
      ) : null}

      {runQuery.isError && !pollErrorView ? (
        <div data-testid="agent-run-detail-error">
          <ErrorState
            message="Не удалось получить детали запуска"
            hint="Статус показан по последним полученным событиям."
            onRetry={() => void runQuery.refetch()}
          />
        </div>
      ) : null}

      {showHitl ? (
        <AgentHitlForm
          key={`hitl-${runId}-${humanRequest?.seq ?? "none"}`}
          request={humanRequest ?? EMPTY_HUMAN_REQUEST}
          canWrite={canWrite}
          resuming={resumeMutation.isPending}
          error={null}
          onSubmit={handleResume}
        />
      ) : null}

      {terminal ? (
        <div
          className="space-y-2 rounded-md border border-border bg-muted px-3 py-2"
          data-testid="agent-run-final"
        >
          <p className="text-body">
            Запуск завершён:{" "}
            <strong data-testid="agent-run-final-status">{runStatusLabel(run?.status ?? status)}</strong>
          </p>
          {output !== null && output !== undefined ? (
            <div className="space-y-1">
              <p className="text-caption text-muted-foreground">Итог запуска</p>
              <pre
                className="max-h-64 overflow-auto rounded bg-background p-2 text-caption"
                data-testid="agent-run-output"
              >
                {JSON.stringify(output, null, 2)}
              </pre>
            </div>
          ) : null}
        </div>
      ) : null}

      {poll.events.length > 0 ? (
        <div className="space-y-1">
          <h3 className="text-body font-medium">События запуска ({poll.events.length})</h3>
          <ol
            className="max-h-64 space-y-1 overflow-auto rounded-md border border-border p-2 text-caption"
            data-testid="agent-run-events"
          >
            {poll.events.map((event) => {
              const described = describeRunEvent(event)
              return (
                <li key={event.seq} data-testid={`agent-run-event-${event.seq}`}>
                  <span className="font-mono text-muted-foreground">#{event.seq}</span>{" "}
                  {described.label}
                  {described.nodeId ? (
                    <span className="text-muted-foreground"> · {described.nodeId}</span>
                  ) : null}
                  {described.status ? (
                    <span className="text-muted-foreground"> · {described.status}</span>
                  ) : null}
                  {described.errorCode ? (
                    <span className="text-destructive"> · {described.errorCode}</span>
                  ) : null}
                </li>
              )
            })}
          </ol>
        </div>
      ) : null}

      <AgentRunTrace projectId={projectId} runId={runId} />
    </section>
  )
}
