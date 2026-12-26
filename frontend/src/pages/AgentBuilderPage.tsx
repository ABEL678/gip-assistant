import { useEffect, useMemo } from "react"
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { Bot, Plus } from "lucide-react"
import type { GraphJson, GraphMode } from "@sod/agent-builder-editor"
import { useAuth } from "@/auth/AuthContext"
import { projectsApi } from "@/api/projectsApi"
import {
  agentBuilderApi,
  type AgentBuilderGraphCard,
  type AgentBuilderTemplate,
} from "@/api/agentBuilderApi"
import { canWrite } from "@/lib/permissions"
import { describeApiError } from "@/lib/apiError"
import { agentBuilderRoute } from "@/lib/agentBuilderAdapter"
import { setAgentBuilderAvailability } from "@/lib/agentBuilderAvailability"
import { groupAgentTemplates, templateSourceLabel } from "@/lib/agentTemplates"
import { AgentBuilderHost } from "@/components/agent-builder/AgentBuilderHost"
import { AgentWorkspaceTabs } from "@/components/agent-builder/AgentWorkspaceTabs"
import { Badge } from "@/components/ui/badge"
import { Button, buttonVariants } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Skeleton } from "@/components/ui/skeleton"
import { ErrorState } from "@/components/ErrorState"
import { EmptyState } from "@/components/EmptyState"

/**
 * Вкладка «Агенты» проекта (волна 2.4B, задачи 5.5–5.6):
 * `/projects/:projectId/agents[?graph=<id>]`.
 *
 * Защита — `ProtectedRoute` (маршрут в App.tsx) + доступ к проекту
 * существующим `GET /api/projects/{id}`: пока проект не подтверждён, запросы
 * в BFF/СОД не уходят (enabled=false). Дальше:
 *   meta (флаг К7) → graphs + templates (BFF) → detail выбранного графа →
 *   `<AgentBuilderHost>` с ядром `@sod/agent-builder-editor`.
 *
 * Без графов показываются встроенные шаблоны СОД (`GET .../templates`): кнопка
 * «Создать граф» шлёт `POST .../graphs` и открывает созданный граф
 * (`?graph=<id>`). Роли без права записи (OBSERVER) видят только чтение:
 * кнопки создания скрыты/дизейблед, редактор получает `canWrite=false`.
 */
const GRAPH_MODES: readonly GraphMode[] = ["workflow", "agent", "multi-agent"]

function toGraphMode(mode: unknown): GraphMode {
  return GRAPH_MODES.includes(mode as GraphMode) ? (mode as GraphMode) : "workflow"
}

function PageSkeleton({ label }: { label: string }) {
  return (
    <div className="space-y-4" role="status" aria-live="polite">
      <span className="sr-only">{label}</span>
      <Skeleton className="h-8 w-56" />
      <Skeleton className="h-4 w-96 max-w-full" />
      <Skeleton className="h-64 w-full" />
    </div>
  )
}

export function AgentBuilderPage() {
  const { projectId } = useParams<{ projectId: string }>()
  const [searchParams] = useSearchParams()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { user } = useAuth()
  const allowWrite = canWrite(user?.role)
  const userRole = user?.role ?? "OBSERVER"
  const requestedGraph = searchParams.get("graph")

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

  // Флаг К7 опубликован для ленты разделов проекта: выключенная интеграция
  // скрывает вкладку «Агенты» (волна 2.5, 6.5).
  useEffect(() => {
    if (!projectId || !metaQuery.isSuccess) return
    setAgentBuilderAvailability(projectId, metaQuery.data.enabled === true)
  }, [projectId, metaQuery.isSuccess, metaQuery.data])

  const graphsQuery = useQuery({
    queryKey: ["agent-builder", "graphs", projectId],
    queryFn: () => agentBuilderApi.listGraphs(projectId!),
    enabled,
  })

  const templatesQuery = useQuery({
    queryKey: ["agent-builder", "templates", projectId],
    queryFn: () => agentBuilderApi.listTemplates(projectId!),
    enabled,
  })

  const graphs = useMemo(
    () => graphsQuery.data?.graphs ?? [],
    [graphsQuery.data],
  )

  const selectedGraph: AgentBuilderGraphCard | null = useMemo(() => {
    if (graphs.length === 0) return null
    if (requestedGraph) {
      const found = graphs.find((graph) => String(graph.id) === requestedGraph)
      if (found) return found
    }
    return graphs[0]
  }, [graphs, requestedGraph])
  const selectedGraphId = selectedGraph ? selectedGraph.id : null

  const detailQuery = useQuery({
    queryKey: ["agent-builder", "graph", projectId, selectedGraphId],
    queryFn: () => agentBuilderApi.getGraph(projectId!, selectedGraphId!),
    enabled: enabled && selectedGraphId !== null,
    retry: false,
  })

  const createFromTemplate = useMutation({
    mutationFn: (template: AgentBuilderTemplate) =>
      agentBuilderApi.createGraph(projectId!, {
        name: template.name,
        description: template.description ?? null,
        mode: template.mode ?? null,
        graph: template.graph_json,
      }),
    onSuccess: async (created) => {
      await queryClient.invalidateQueries({
        queryKey: ["agent-builder", "graphs", projectId],
      })
      const newId = created.graph ? created.graph.id : undefined
      if (typeof newId === "number") {
        navigate(agentBuilderRoute(projectId!, newId))
      }
    },
  })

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
            Визуальный конструктор ИИ-агентов СОД для проекта «{projectName}».
          </p>
        </div>
        {!allowWrite ? (
          <Badge variant="secondary" data-testid="agent-builder-readonly">
            Только просмотр
          </Badge>
        ) : null}
      </div>
      <AgentWorkspaceTabs projectId={projectId} active="editor" />
    </div>
  )

  if (metaQuery.isPending) {
    return (
      <div className="space-y-6">
        {header}
        <PageSkeleton label="Проверка доступности конструктора агентов…" />
      </div>
    )
  }

  if (metaQuery.isError) {
    const view = describeApiError(metaQuery.error, "Не удалось проверить доступность конструктора агентов")
    return (
      <div className="space-y-6">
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
      <div className="space-y-6">
        {header}
        <EmptyState
          icon={<Bot />}
          title="Конструктор агентов не подключён"
          hint="Интеграция с СОД (К7) выключена или не настроена на сервере GIP. Обратитесь к администратору (SOD_AGENT_BUILDER_ENABLED)."
        />
      </div>
    )
  }

  if (graphsQuery.isPending) {
    return (
      <div className="space-y-6">
        {header}
        <PageSkeleton label="Загрузка графов агентов…" />
      </div>
    )
  }

  if (graphsQuery.isError) {
    const view = describeApiError(graphsQuery.error, "Не удалось загрузить графы агентов")
    return (
      <div className="space-y-6">
        {header}
        <ErrorState
          message={view.title}
          hint={view.hint}
          detail={view.detail}
          onRetry={view.canRetry ? () => void graphsQuery.refetch() : undefined}
        />
      </div>
    )
  }

  // Нет графов: выбор встроенного шаблона СОД (BFF .../templates) → POST .../graphs.
  if (!selectedGraph) {
    const templates = templatesQuery.data?.templates ?? []
    // 3 builtin + 24 institute (или только 3 builtin в старом ответе К7):
    // группируем по источнику, порядок карточек внутри групп — как в ответе.
    const templateSections = groupAgentTemplates(templates)
    return (
      <div className="space-y-6">
        {header}
        {!allowWrite ? (
          <p className="rounded-md border border-border bg-muted px-3 py-2 text-body text-muted-foreground">
            Роль «{userRole}» — только чтение: создавать и сохранять графы нельзя.
          </p>
        ) : null}
        {templatesQuery.isPending ? (
          <PageSkeleton label="Загрузка шаблонов агентов…" />
        ) : templatesQuery.isError ? (
          <ErrorState
            message="Не удалось загрузить шаблоны агентов"
            detail={describeApiError(templatesQuery.error, "Не удалось загрузить шаблоны агентов").detail}
            onRetry={() => void templatesQuery.refetch()}
          />
        ) : templates.length === 0 ? (
          <EmptyState
            icon={<Bot />}
            title="Графов пока нет"
            hint="В СОД нет сохранённых графов и встроенных шаблонов. Создайте граф в конструкторе СОД, затем обновите страницу."
          />
        ) : (
          <section className="space-y-3" aria-labelledby="agent-templates-title">
            <div className="space-y-1">
              <h2 id="agent-templates-title" className="text-subhead">
                Создать граф из шаблона СОД
              </h2>
              <p className="text-body text-muted-foreground">
                Шаблон станет новым графом компании; после создания откроется редактор.{" "}
                Доступно шаблонов:{" "}
                <span data-testid="agent-template-count">{templates.length}</span>.
              </p>
            </div>
            {createFromTemplate.isError ? (
              <ErrorState
                message="Не удалось создать граф из шаблона"
                detail={describeApiError(createFromTemplate.error, "Не удалось создать граф из шаблона").detail}
              />
            ) : null}
            <div className="space-y-5">
              {templateSections.map((section) => (
                <div
                  key={section.origin}
                  className="space-y-2"
                  data-testid={`agent-template-group-${section.origin}`}
                >
                  <h3 className="text-body font-medium">
                    {section.title}{" "}
                    <span className="text-muted-foreground">({section.templates.length})</span>
                  </h3>
                  <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
                    {section.templates.map((template) => (
                      <Card
                        key={template.id}
                        data-testid={`agent-template-${template.id}`}
                        data-origin={section.origin}
                      >
                        <CardHeader>
                          <CardTitle className="text-base">{template.name}</CardTitle>
                          {template.description ? (
                            <CardDescription>{template.description}</CardDescription>
                          ) : null}
                        </CardHeader>
                        <CardContent className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <Badge
                              variant="secondary"
                              data-testid={`agent-template-source-${template.id}`}
                            >
                              {templateSourceLabel(template)}
                            </Badge>
                            <Badge variant="outline">{template.mode ?? "workflow"}</Badge>
                            {section.origin === "institute" && template.metadata?.position_code ? (
                              <span className="text-caption text-muted-foreground">
                                {template.metadata.position_code}
                              </span>
                            ) : null}
                          </div>
                          {allowWrite ? (
                            <Button
                              type="button"
                              size="sm"
                              disabled={createFromTemplate.isPending}
                              onClick={() => createFromTemplate.mutate(template)}
                            >
                              <Plus aria-hidden="true" className="size-4" />
                              Создать граф
                            </Button>
                          ) : null}
                        </CardContent>
                      </Card>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </section>
        )}
      </div>
    )
  }

  const selectedId = selectedGraph.id
  const detail = detailQuery.data
  const detailGraph = detail ? detail.graph : null
  const detailGraphId = detailGraph && typeof detailGraph.id === "number" ? detailGraph.id : selectedId
  const graphName =
    detailGraph && typeof detailGraph.name === "string" ? detailGraph.name : selectedGraph.name
  const graphMode = toGraphMode(
    detailGraph ? detailGraph.mode : (selectedGraph.mode as unknown),
  )
  const graphVersion =
    detail && typeof detail.version === "number"
      ? detail.version
      : detailGraph && typeof detailGraph.current_version === "number"
        ? detailGraph.current_version
        : typeof selectedGraph.current_version === "number"
          ? selectedGraph.current_version
          : null
  const initialGraph = detailGraph && detailGraph.graph_json
    ? (detailGraph.graph_json as GraphJson)
    : null

  return (
    <div className="space-y-4">
      {header}

      {graphs.length > 1 ? (
        <nav aria-label="Графы агентов" className="flex flex-wrap items-center gap-1">
          {graphs.map((graph) => {
            const active = graph.id === selectedId
            return (
              <Link
                key={graph.id}
                to={agentBuilderRoute(projectId, graph.id)}
                aria-current={active ? "page" : undefined}
                className={
                  active
                    ? "inline-flex h-8 items-center rounded-md bg-secondary px-2.5 text-body font-medium text-secondary-foreground focus-visible:outline-none focus-visible:shadow-ring"
                    : "inline-flex h-8 items-center rounded-md px-2.5 text-body text-muted-foreground transition-colors hover:bg-muted hover:text-foreground focus-visible:outline-none focus-visible:shadow-ring"
                }
              >
                {graph.name}
                {typeof graph.current_version === "number" ? (
                  <span className="ml-1 text-caption text-muted-foreground">
                    v{graph.current_version}
                  </span>
                ) : null}
              </Link>
            )
          })}
        </nav>
      ) : null}

      {detailQuery.isPending ? (
        <PageSkeleton label="Загрузка графа…" />
      ) : detailQuery.isError ? (
        <ErrorState
          message="Не удалось загрузить граф"
          detail={describeApiError(detailQuery.error, "Не удалось загрузить граф").detail}
          onRetry={() => void detailQuery.refetch()}
        />
      ) : detail ? (
        <AgentBuilderHost
          key={`${projectId}:${selectedId}`}
          projectId={projectId}
          graphId={detailGraphId}
          graphName={graphName}
          graphMode={graphMode}
          graphVersion={graphVersion}
          initialGraph={initialGraph}
          userRole={userRole}
          canWrite={allowWrite}
          onNavigate={navigate}
        />
      ) : null}
    </div>
  )
}
