import { useEffect, useMemo, useState } from "react"
import { Link, useParams } from "react-router-dom"
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { Bot } from "lucide-react"
import type { RunSummary } from "@sod/agent-builder-editor"
import { useAuth } from "@/auth/AuthContext"
import { projectsApi } from "@/api/projectsApi"
import {
  agentBuilderApi,
  type AgentBuilderGraphCard,
  type AgentBuilderTemplate,
} from "@/api/agentBuilderApi"
import { canWrite as canWriteRole } from "@/lib/permissions"
import { describeApiError } from "@/lib/apiError"
import { describeAgentServiceError, normalizeRun } from "@/lib/agentRuns"
import { setAgentBuilderAvailability } from "@/lib/agentBuilderAvailability"
import { AgentWorkspaceTabs } from "@/components/agent-builder/AgentWorkspaceTabs"
import { AgentRunLauncher } from "@/components/agent-builder/AgentRunLauncher"
import { AgentRunHistory } from "@/components/agent-builder/AgentRunHistory"
import { AgentRunMonitor } from "@/components/agent-builder/AgentRunMonitor"
import { AgentBuilderGuide } from "@/components/agent-builder/AgentBuilderGuide"
import { Badge } from "@/components/ui/badge"
import { buttonVariants } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { ErrorState } from "@/components/ErrorState"
import { EmptyState } from "@/components/EmptyState"

/**
 * Рабочее место «Агенты» (волна 2.5, задачи 6.1–6.6):
 * `/projects/:projectId/agents/runs`.
 *
 * Гейты как у конструктора графов: `GET /api/projects/{id}` → доступ к
 * проекту (403/404 — без запросов в BFF/СОД) → `GET /api/agent-builder/meta`
 * (флаг К7; `enabled=false` — заглушка, вкладка «Агенты» в ленте проекта
 * скрывается) → графы, шаблоны, история запусков. 503/504/сеть показываются
 * понятным сообщением с повтором, остальные блоки страницы остаются живыми.
 */
function PageSkeleton({ label }: { label: string }) {
  return (
    <div className="space-y-4" role="status" aria-live="polite">
      <span className="sr-only">{label}</span>
      <Skeleton className="h-8 w-56" />
      <Skeleton className="h-4 w-96 max-w-full" />
      <Skeleton className="h-48 w-full" />
    </div>
  )
}

export function AgentWorkspacePage() {
  const { projectId } = useParams<{ projectId: string }>()
  const queryClient = useQueryClient()
  const { user } = useAuth()
  const allowWrite = canWriteRole(user?.role)
  const userRole = user?.role ?? "OBSERVER"

  const [statusFilter, setStatusFilter] = useState("")
  const [graphFilter, setGraphFilter] = useState("")
  const [selectedRunId, setSelectedRunId] = useState<number | null>(null)
  const [selectedLocal, setSelectedLocal] = useState<RunSummary | null>(null)

  // 1. Доступ к проекту — существующая проверка GIP (чужой проект → 404).
  const projectQuery = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => projectsApi.getById(projectId!),
    enabled: !!projectId,
    retry: false,
  })
  const projectOk = projectQuery.isSuccess

  // 2. Флаг интеграции К7 — только после подтверждённого доступа к проекту.
  const metaQuery = useQuery({
    queryKey: ["agent-builder", "meta"],
    queryFn: () => agentBuilderApi.getMeta(),
    enabled: projectOk,
    retry: false,
  })
  const enabled = metaQuery.isSuccess && metaQuery.data.enabled === true

  // Вкладка «Агенты» в ленте проекта скрывается, когда интеграция выключена.
  useEffect(() => {
    if (!projectId || !metaQuery.isSuccess) return
    setAgentBuilderAvailability(projectId, metaQuery.data.enabled === true)
  }, [projectId, metaQuery.isSuccess, metaQuery.data])

  const graphsQuery = useQuery({
    queryKey: ["agent-builder", "graphs", projectId],
    queryFn: () => agentBuilderApi.listGraphs(projectId!),
    enabled,
    retry: false,
  })
  const templatesQuery = useQuery({
    queryKey: ["agent-builder", "templates", projectId],
    queryFn: () => agentBuilderApi.listTemplates(projectId!),
    enabled,
    retry: false,
  })

  const runParams = useMemo(
    () => ({
      ...(statusFilter ? { status: statusFilter } : {}),
      ...(graphFilter ? { graph: graphFilter } : {}),
    }),
    [statusFilter, graphFilter],
  )
  const runsQuery = useQuery({
    queryKey: ["agent-builder", "runs", projectId, statusFilter, graphFilter],
    queryFn: () => agentBuilderApi.listRuns(projectId!, runParams),
    enabled,
    retry: false,
  })

  const graphs = useMemo<AgentBuilderGraphCard[]>(
    () => graphsQuery.data?.graphs ?? [],
    [graphsQuery.data],
  )
  const templates = useMemo<AgentBuilderTemplate[]>(
    () => templatesQuery.data?.templates ?? [],
    [templatesQuery.data],
  )
  const runs = useMemo<RunSummary[]>(
    () => (runsQuery.data?.runs ?? []).map((raw) => normalizeRun(raw)),
    [runsQuery.data],
  )
  const selectedFromList = useMemo(
    () => runs.find((run) => run.id === selectedRunId) ?? null,
    [runs, selectedRunId],
  )
  const selectedRun =
    selectedFromList ?? (selectedLocal && selectedLocal.id === selectedRunId ? selectedLocal : null)

  function handleStarted(run: RunSummary) {
    setSelectedRunId(run.id)
    setSelectedLocal(run)
    void queryClient.invalidateQueries({ queryKey: ["agent-builder", "runs", projectId] })
  }

  function handleOpen(run: RunSummary) {
    setSelectedRunId(run.id)
    setSelectedLocal(run)
  }

  function handleRunUpdated(run: RunSummary) {
    setSelectedLocal((previous) => (previous && previous.id !== run.id ? previous : run))
  }

  function handleRunTerminal() {
    void queryClient.invalidateQueries({ queryKey: ["agent-builder", "runs", projectId] })
  }

  if (!projectId) {
    return <ErrorState message="Не указан проект" />
  }

  if (projectQuery.isPending) {
    return <PageSkeleton label="Загрузка проекта…" />
  }

  if (projectQuery.isError) {
    const view = describeApiError(projectQuery.error, "Не удалось загрузить проект")
    return (
      <div className="space-y-6">
        <ErrorState
          message={view.title}
          hint={view.hint}
          detail={view.detail}
          onRetry={view.canRetry ? () => void projectQuery.refetch() : undefined}
          action={
            <Link to="/projects" className={buttonVariants({ variant: "outline", size: "sm" })}>
              К реестру проектов
            </Link>
          }
        />
      </div>
    )
  }

  const projectName = projectQuery.data?.name ?? "Проект"

  const header = (
    <div className="space-y-3">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <h1 className="flex items-center gap-2 text-heading">
            <Bot aria-hidden="true" className="size-5 text-muted-foreground" />
            Агенты
          </h1>
          <p className="text-body text-muted-foreground">
            Рабочее место агентов проекта «{projectName}»: запуск графов и шаблонов, история,
            наблюдение, трасса и решения HITL.
          </p>
        </div>
        {!allowWrite ? (
          <Badge variant="secondary" data-testid="agent-builder-readonly">
            Только просмотр
          </Badge>
        ) : null}
      </div>
      <AgentWorkspaceTabs projectId={projectId} active="runs" />
    </div>
  )

  if (metaQuery.isPending) {
    return (
      <div className="space-y-6">
        {header}
        <PageSkeleton label="Проверка доступности сервиса агентов…" />
      </div>
    )
  }

  if (metaQuery.isError) {
    const view = describeAgentServiceError(
      metaQuery.error,
      "Не удалось проверить доступность сервиса агентов",
    )
    return (
      <div className="space-y-6" data-testid="agent-workspace-meta-error">
        {header}
        <ErrorState
          message={view.title}
          hint={view.hint}
          detail={view.detail}
          onRetry={view.canRetry ? () => void metaQuery.refetch() : undefined}
        />
      </div>
    )
  }

  if (!enabled) {
    return (
      <div className="space-y-6" data-testid="agent-workspace-disabled">
        {header}
        <EmptyState
          icon={<Bot />}
          title="Сервис агентов не подключён"
          hint="Интеграция с СОД (К7) выключена или не настроена на сервере GIP. Обратитесь к администратору (SOD_AGENT_BUILDER_ENABLED)."
        />
      </div>
    )
  }

  const graphsError = graphsQuery.isError
    ? describeAgentServiceError(graphsQuery.error, "Не удалось загрузить графы агентов")
    : null
  const templatesError = templatesQuery.isError
    ? describeAgentServiceError(templatesQuery.error, "Не удалось загрузить шаблоны агентов")
    : null

  return (
    <div className="space-y-6" data-testid="agent-workspace">
      {header}

      <AgentBuilderGuide />

      {!allowWrite ? (
        <p
          className="rounded-md border border-border bg-muted px-3 py-2 text-body text-muted-foreground"
          data-testid="agent-workspace-readonly"
        >
          Роль «{userRole}» — только просмотр: запуск агентов, сохранение графов и решения HITL
          недоступны.
        </p>
      ) : null}

      {graphsError ? (
        <div data-testid="agent-graphs-error">
          <ErrorState
            message={graphsError.title}
            hint={graphsError.hint}
            detail={graphsError.detail}
            onRetry={graphsError.canRetry ? () => void graphsQuery.refetch() : undefined}
          />
        </div>
      ) : null}
      {templatesError ? (
        <div data-testid="agent-templates-error">
          <ErrorState
            message={templatesError.title}
            hint={templatesError.hint}
            detail={templatesError.detail}
            onRetry={templatesError.canRetry ? () => void templatesQuery.refetch() : undefined}
          />
        </div>
      ) : null}

      <AgentRunLauncher
        projectId={projectId}
        graphs={graphs}
        templates={templates}
        targetsLoading={graphsQuery.isPending || templatesQuery.isPending}
        canWrite={allowWrite}
        userRole={userRole}
        onStarted={handleStarted}
      />

      <AgentRunHistory
        runs={runs}
        graphs={graphs}
        statusFilter={statusFilter}
        graphFilter={graphFilter}
        onStatusFilterChange={setStatusFilter}
        onGraphFilterChange={setGraphFilter}
        loading={runsQuery.isPending}
        error={runsQuery.error}
        onRetry={() => void runsQuery.refetch()}
        onRefresh={() => void runsQuery.refetch()}
        refreshing={runsQuery.isFetching}
        selectedRunId={selectedRunId}
        onOpen={handleOpen}
      />

      {selectedRunId !== null ? (
        <AgentRunMonitor
          key={selectedRunId}
          projectId={projectId}
          runId={selectedRunId}
          initialRun={selectedRun}
          canWrite={allowWrite}
          userRole={userRole}
          onRunUpdated={handleRunUpdated}
          onTerminal={handleRunTerminal}
        />
      ) : null}
    </div>
  )
}
