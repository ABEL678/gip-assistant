import { useMemo, useState, type ReactNode } from "react"
import { Link, useParams } from "react-router-dom"
import { useQuery } from "@tanstack/react-query"
import {
  ArrowLeft,
  CalendarRange,
  CircleCheck,
  CircleDashed,
  CircleX,
  Eye,
  Flag,
  LoaderCircle,
  TriangleAlert,
} from "lucide-react"
import { Button, buttonVariants } from "@/components/ui/button"
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { ChartSkeleton } from "@/components/ChartSkeleton"
import { EmptyState } from "@/components/EmptyState"
import { RegistryError } from "@/components/RegistryError"
import { StatusBadge } from "@/components/StatusBadge"
import { useTimeline } from "@/hooks/useTimeline"
import { projectsApi } from "@/api/projectsApi"
import { TASK_STATUS_LABELS, type TaskStatus } from "@/api/tasksApi"
import { TASK_STATUS_TONE } from "@/lib/statusTones"
import {
  buildTimelineView,
  overdueLabel,
  type TimelineBarView,
  type TimelineUnscheduledView,
} from "@/lib/timelineLayout"

/**
 * «Ось времени» — план-график проекта.
 *
 * Горизонтальная шкала по датам, полоса задачи — её сроки. Просроченные
 * полосы выделены attention-тоном и подписаны «иконка + текст»; критический
 * путь рисуется ЖИРНЫМ, но только когда он реально посчитан. В модели задачи
 * нет связей «предшественник → последователь», поэтому эндпоинт отвечает
 * `critical_path.available=false` с причиной, и страница показывает это
 * подписью — произвольная подсветка не рисуется.
 *
 * Экран только для чтения: мутаций у `timelineApi`/`useTimeline` нет, поэтому
 * ролевой гейт, ConfirmDialog, тосты и разбор 422 здесь не применяются.
 */
export function TimelinePage() {
  const { id: projectId } = useParams<{ id: string }>()
  const [dateFrom, setDateFrom] = useState("")
  const [dateTo, setDateTo] = useState("")

  const { data, isPending, isError, error, refetch } = useTimeline(projectId, {
    dateFrom: dateFrom || undefined,
    dateTo: dateTo || undefined,
  })
  const { data: project } = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => projectsApi.getById(projectId!),
    enabled: !!projectId,
  })

  const view = useMemo(
    () => (data ? buildTimelineView(data) : null),
    [data],
  )

  const hasFilter = Boolean(dateFrom || dateTo)

  const resetFilter = () => {
    setDateFrom("")
    setDateTo("")
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-3">
        <Link
          to={`/projects/${projectId}`}
          aria-label="Назад к проекту"
          className={buttonVariants({ variant: "ghost", size: "icon" })}
        >
          <ArrowLeft aria-hidden="true" />
        </Link>
        <div className="min-w-0">
          <h1 className="text-display">
            Ось времени{project ? ` — ${project.name}` : ""}
          </h1>
          <p className="text-body text-muted-foreground">
            План-график задач: сроки, просрочки, критический путь.
          </p>
          <p className="text-body text-muted-foreground">
            Начало полосы — дата создания задачи: плановой даты начала работ в
            модели нет.
          </p>
        </div>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base flex items-center gap-2">
            <CalendarRange aria-hidden="true" className="h-4 w-4" />
            Окно графика
          </CardTitle>
          <CardDescription>
            Фильтр по диапазону дат сужает выборку на сервере; окно
            применяется раньше лимита, поэтому задачи окна не отсекаются.
            Пустые поля — весь проект в пределах лимита (не больше 500 строк
            на ответ); о неполной выдаче страница предупреждает.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="flex flex-wrap items-end gap-4">
            <div className="space-y-2">
              <label
                htmlFor="timeline-from"
                className="text-sm font-medium leading-none"
              >
                С даты
              </label>
              <Input
                id="timeline-from"
                type="date"
                value={dateFrom}
                onChange={(event) => setDateFrom(event.target.value)}
                className="w-[180px]"
              />
            </div>
            <div className="space-y-2">
              <label
                htmlFor="timeline-to"
                className="text-sm font-medium leading-none"
              >
                По дату
              </label>
              <Input
                id="timeline-to"
                type="date"
                value={dateTo}
                onChange={(event) => setDateTo(event.target.value)}
                className="w-[180px]"
              />
            </div>
            <Button
              variant="outline"
              onClick={resetFilter}
              disabled={!hasFilter}
            >
              Сбросить окно
            </Button>
          </div>
        </CardContent>
      </Card>

      {isPending ? (
        <ChartSkeleton />
      ) : isError ? (
        <RegistryError
          error={error}
          fallbackTitle="Не удалось загрузить график"
          onRetry={() => {
            void refetch()
          }}
        />
      ) : view ? (
        <>
          <CriticalPathNotice
            available={view.criticalPathAvailable}
            reason={view.criticalPathReason}
          />

          {view.truncated && (
            <div
              className="flex items-start gap-2 rounded-md border border-status-review bg-status-review-subtle px-4 py-3 text-body text-status-review-on"
              role="status"
            >
              <TriangleAlert
                aria-hidden="true"
                className="mt-0.5 h-4 w-4 flex-shrink-0"
              />
              <span>
                <span className="font-semibold">
                  Показана только часть задач.
                </span>{" "}
                Задач в окне больше, чем помещается в лимит строк — сузьте окно
                дат, чтобы увидеть остальные.
              </span>
            </div>
          )}

          {view.isEmpty ? (
            <EmptyState
              icon={<CalendarRange />}
              title={
                hasFilter
                  ? "В выбранном окне дат задач нет"
                  : "В проекте нет задач"
              }
              hint={
                hasFilter
                  ? "Измените границы окна или сбросьте фильтр — тогда на шкалу попадут задачи всего проекта."
                  : "График появится, когда в проекте появятся задачи со сроками."
              }
              action={
                hasFilter ? (
                  <Button variant="outline" size="sm" onClick={resetFilter}>
                    Сбросить окно
                  </Button>
                ) : undefined
              }
            />
          ) : (
            <>
              <Card className="overflow-hidden">
                <CardContent className="p-0">
                  <div className="flex min-w-[720px]">
                    <div className="w-72 flex-shrink-0 border-r border-line bg-surface p-4">
                      <h3 className="mb-3 text-caption font-semibold uppercase tracking-wider text-muted-foreground">
                        Задачи ({view.bars.length})
                      </h3>
                      <div className="space-y-1">
                        {view.bars.map((bar) => (
                          <div key={bar.id} className="px-1 py-1.5">
                            <div
                              className={`truncate text-body ${
                                bar.onCriticalPath ? "font-bold" : "font-medium"
                              }`}
                              title={bar.title}
                            >
                              {bar.title}
                            </div>
                            {bar.sectionLabel && (
                              <div className="text-caption text-muted-foreground">
                                {bar.sectionLabel}
                              </div>
                            )}
                            {bar.isOverdue && (
                              <StatusBadge
                                tone="attention"
                                icon={<TriangleAlert />}
                                label={overdueLabel(bar.overdueDays)}
                                className="mt-1"
                              />
                            )}
                          </div>
                        ))}
                      </div>
                    </div>

                    <div className="flex-1 overflow-x-auto">
                      <div className="relative">
                        <div className="sticky top-0 z-10 h-8 border-b border-line bg-surface">
                          {view.months.map((tick) => (
                            <div
                              key={tick.key}
                              className="absolute top-0 h-full border-l border-hairline pl-1 text-caption text-muted-foreground"
                              style={{ left: `${tick.leftPct}%` }}
                            >
                              {tick.label}
                            </div>
                          ))}
                          <div
                            className="absolute top-0 h-full border-l border-status-review"
                            style={{ left: `${view.todayPct}%` }}
                          >
                            <span className="ml-1 text-caption font-semibold text-status-review-on">
                              сегодня
                            </span>
                          </div>
                        </div>

                        <div className="relative p-4">
                          {view.months.map((tick) => (
                            <div
                              key={`grid-${tick.key}`}
                              className="pointer-events-none absolute inset-y-0 border-l border-hairline"
                              style={{ left: `${tick.leftPct}%` }}
                            />
                          ))}
                          <div
                            className="pointer-events-none absolute inset-y-0 border-l border-status-review"
                            style={{ left: `${view.todayPct}%` }}
                          />

                          {view.bars.map((bar) => (
                            <TimelineRow key={bar.id} bar={bar} />
                          ))}
                        </div>
                      </div>
                    </div>
                  </div>
                </CardContent>
              </Card>

              <div className="flex flex-wrap items-center gap-6 text-caption text-muted-foreground">
                <span className="font-semibold text-foreground">Легенда:</span>
                <span className="flex items-center gap-2">
                  <span
                    aria-hidden="true"
                    className="inline-flex h-3 w-4 items-center justify-center rounded bg-status-attention text-primary-foreground"
                  >
                    <TriangleAlert className="size-2.5" />
                  </span>
                  просрочено
                </span>
                <span className="flex items-center gap-2">
                  <span
                    aria-hidden="true"
                    className="h-4 w-4 rounded border-2 border-foreground bg-surface-sunken"
                  />
                  критический путь (жирным)
                </span>
                <span className="flex items-center gap-2">
                  <span
                    aria-hidden="true"
                    className="h-3 w-4 rounded bg-status-closed"
                  />
                  в графике
                </span>
                <span>
                  начало полосы — дата создания задачи (плановой даты начала
                  работ в модели нет)
                </span>
                <span>
                  Диапазон: {view.rangeStartLabel} — {view.rangeEndLabel}
                </span>
                <span>Просрочено: {view.overdueCount}</span>
              </div>

              {view.unscheduled.length > 0 && (
                <Card>
                  <CardHeader>
                    <CardTitle className="text-base">Без срока</CardTitle>
                    <CardDescription>
                      У этих задач нет дедлайна — полосы на шкале не рисуются.
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="space-y-2">
                    {view.unscheduled.map((row) => (
                      <UnscheduledRow key={row.id} row={row} />
                    ))}
                  </CardContent>
                </Card>
              )}
            </>
          )}
        </>
      ) : null}
    </div>
  )
}

/** Полярный тон по статусу задачи: неизвестный код не роняет экран. */
const STATUS_ICONS: Record<TaskStatus, ReactNode> = {
  NOT_STARTED: <CircleDashed />,
  IN_PROGRESS: <LoaderCircle />,
  REVIEW: <Eye />,
  REWORK: <TriangleAlert />,
  DONE: <CircleCheck />,
  CANCELLED: <CircleX />,
}

function statusLabel(status: string | null, statusRaw: string | null): string {
  if (status === null) {
    return statusRaw ? `не распознан (${statusRaw})` : "не распознан"
  }
  return TASK_STATUS_LABELS[status as TaskStatus] ?? status
}

function statusTone(status: string | null) {
  if (status === null) return "wait" as const
  return TASK_STATUS_TONE[status as TaskStatus] ?? "wait"
}

function statusIcon(status: string | null): ReactNode {
  if (status === null) return <CircleDashed />
  return STATUS_ICONS[status as TaskStatus] ?? <CircleDashed />
}

function CriticalPathNotice({
  available,
  reason,
}: {
  available: boolean
  reason: string | null
}) {
  if (available) {
    return (
      <div className="flex items-start gap-2 rounded-md border border-foreground/20 bg-muted/40 px-4 py-3 text-body">
        <Flag aria-hidden="true" className="mt-0.5 h-4 w-4 flex-shrink-0" />
        <span>
          Критический путь рассчитан по зависимостям задач и выделен{" "}
          <span className="font-bold">жирным</span>.
        </span>
      </div>
    )
  }
  return (
    <div
      className="flex items-start gap-2 rounded-md border border-status-review bg-status-review-subtle px-4 py-3 text-body text-status-review-on"
      role="status"
    >
      <TriangleAlert
        aria-hidden="true"
        className="mt-0.5 h-4 w-4 flex-shrink-0"
      />
      <span>
        <span className="font-semibold">Критический путь недоступен.</span>{" "}
        {reason ??
          "В модели задачи нет связей между задачами (предшественник → последователь), поэтому критический путь не рассчитывается."}
      </span>
    </div>
  )
}

function TimelineRow({ bar }: { bar: TimelineBarView }) {
  const overdueText = bar.isOverdue
    ? overdueLabel(bar.overdueDays)
    : undefined
  const label = [
    bar.title,
    `с ${bar.startLabel}`,
    bar.endLabel ? `по ${bar.endLabel}` : "без срока",
    overdueText ?? "",
    bar.onCriticalPath ? "критический путь" : "",
  ]
    .filter(Boolean)
    .join(", ")

  return (
    <div className="relative h-9">
      <div
        className={[
          "absolute top-1/2 -translate-y-1/2 rounded",
          bar.isOverdue
            ? "bg-status-attention text-primary-foreground"
            : "bg-status-closed text-primary-foreground",
          bar.onCriticalPath
            ? "h-5 border-2 border-foreground font-bold"
            : "h-3",
        ].join(" ")}
        style={{ left: `${bar.leftPct}%`, width: `${bar.widthPct}%`, minWidth: "8px" }}
        title={`${bar.title}: ${overdueText ?? `${bar.startLabel} — ${bar.endLabel}`}`}
        aria-label={label}
        role="img"
        data-critical-path={bar.onCriticalPath ? "true" : "false"}
        data-overdue={bar.isOverdue ? "true" : "false"}
      >
        {bar.isOverdue && (
          <span className="absolute -top-5 left-0 inline-flex items-center gap-1 whitespace-nowrap text-caption font-semibold text-status-attention-on">
            <TriangleAlert aria-hidden="true" className="size-3" />
            просрочено
          </span>
        )}
      </div>
    </div>
  )
}

function UnscheduledRow({ row }: { row: TimelineUnscheduledView }) {
  return (
    <div className="flex items-center justify-between gap-3 text-body">
      <span className="truncate">{row.title}</span>
      <span className="flex flex-wrap items-center gap-2 text-caption text-muted-foreground">
        <span>создана {row.startLabel}</span>
        {row.isOverdue && (
          <StatusBadge
            tone="attention"
            icon={<TriangleAlert />}
            label="просрочено"
          />
        )}
        <StatusBadge
          tone={statusTone(row.status)}
          icon={statusIcon(row.status)}
          label={statusLabel(row.status, row.statusRaw)}
        />
      </span>
    </div>
  )
}
