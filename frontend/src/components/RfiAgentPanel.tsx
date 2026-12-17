import type { ReactNode } from "react"
import {
  Bot,
  CircleCheck,
  CircleDashed,
  CircleMinus,
  CircleX,
  Loader2,
  MessageSquare,
  Play,
  Send,
  TriangleAlert,
} from "lucide-react"
import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import { Skeleton } from "@/components/ui/skeleton"
import { ErrorState } from "@/components/ErrorState"
import { StatusBadge, type StatusTone } from "@/components/StatusBadge"
import { useToast } from "@/components/ToastHost"
import {
  AGENT_ACTION_LABELS,
  AGENT_NAME_LABELS,
  AGENT_RESULT_LABELS,
  RFI_AGENT_ALLOWED_ACTIONS,
  formatLogTimestamp,
  type AgentLogEntry,
  type RfiOverdueProjection,
} from "@/api/rfiAgentApi"
import {
  RFI_STATE_LABELS,
  formatIsoDate,
  type RfiState,
} from "@/api/rfiApi"
import { useRfiAgentLog, useRfiAgentOverdue, useRunRfiAgent } from "@/hooks/useRfiAgent"
import { toApiError } from "@/lib/apiError"
import { RFI_STATE_TONE } from "@/lib/statusTones"

interface RfiAgentPanelProps {
  projectId: string
  /** Ролевой гейт: ручной запуск агента — не OBSERVER (ТЗ §6.6, §8.6). */
  canRun?: boolean
}

const RFI_STATE_ICONS: Record<RfiState, ReactNode> = {
  open: <CircleDashed />,
  sent: <Send />,
  answered: <MessageSquare />,
  registered: <CircleCheck />,
  closed: <CircleX />,
  escalated: <TriangleAlert />,
}

const RESULT_TONES: Record<string, StatusTone> = {
  success: "done",
  partial: "review",
  failed: "attention",
  skipped: "closed",
}

const RESULT_ICONS: Record<string, ReactNode> = {
  success: <CircleCheck />,
  partial: <CircleDashed />,
  failed: <TriangleAlert />,
  skipped: <CircleMinus />,
}

function errorDetail(error: unknown): string | undefined {
  const apiErr = toApiError(error)
  return [apiErr.status ? `Код ${apiErr.status}` : null, apiErr.detail]
    .filter(Boolean)
    .join(": ") || undefined
}

function errorMessage(error: unknown): string {
  const apiErr = toApiError(error)
  return apiErr.detail ?? "Повторите попытку позже"
}

function RowsSkeleton({ rows = 3 }: { rows?: number }) {
  return (
    <div
      role="status"
      aria-busy="true"
      aria-label="Загрузка данных"
      className="space-y-2"
    >
      <span className="sr-only">Загрузка данных…</span>
      {Array.from({ length: rows }, (_, index) => (
        <Skeleton key={index} className="h-9 w-full" />
      ))}
    </div>
  )
}

function OverdueRow({ rfi }: { rfi: RfiOverdueProjection }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-line px-3 py-2">
      <span className="text-sm font-medium">{rfi.title}</span>
      <span className="flex flex-wrap items-center gap-2 text-caption text-muted-foreground">
        <span className="inline-flex items-center gap-1 font-medium text-status-attention-on">
          <TriangleAlert
            aria-hidden="true"
            className="size-3.5 text-status-attention"
          />
          Срок: {formatIsoDate(rfi.rfi_due_date)} — просрочен
        </span>
        {rfi.rfi_state ? (
          <StatusBadge
            tone={RFI_STATE_TONE[rfi.rfi_state] ?? "wait"}
            icon={RFI_STATE_ICONS[rfi.rfi_state] ?? <CircleDashed />}
            label={RFI_STATE_LABELS[rfi.rfi_state] ?? rfi.rfi_state}
          />
        ) : null}
      </span>
    </div>
  )
}

function LogRow({ entry }: { entry: AgentLogEntry }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-line px-3 py-2">
      <span className="flex flex-wrap items-center gap-2 text-sm">
        <Badge variant="secondary">
          {AGENT_NAME_LABELS[entry.agent_name] ?? entry.agent_name}
        </Badge>
        <span>{AGENT_ACTION_LABELS[entry.action] ?? entry.action}</span>
        {entry.error ? (
          <span className="text-caption text-destructive">{entry.error}</span>
        ) : null}
      </span>
      <span className="flex flex-wrap items-center gap-2 text-caption text-muted-foreground">
        <span>{formatLogTimestamp(entry.created_at)}</span>
        <StatusBadge
          tone={RESULT_TONES[entry.result] ?? "closed"}
          icon={RESULT_ICONS[entry.result] ?? <CircleMinus />}
          label={AGENT_RESULT_LABELS[entry.result] ?? entry.result}
        />
      </span>
    </div>
  )
}

export function RfiAgentPanel({ projectId, canRun = true }: RfiAgentPanelProps) {
  const {
    data: overdue,
    isPending: overduePending,
    isError: overdueError,
    error: overdueErrorObj,
    refetch: refetchOverdue,
  } = useRfiAgentOverdue(projectId)
  const {
    data: logEntries,
    isPending: logPending,
    isError: logError,
    error: logErrorObj,
    refetch: refetchLog,
  } = useRfiAgentLog(projectId)
  const runMutation = useRunRfiAgent(projectId)
  const toast = useToast()

  const allowed = Object.values(RFI_AGENT_ALLOWED_ACTIONS)
  const lastRun = runMutation.data

  const handleRun = async () => {
    if (runMutation.isPending) return
    try {
      const result = await runMutation.mutateAsync()
      toast.success(
        "Агент RFI запущен",
        `Проверено просроченных: ${result.checked}, эскалировано: ${result.escalated.length}, ошибок: ${result.failed.length}`,
      )
    } catch (err) {
      toast.error("Не удалось запустить агент", errorMessage(err))
    }
  }

  return (
    <section
      aria-label="Агент RFI"
      className="space-y-4 rounded-lg border border-line bg-card p-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="flex items-center gap-2 text-heading">
            <Bot aria-hidden="true" className="size-5" /> Агент RFI
          </h2>
          <p className="text-caption text-muted-foreground">
            Автономия агента: {allowed.join(", ")}.{" "}
            {canRun
              ? "Запуск — только вручную (планировщика нет)."
              : "Запуск доступен ГИП, руководителю группы, руководителю организации и администратору."}
          </p>
        </div>
        {canRun ? (
          <Button
            onClick={() => {
              void handleRun()
            }}
            disabled={runMutation.isPending || !projectId}
          >
            {runMutation.isPending ? (
              <Loader2 aria-hidden="true" className="animate-spin" />
            ) : (
              <Play aria-hidden="true" />
            )}
            {runMutation.isPending ? "Запуск…" : "Запустить агент"}
          </Button>
        ) : null}
      </div>

      {lastRun ? (
        <div className="text-sm text-muted-foreground">
          Проверено просроченных: {lastRun.checked}, эскалировано:{" "}
          {lastRun.escalated.length}, ошибок: {lastRun.failed.length}
        </div>
      ) : null}

      <div className="space-y-2">
        <h3 className="text-sm font-semibold">
          Просроченные RFI{" "}
          <span className="text-muted-foreground">
            ({overdue?.length ?? 0})
          </span>
        </h3>
        {overduePending ? (
          <RowsSkeleton />
        ) : overdueError ? (
          <ErrorState
            message="Не удалось загрузить просроченные RFI"
            detail={errorDetail(overdueErrorObj)}
            onRetry={() => {
              void refetchOverdue()
            }}
          />
        ) : !overdue || overdue.length === 0 ? (
          <p className="text-sm text-muted-foreground">Просрочки нет</p>
        ) : (
          <div className="space-y-2">
            {overdue.map((rfi) => (
              <OverdueRow key={rfi.id} rfi={rfi} />
            ))}
          </div>
        )}
      </div>

      <div className="space-y-2">
        <h3 className="text-sm font-semibold">Журнал агента</h3>
        {logPending ? (
          <RowsSkeleton />
        ) : logError ? (
          <ErrorState
            message="Не удалось загрузить журнал агента"
            detail={errorDetail(logErrorObj)}
            onRetry={() => {
              void refetchLog()
            }}
          />
        ) : !logEntries || logEntries.length === 0 ? (
          <p className="text-sm text-muted-foreground">Записей нет</p>
        ) : (
          <div className="space-y-2">
            {logEntries.map((entry) => (
              <LogRow key={entry.id} entry={entry} />
            ))}
          </div>
        )}
      </div>
    </section>
  )
}
