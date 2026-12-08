import { Bot, Loader2, Play } from "lucide-react"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  AGENT_ACTION_LABELS,
  AGENT_NAME_LABELS,
  AGENT_RESULT_LABELS,
  RFI_AGENT_ALLOWED_ACTIONS,
  formatLogTimestamp,
  type AgentLogEntry,
  type RfiOverdueProjection,
} from "@/api/rfiAgentApi"
import { RFI_STATE_LABELS, formatIsoDate } from "@/api/rfiApi"
import { useRfiAgentLog, useRfiAgentOverdue, useRunRfiAgent } from "@/hooks/useRfiAgent"

interface RfiAgentPanelProps {
  projectId: string
}

function resultVariant(result: string): "default" | "secondary" | "destructive" | "outline" {
  if (result === "failed") return "destructive"
  if (result === "partial") return "outline"
  if (result === "skipped") return "secondary"
  return "default"
}

function OverdueRow({ rfi }: { rfi: RfiOverdueProjection }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 border rounded-md px-3 py-2">
      <span className="text-sm font-medium">{rfi.title}</span>
      <span className="flex items-center gap-2 text-xs text-muted-foreground">
        <span className="text-red-600 font-medium">
          Срок: {formatIsoDate(rfi.rfi_due_date)}
        </span>
        {rfi.rfi_state && (
          <Badge variant="outline">{RFI_STATE_LABELS[rfi.rfi_state]}</Badge>
        )}
      </span>
    </div>
  )
}

function LogRow({ entry }: { entry: AgentLogEntry }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 border rounded-md px-3 py-2">
      <span className="flex flex-wrap items-center gap-2 text-sm">
        <Badge variant="secondary">
          {AGENT_NAME_LABELS[entry.agent_name] ?? entry.agent_name}
        </Badge>
        <span>{AGENT_ACTION_LABELS[entry.action] ?? entry.action}</span>
        {entry.error && (
          <span className="text-xs text-destructive">{entry.error}</span>
        )}
      </span>
      <span className="flex items-center gap-2 text-xs text-muted-foreground">
        <span>{formatLogTimestamp(entry.created_at)}</span>
        <Badge variant={resultVariant(entry.result)}>
          {AGENT_RESULT_LABELS[entry.result] ?? entry.result}
        </Badge>
      </span>
    </div>
  )
}

export function RfiAgentPanel({ projectId }: RfiAgentPanelProps) {
  const {
    data: overdue,
    isLoading: overdueLoading,
    isError: overdueError,
  } = useRfiAgentOverdue(projectId)
  const {
    data: logEntries,
    isLoading: logLoading,
    isError: logError,
  } = useRfiAgentLog(projectId)
  const runMutation = useRunRfiAgent(projectId)

  const allowed = Object.values(RFI_AGENT_ALLOWED_ACTIONS)
  const lastRun = runMutation.data

  return (
    <div className="border rounded-lg p-4 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-lg font-semibold flex items-center gap-2">
            <Bot className="h-5 w-5" /> Агент RFI
          </h3>
          <p className="text-xs text-muted-foreground">
            Автономия агента: {allowed.join(", ")}. Запуск — только вручную
            (планировщика нет).
          </p>
        </div>
        <Button
          onClick={() => runMutation.mutate()}
          disabled={runMutation.isPending || !projectId}
        >
          {runMutation.isPending ? (
            <Loader2 className="h-4 w-4 mr-2 animate-spin" />
          ) : (
            <Play className="h-4 w-4 mr-2" />
          )}
          Запустить агент
        </Button>
      </div>

      {runMutation.isError && (
        <Alert variant="destructive">
          <AlertDescription>
            Не удалось запустить агент: {(runMutation.error as Error).message}
          </AlertDescription>
        </Alert>
      )}

      {lastRun && (
        <div className="text-sm text-muted-foreground">
          Проверено просроченных: {lastRun.checked}, эскалировано:{" "}
          {lastRun.escalated.length}, ошибок: {lastRun.failed.length}
        </div>
      )}

      {overdueError && (
        <Alert variant="destructive">
          <AlertDescription>Ошибка загрузки просрочки</AlertDescription>
        </Alert>
      )}

      <div className="space-y-2">
        <h4 className="text-sm font-semibold">
          Просроченные RFI{" "}
          <span className="text-muted-foreground">
            ({overdue?.length ?? 0})
          </span>
        </h4>
        {overdueLoading ? (
          <div className="text-sm text-muted-foreground">Загрузка...</div>
        ) : !overdue || overdue.length === 0 ? (
          <div className="text-sm text-muted-foreground">Просрочки нет</div>
        ) : (
          <div className="space-y-2">
            {overdue.map((rfi) => (
              <OverdueRow key={rfi.id} rfi={rfi} />
            ))}
          </div>
        )}
      </div>

      <div className="space-y-2">
        <h4 className="text-sm font-semibold">Журнал агента</h4>
        {logError && (
          <Alert variant="destructive">
            <AlertDescription>Ошибка загрузки журнала</AlertDescription>
          </Alert>
        )}
        {logLoading ? (
          <div className="text-sm text-muted-foreground">Загрузка...</div>
        ) : !logEntries || logEntries.length === 0 ? (
          <div className="text-sm text-muted-foreground">Записей нет</div>
        ) : (
          <div className="space-y-2">
            {logEntries.map((entry) => (
              <LogRow key={entry.id} entry={entry} />
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
