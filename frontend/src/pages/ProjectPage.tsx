import { type ReactNode } from "react"
import { useParams, Link } from "react-router-dom"
import { useQuery } from "@tanstack/react-query"
import { projectsApi } from "@/api/projectsApi"
import { premiseApi } from "@/api/premiseApi"
import { goalApi, type GoalState } from "@/api/goalApi"
import {
  actionApi,
  ACTION_STATE_LABELS,
  type ActionState,
} from "@/api/actionApi"
import { resultApi } from "@/api/resultApi"
import { DECISION_STATE_LABELS, type DecisionState } from "@/api/decisionApi"
import {
  RFI_STATE_LABELS,
  formatIsoDate,
  type RfiState,
} from "@/api/rfiApi"
import { projectStandardApi } from "@/api/projectStandardApi"
import {
  RELEASE_STAGE_STATUS_LABELS,
  STAGE_TYPE_LABELS,
  dictionaryLabel,
} from "@/api/spineDictionary"
import type { ReleaseStageStatus } from "@/api/releaseStageApi"
import {
  ACTION_STATE_TONE,
  DECISION_STATE_TONE,
  GOAL_STATE_TONE,
  RELEASE_STAGE_STATUS_TONE,
  RFI_STATE_TONE,
} from "@/lib/statusTones"
import { toApiError } from "@/lib/apiError"
import { Button, buttonVariants } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Skeleton } from "@/components/ui/skeleton"
import { StatusBadge } from "@/components/StatusBadge"
import { EmptyState } from "@/components/EmptyState"
import { ErrorState } from "@/components/ErrorState"
import { CardSkeleton } from "@/components/CardSkeleton"
import { TaskList } from "@/components/TaskList"
import { useDocumentsByProject } from "@/hooks/useDocuments"
import { useDecisions } from "@/hooks/useDecisions"
import { useRfis } from "@/hooks/useRfis"
import { useReleaseStages } from "@/hooks/useReleaseStage"
import {
  ArrowLeft,
  Archive,
  BookOpen,
  CalendarRange,
  CircleCheck,
  CircleDashed,
  CircleX,
  Clock,
  FileCheck,
  FileText,
  FileUp,
  Gavel,
  Grid3x3,
  Layers,
  ListChecks,
  LoaderCircle,
  MessageSquare,
  Network,
  Plus,
  Repeat,
  Send,
  Target,
  TriangleAlert,
  Upload,
} from "lucide-react"
import { DocumentCard } from "@/components/DocumentCard"
import { AssignmentPanel } from "@/components/AssignmentPanel"
import {
  DataSecurityLevelBadge,
  DataSecurityWarning,
} from "@/components/AiSecurity"

/**
 * Подпись состояния цели: в `api/goalApi.ts` словаря подписей нет, а
 * `GoalCard` держит его локально. Формулировки — как в `GoalCard`, новый
 * словарь в API-слой не вводится (шаг 5г-3 — только эта страница).
 */
const GOAL_STATE_LABELS: Record<GoalState, string> = {
  plan: "В плане",
  in_progress: "В работе",
  achieved: "Достигнута",
  cancelled: "Отменена",
}

/** Иконка статуса задаёт смысл помимо цвета (ТЗ §8.1.2, Спека §4.5). */
const GOAL_STATUS_ICONS: Record<GoalState, ReactNode> = {
  plan: <Clock />,
  in_progress: <LoaderCircle />,
  achieved: <CircleCheck />,
  cancelled: <CircleX />,
}

const ACTION_STATUS_ICONS: Record<ActionState, ReactNode> = {
  plan: <Clock />,
  in_progress: <LoaderCircle />,
  done: <CircleCheck />,
  overdue: <TriangleAlert />,
  cancelled: <CircleX />,
}

const DECISION_STATUS_ICONS: Record<DecisionState, ReactNode> = {
  plan: <Clock />,
  in_progress: <LoaderCircle />,
  accepted: <CircleCheck />,
  cancelled: <CircleX />,
  replaced: <Repeat />,
}

const RFI_STATUS_ICONS: Record<RfiState, ReactNode> = {
  open: <CircleDashed />,
  sent: <Send />,
  answered: <MessageSquare />,
  registered: <CircleCheck />,
  closed: <CircleX />,
  escalated: <TriangleAlert />,
}

const RELEASE_STAGE_STATUS_ICONS: Record<ReleaseStageStatus, ReactNode> = {
  plan: <Clock />,
  in_progress: <LoaderCircle />,
  accepted: <CircleCheck />,
  closed: <Archive />,
  cancelled: <CircleX />,
}

/** Диагностика ошибки запроса: HTTP-код + человеческий `detail` (§4.7, §6.4). */
function apiErrorDetail(error: unknown): string | undefined {
  const apiErr = toApiError(error)
  const detail = [
    apiErr.status ? `Код ${apiErr.status}` : null,
    apiErr.detail,
  ]
    .filter(Boolean)
    .join(": ")
  return detail || undefined
}

interface SectionHeaderProps {
  title: string
  /** Счётчик блока; не показывается, пока данные грузятся или упали. */
  count?: number
  children?: ReactNode
}

/** Шапка сводного блока хаба: заголовок + счётчик + действия раздела. */
function SectionHeader({ title, count, children }: SectionHeaderProps) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h2 className="flex items-baseline gap-2 text-heading">
        {title}
        {count !== undefined ? (
          <span
            className="text-body font-normal tabular-nums text-muted-foreground"
            aria-label={`Всего: ${count}`}
          >
            ({count})
          </span>
        ) : null}
      </h2>
      {children ? <div className="flex flex-wrap gap-2">{children}</div> : null}
    </div>
  )
}

export function ProjectPage() {
  const { id } = useParams<{ id: string }>()

  const {
    data: project,
    isLoading,
    isError,
    error,
    refetch: refetchProject,
  } = useQuery({
    queryKey: ["project", id],
    queryFn: () => projectsApi.getById(id!),
    enabled: !!id,
  })

  const {
    data: documents,
    isPending: documentsPending,
    isError: documentsError,
    error: documentsErrorData,
    refetch: refetchDocuments,
  } = useDocumentsByProject(id!)

  const {
    data: premises,
    isPending: premisesPending,
    isError: premisesError,
    error: premisesErrorData,
    refetch: refetchPremises,
  } = useQuery({
    queryKey: ["premises", id],
    queryFn: () => premiseApi.fetchPremises(id!),
    enabled: !!id,
  })

  const {
    data: goals,
    isPending: goalsPending,
    isError: goalsError,
    error: goalsErrorData,
    refetch: refetchGoals,
  } = useQuery({
    queryKey: ["goals", id],
    queryFn: () => goalApi.fetchGoals(id!),
    enabled: !!id,
  })

  const {
    data: actions,
    isPending: actionsPending,
    isError: actionsError,
    error: actionsErrorData,
    refetch: refetchActions,
  } = useQuery({
    queryKey: ["actions", id],
    queryFn: () => actionApi.fetchActions(id!),
    enabled: !!id,
  })

  const {
    data: results,
    isPending: resultsPending,
    isError: resultsError,
    error: resultsErrorData,
    refetch: refetchResults,
  } = useQuery({
    queryKey: ["results", id],
    queryFn: () => resultApi.fetchResults(id!),
    enabled: !!id,
  })

  const {
    data: allStandards,
    isPending: standardsPending,
    isError: standardsError,
    error: standardsErrorData,
    refetch: refetchStandards,
  } = useQuery({
    queryKey: ["all-standards", id],
    queryFn: async () => {
      if (!premises) return []
      const all: Awaited<ReturnType<typeof projectStandardApi.fetchStandards>>[] =
        await Promise.all(premises.map((p) => projectStandardApi.fetchStandards(p.id)))
      return all.flat()
    },
    enabled: !!premises,
  })

  const {
    data: decisions,
    isPending: decisionsPending,
    isError: decisionsError,
    error: decisionsErrorData,
    refetch: refetchDecisions,
  } = useDecisions(id!)

  const {
    data: rfis,
    isPending: rfisPending,
    isError: rfisError,
    error: rfisErrorData,
    refetch: refetchRfis,
  } = useRfis(id!)

  const {
    data: releaseStages,
    isPending: releaseStagesPending,
    isError: releaseStagesError,
    error: releaseStagesErrorData,
    refetch: refetchReleaseStages,
  } = useReleaseStages(id!)

  // Загрузка хаба: заголовок-заглушка + сетки скелетонов (Спека §4.7, §10).
  if (isLoading) {
    return (
      <div className="space-y-6" aria-busy="true">
        <div className="flex items-start gap-3">
          <Skeleton className="size-ctl-md shrink-0" />
          <div className="min-w-0 flex-1 space-y-2">
            <Skeleton className="h-7 w-64" />
            <Skeleton className="h-4 w-80" />
          </div>
        </div>
        <CardSkeleton count={4} />
        <CardSkeleton count={3} />
      </div>
    )
  }

  // Ошибка уровня экрана: человеческий текст, диагностика в свёрнутом виде,
  // «Повторить» — повтор запроса проекта (Спека §4.7, ТЗ §5.3–5.4).
  if (isError || !project) {
    const projectError = isError ? toApiError(error) : null
    const notFound = !isError || projectError?.status === 404
    const forbidden = projectError?.status === 403
    const message = forbidden
      ? "Нет доступа к проекту"
      : notFound
        ? "Проект не найден"
        : "Не удалось загрузить проект"
    return (
      <div className="space-y-4">
        <ErrorState
          message={message}
          detail={apiErrorDetail(error)}
          onRetry={
            notFound || forbidden
              ? undefined
              : () => {
                  void refetchProject()
                }
          }
        />
        <Button asChild variant="outline">
          <Link to="/">К списку проектов</Link>
        </Button>
      </div>
    )
  }

  const stageLabel = dictionaryLabel(STAGE_TYPE_LABELS, project.stage)

  return (
    <div className="space-y-8">
      {/* H1 — имя проекта; код и стадия — в метаданных и бейдже (Спека §5.3). */}
      <header className="flex flex-wrap items-start gap-3">
        <Link
          to="/"
          aria-label="К списку проектов"
          className={buttonVariants({ variant: "ghost", size: "icon" })}
        >
          <ArrowLeft aria-hidden="true" />
        </Link>
        <div className="min-w-0 flex-1 space-y-1">
          <h1 className="text-display break-words">{project.name}</h1>
          <p className="text-body break-words text-muted-foreground">
            Код: <span className="text-foreground">{project.code}</span> ·
            Стадия: {stageLabel}
          </p>
        </div>
        <div className="ml-auto flex flex-wrap items-center justify-end gap-2">
          {/* G-F09: вход в дашборд «Что горит» — просрочки и сроки этапов. */}
          <Button asChild variant="outline" size="sm">
            <Link to={`/projects/${id}/deadlines`}>
              <TriangleAlert aria-hidden="true" />
              Что горит
            </Link>
          </Button>
          {/* G-F03: светофор данных проекта — текст + иконка + цвет.
              `null` с API — «не задан», не зелёный. */}
          <DataSecurityLevelBadge level={project.data_security_level ?? null} />
          {/* Стадия проекта (PP/PD/RD) — не один из семи статусов, поэтому
              обычный бейдж на токенах, а не StatusBadge (Спека §2.3, §4.5). */}
          <Badge variant="secondary" title={`Стадия проекта: ${stageLabel}`}>
            {stageLabel}
          </Badge>
        </div>
      </header>

      {/* G-F03: для red/yellow/незаданного — явное предупреждение словами. */}
      <DataSecurityWarning level={project.data_security_level ?? null} />

      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Импорт Excel</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-body text-muted-foreground">
            <p>Загрузите Excel-файл с задачами проекта.</p>
            <Button asChild>
              <Link to={`/projects/${id}/import`}>
                <Upload aria-hidden="true" />
                Импорт Excel
              </Link>
            </Button>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Матрица смежников</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-body text-muted-foreground">
            <p>Просмотр заданий между разделами.</p>
            <Button asChild>
              <Link to={`/projects/${id}/matrix`}>
                <Grid3x3 aria-hidden="true" />
                Открыть матрицу
              </Link>
            </Button>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Канвас проекта</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-body text-muted-foreground">
            <p>Визуализация связей между вводными и целями.</p>
            <Button asChild>
              <Link to={`/projects/${id}/canvas`}>
                <Network aria-hidden="true" />
                Открыть канвас
              </Link>
            </Button>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Ось времени</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-body text-muted-foreground">
            <p>План-график задач: сроки, просрочки и критический путь.</p>
            <Button asChild>
              <Link to={`/projects/${id}/timeline`}>
                <CalendarRange aria-hidden="true" />
                Открыть график
              </Link>
            </Button>
          </CardContent>
        </Card>
      </div>

      <section className="space-y-4">
        <SectionHeader
          title="Релиз-этапы"
          count={
            releaseStagesPending || releaseStagesError
              ? undefined
              : (releaseStages?.length ?? 0)
          }
        />

        {releaseStagesPending ? (
          <CardSkeleton count={3} />
        ) : releaseStagesError ? (
          <ErrorState
            message="Не удалось загрузить релиз-этапы"
            detail={apiErrorDetail(releaseStagesErrorData)}
            onRetry={() => {
              void refetchReleaseStages()
            }}
          />
        ) : !releaseStages || releaseStages.length === 0 ? (
          <EmptyState
            icon={<Layers />}
            title="Этапов пока нет"
            hint="Когда проект разобьют на релиз-этапы, они появятся здесь со статусом и плановыми сроками."
          />
        ) : (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
            {releaseStages.map((stage) => (
              <Link
                key={stage.id}
                to={`/projects/${id}/stages/${stage.id}`}
                className="block rounded-xl focus-visible:outline-none focus-visible:shadow-ring"
              >
                <Card className="h-full transition-colors hover:bg-muted/50">
                  <CardHeader className="gap-2">
                    <CardTitle className="break-words text-base">
                      {stage.name}
                    </CardTitle>
                    <div className="flex flex-wrap items-center gap-2">
                      <StatusBadge
                        tone={RELEASE_STAGE_STATUS_TONE[stage.status]}
                        icon={RELEASE_STAGE_STATUS_ICONS[stage.status]}
                        label={dictionaryLabel(
                          RELEASE_STAGE_STATUS_LABELS,
                          stage.status,
                        )}
                      />
                      <span className="text-caption text-muted-foreground">
                        {dictionaryLabel(STAGE_TYPE_LABELS, stage.stage)}
                      </span>
                    </div>
                  </CardHeader>
                  <CardContent className="text-caption text-muted-foreground">
                    План: {formatIsoDate(stage.planned_start_date)} —{" "}
                    {formatIsoDate(stage.planned_end_date)}
                  </CardContent>
                </Card>
              </Link>
            ))}
          </div>
        )}
      </section>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Задачи проекта</CardTitle>
        </CardHeader>
        <CardContent>
          <TaskList projectId={id!} />
        </CardContent>
      </Card>

      {/* Г11, §3.7: разовое задание в СОД — исключение, а не штатный поток. */}
      <AssignmentPanel projectCode={project.code} projectId={id} />

      <section className="space-y-4">
        <SectionHeader
          title="Документы"
          count={
            documentsPending || documentsError
              ? undefined
              : (documents?.length ?? 0)
          }
        >
          <Button asChild variant="outline">
            <Link to={`/projects/${id}/documents`}>Все документы</Link>
          </Button>
          <Button asChild>
            <Link to={`/projects/${id}/documents/new`}>
              <Plus aria-hidden="true" />
              Создать документ
            </Link>
          </Button>
        </SectionHeader>

        {documentsPending ? (
          <CardSkeleton count={6} />
        ) : documentsError ? (
          <ErrorState
            message="Не удалось загрузить документы"
            detail={apiErrorDetail(documentsErrorData)}
            onRetry={() => {
              void refetchDocuments()
            }}
          />
        ) : !documents || documents.length === 0 ? (
          <EmptyState
            icon={<FileText />}
            title="Пока нет документов"
            hint="Создайте первый документ проекта — он появится в этом блоке."
            action={
              <Button asChild variant="outline">
                <Link to={`/projects/${id}/documents/new`}>
                  Создать первый документ
                </Link>
              </Button>
            }
          />
        ) : (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
            {documents.slice(0, 6).map((doc) => (
              <DocumentCard key={doc.id} document={doc} />
            ))}
          </div>
        )}
      </section>

      <section className="space-y-4">
        <SectionHeader
          title="Вводные"
          count={
            premisesPending || premisesError
              ? undefined
              : (premises?.length ?? 0)
          }
        >
          <Button asChild variant="outline">
            <Link to={`/projects/${id}/premises`}>Все вводные</Link>
          </Button>
          <Button asChild>
            <Link to={`/projects/${id}/premises`}>
              <Plus aria-hidden="true" />
              Добавить вводную
            </Link>
          </Button>
        </SectionHeader>

        {premisesPending ? (
          <CardSkeleton count={3} />
        ) : premisesError ? (
          <ErrorState
            message="Не удалось загрузить вводные"
            detail={apiErrorDetail(premisesErrorData)}
            onRetry={() => {
              void refetchPremises()
            }}
          />
        ) : !premises || premises.length === 0 ? (
          <EmptyState
            icon={<FileUp />}
            title="Пока нет вводных"
            hint="Добавьте вводную — договор, ТЗ или требования, на которых строятся цели и решения."
            action={
              <Button asChild variant="outline">
                <Link to={`/projects/${id}/premises`}>Добавить вводную</Link>
              </Button>
            }
          />
        ) : (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
            {premises.slice(0, 3).map((p) => (
              <Card key={p.id} size="sm" className="h-full">
                <CardHeader>
                  <CardTitle className="break-words text-base">
                    {p.name}
                  </CardTitle>
                </CardHeader>
                <CardContent className="text-body text-muted-foreground">
                  {p.category}
                </CardContent>
              </Card>
            ))}
          </div>
        )}
      </section>

      <section className="space-y-4">
        <SectionHeader
          title="Результаты"
          count={
            resultsPending || resultsError ? undefined : (results?.length ?? 0)
          }
        >
          <Button asChild variant="outline">
            <Link to={`/projects/${id}/results`}>Все результаты</Link>
          </Button>
        </SectionHeader>

        {resultsPending ? (
          <CardSkeleton count={3} />
        ) : resultsError ? (
          <ErrorState
            message="Не удалось загрузить результаты"
            detail={apiErrorDetail(resultsErrorData)}
            onRetry={() => {
              void refetchResults()
            }}
          />
        ) : !results || results.length === 0 ? (
          <EmptyState
            icon={<FileCheck />}
            title="Пока нет результатов"
            hint="Результаты проекта появятся здесь после их создания."
            action={
              <Button asChild variant="outline">
                <Link to={`/projects/${id}/results`}>
                  Перейти к результатам
                </Link>
              </Button>
            }
          />
        ) : (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
            {results.slice(0, 3).map((r) => (
              <Card key={r.id} size="sm" className="h-full">
                <CardHeader>
                  <CardTitle className="break-words text-base">
                    {r.formulation}
                  </CardTitle>
                </CardHeader>
                {r.source ? (
                  <CardContent className="break-words text-body text-muted-foreground">
                    {r.source}
                  </CardContent>
                ) : null}
              </Card>
            ))}
          </div>
        )}
      </section>

      <section className="space-y-4">
        <SectionHeader
          title="Стандарты проекта"
          count={
            premisesPending || standardsPending || standardsError
              ? undefined
              : (allStandards?.length ?? 0)
          }
        >
          <Button asChild variant="outline">
            <Link to={`/projects/${id}/standards`}>Все стандарты</Link>
          </Button>
        </SectionHeader>

        {/* Стандарты грузятся по вводным: ошибка вводных — ошибка блока,
            повтор перезапрашивает вводные (ТЗ §5.5 — блоки независимы). */}
        {premisesError ? (
          <ErrorState
            message="Не удалось загрузить стандарты"
            detail={apiErrorDetail(premisesErrorData)}
            onRetry={() => {
              void refetchPremises()
            }}
          />
        ) : premisesPending || standardsPending ? (
          <CardSkeleton count={3} />
        ) : standardsError ? (
          <ErrorState
            message="Не удалось загрузить стандарты"
            detail={apiErrorDetail(standardsErrorData)}
            onRetry={() => {
              void refetchStandards()
            }}
          />
        ) : !allStandards || allStandards.length === 0 ? (
          <EmptyState
            icon={<BookOpen />}
            title="Пока нет стандартов"
            hint="Стандарты проекта появятся здесь после их создания."
            action={
              <Button asChild variant="outline">
                <Link to={`/projects/${id}/standards`}>
                  Перейти к стандартам
                </Link>
              </Button>
            }
          />
        ) : (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
            {allStandards.slice(0, 3).map((s) => (
              <Card key={s.id} size="sm" className="h-full">
                <CardHeader>
                  <CardTitle className="break-words text-base">
                    {s.type}
                  </CardTitle>
                </CardHeader>
                <CardContent className="text-body text-muted-foreground">
                  {s.premise_id.slice(0, 8)}
                </CardContent>
              </Card>
            ))}
          </div>
        )}
      </section>

      <section className="space-y-4">
        <SectionHeader title="Исходники">
          <Button asChild variant="outline">
            <Link to={`/projects/${id}/upload`}>Загрузить</Link>
          </Button>
        </SectionHeader>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Файлы-исходники</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-body text-muted-foreground">
            <p>
              Загрузите договор, ТЗ, требования и другие исходные документы.
            </p>
            <Button asChild>
              <Link to={`/projects/${id}/upload`}>
                <FileUp aria-hidden="true" />
                Загрузить исходники
              </Link>
            </Button>
          </CardContent>
        </Card>
      </section>

      <section className="space-y-4">
        <SectionHeader
          title="Цели"
          count={goalsPending || goalsError ? undefined : (goals?.length ?? 0)}
        >
          <Button asChild variant="outline">
            <Link to={`/projects/${id}/goals`}>Все цели</Link>
          </Button>
        </SectionHeader>

        {goalsPending ? (
          <CardSkeleton count={3} />
        ) : goalsError ? (
          <ErrorState
            message="Не удалось загрузить цели"
            detail={apiErrorDetail(goalsErrorData)}
            onRetry={() => {
              void refetchGoals()
            }}
          />
        ) : !goals || goals.length === 0 ? (
          <EmptyState
            icon={<Target />}
            title="Пока нет целей"
            hint="Цели появятся здесь, когда будут сформулированы из вводных."
            action={
              <Button asChild variant="outline">
                <Link to={`/projects/${id}/goals`}>Перейти к целям</Link>
              </Button>
            }
          />
        ) : (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
            {goals.slice(0, 3).map((g) => (
              <Card key={g.id} size="sm" className="h-full">
                <CardHeader className="gap-2">
                  <CardTitle className="break-words text-base">
                    {g.formulation}
                  </CardTitle>
                  <StatusBadge
                    tone={GOAL_STATE_TONE[g.state]}
                    icon={GOAL_STATUS_ICONS[g.state]}
                    label={GOAL_STATE_LABELS[g.state] ?? g.state}
                  />
                </CardHeader>
              </Card>
            ))}
          </div>
        )}
      </section>

      <section className="space-y-4">
        <SectionHeader
          title="Действия"
          count={
            actionsPending || actionsError ? undefined : (actions?.length ?? 0)
          }
        >
          <Button asChild variant="outline">
            <Link to={`/projects/${id}/actions`}>Все действия</Link>
          </Button>
        </SectionHeader>

        {actionsPending ? (
          <CardSkeleton count={3} />
        ) : actionsError ? (
          <ErrorState
            message="Не удалось загрузить действия"
            detail={apiErrorDetail(actionsErrorData)}
            onRetry={() => {
              void refetchActions()
            }}
          />
        ) : !actions || actions.length === 0 ? (
          <EmptyState
            icon={<ListChecks />}
            title="Пока нет действий"
            hint="Действия появятся здесь, когда их заведут для задач проекта."
            action={
              <Button asChild variant="outline">
                <Link to={`/projects/${id}/actions`}>
                  Перейти к действиям
                </Link>
              </Button>
            }
          />
        ) : (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
            {actions.slice(0, 3).map((a) => (
              <Card key={a.id} size="sm" className="h-full">
                <CardHeader className="gap-2">
                  <CardTitle className="break-words text-base">
                    {a.formulation}
                  </CardTitle>
                  <StatusBadge
                    tone={ACTION_STATE_TONE[a.state]}
                    icon={ACTION_STATUS_ICONS[a.state]}
                    label={ACTION_STATE_LABELS[a.state] ?? a.state}
                  />
                </CardHeader>
              </Card>
            ))}
          </div>
        )}
      </section>

      <section className="space-y-4">
        <SectionHeader
          title="Решения"
          count={
            decisionsPending || decisionsError
              ? undefined
              : (decisions?.length ?? 0)
          }
        >
          <Button asChild variant="outline">
            <Link to={`/projects/${id}/decisions`}>Все решения</Link>
          </Button>
          <Button asChild variant="outline">
            <Link to={`/projects/${id}/management-decisions`}>
              Управленческие решения
            </Link>
          </Button>
        </SectionHeader>

        {decisionsPending ? (
          <CardSkeleton count={3} />
        ) : decisionsError ? (
          <ErrorState
            message="Не удалось загрузить решения"
            detail={apiErrorDetail(decisionsErrorData)}
            onRetry={() => {
              void refetchDecisions()
            }}
          />
        ) : !decisions || decisions.length === 0 ? (
          <EmptyState
            icon={<Gavel />}
            title="Пока нет решений"
            hint="Решения проекта появятся здесь после их принятия."
            action={
              <Button asChild variant="outline">
                <Link to={`/projects/${id}/decisions`}>
                  Перейти к решениям
                </Link>
              </Button>
            }
          />
        ) : (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
            {decisions.slice(0, 3).map((d) => (
              <Card key={d.id} size="sm" className="h-full">
                <CardHeader className="gap-2">
                  <CardTitle className="line-clamp-2 break-words text-base">
                    {d.formulation}
                  </CardTitle>
                  <StatusBadge
                    tone={DECISION_STATE_TONE[d.state]}
                    icon={DECISION_STATUS_ICONS[d.state]}
                    label={DECISION_STATE_LABELS[d.state] ?? d.state}
                  />
                </CardHeader>
              </Card>
            ))}
          </div>
        )}
      </section>

      <section className="space-y-4">
        <SectionHeader
          title="RFI"
          count={rfisPending || rfisError ? undefined : (rfis?.length ?? 0)}
        >
          <Button asChild variant="outline">
            <Link to={`/projects/${id}/rfis`}>Все RFI</Link>
          </Button>
        </SectionHeader>

        {rfisPending ? (
          <CardSkeleton count={3} />
        ) : rfisError ? (
          <ErrorState
            message="Не удалось загрузить RFI"
            detail={apiErrorDetail(rfisErrorData)}
            onRetry={() => {
              void refetchRfis()
            }}
          />
        ) : !rfis || rfis.length === 0 ? (
          <EmptyState
            icon={<MessageSquare />}
            title="Пока нет RFI"
            hint="RFI появятся здесь, когда для них не хватит данных вводных."
            action={
              <Button asChild variant="outline">
                <Link to={`/projects/${id}/rfis`}>Перейти к RFI</Link>
              </Button>
            }
          />
        ) : (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
            {rfis.slice(0, 3).map((r) => (
              <Card key={r.id} size="sm" className="h-full">
                <CardHeader className="gap-2">
                  <CardTitle className="line-clamp-2 break-words text-base">
                    {r.title}
                  </CardTitle>
                  <StatusBadge
                    tone={RFI_STATE_TONE[r.rfi_state]}
                    icon={RFI_STATUS_ICONS[r.rfi_state]}
                    label={RFI_STATE_LABELS[r.rfi_state] ?? r.rfi_state}
                  />
                </CardHeader>
                {r.rfi_due_date ? (
                  <CardContent className="text-caption text-muted-foreground">
                    Срок: {formatIsoDate(r.rfi_due_date)}
                  </CardContent>
                ) : null}
              </Card>
            ))}
          </div>
        )}
      </section>
    </div>
  )
}
