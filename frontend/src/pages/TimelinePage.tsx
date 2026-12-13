import { useMemo, useState } from "react"
import { Link, useParams } from "react-router-dom"
import { AlertTriangle, ArrowLeft, CalendarRange, Flag } from "lucide-react"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { useTimeline } from "@/hooks/useTimeline"
import { TASK_STATUS_LABELS, type TaskStatus } from "@/api/tasksApi"
import {
  buildTimelineView,
  overdueLabel,
  type TimelineBarView,
} from "@/lib/timelineLayout"

/**
 * «Ось времени» — план-график проекта.
 *
 * Горизонтальная шкала по датам, полоса задачи — её сроки. Просроченные
 * полосы КРАСНЫЕ; критический путь рисуется ЖИРНЫМ, но только когда он реально
 * посчитан. В модели задачи нет связей «предшественник → последователь»,
 * поэтому эндпоинт отвечает `critical_path.available=false` с причиной, и
 * страница показывает это подписью — произвольная подсветка не рисуется.
 */
export function TimelinePage() {
  const { id: projectId } = useParams<{ id: string }>()
  const [dateFrom, setDateFrom] = useState("")
  const [dateTo, setDateTo] = useState("")

  const { data, isLoading, isError, error } = useTimeline(projectId, {
    dateFrom: dateFrom || undefined,
    dateTo: dateTo || undefined,
  })

  const view = useMemo(
    () => (data ? buildTimelineView(data) : null),
    [data],
  )

  const hasFilter = Boolean(dateFrom || dateTo)

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-4">
        <Link to={`/projects/${projectId}`}>
          <Button variant="ghost" size="icon" aria-label="Назад к проекту">
            <ArrowLeft className="h-4 w-4" />
          </Button>
        </Link>
        <div className="min-w-0">
          <h1 className="text-2xl font-bold">Ось времени</h1>
          <p className="text-sm text-muted-foreground">
            План-график задач: сроки, просрочки, критический путь.
          </p>
          <p className="text-sm text-muted-foreground">
            Начало полосы — дата создания задачи: плановой даты начала работ в
            модели нет.
          </p>
        </div>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base flex items-center gap-2">
            <CalendarRange className="h-4 w-4" />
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
              onClick={() => {
                setDateFrom("")
                setDateTo("")
              }}
              disabled={!hasFilter}
            >
              Сбросить окно
            </Button>
          </div>
        </CardContent>
      </Card>

      {isLoading && (
        <p className="text-sm text-muted-foreground">Загрузка графика…</p>
      )}

      {isError && (
        <p className="text-sm text-destructive">
          Не удалось загрузить график: {String(error)}
        </p>
      )}

      {view && (
        <>
          <CriticalPathNotice
            available={view.criticalPathAvailable}
            reason={view.criticalPathReason}
          />

          {view.truncated && (
            <div
              className="flex items-start gap-2 rounded-md border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-900"
              role="status"
            >
              <AlertTriangle className="mt-0.5 h-4 w-4 flex-shrink-0" />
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
            <Card>
              <CardContent className="py-10 text-center text-sm text-muted-foreground">
                {hasFilter
                  ? "В выбранном окне дат задач нет."
                  : "В проекте нет задач — график пуст."}
              </CardContent>
            </Card>
          ) : (
            <>
              <Card className="overflow-hidden">
                <CardContent className="p-0">
                  <div className="flex min-w-[720px]">
                    <div className="w-72 flex-shrink-0 border-r bg-white p-4">
                      <h3 className="mb-3 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                        Задачи ({view.bars.length})
                      </h3>
                      <div className="space-y-1">
                        {view.bars.map((bar) => (
                          <div key={bar.id} className="px-1 py-1.5">
                            <div
                              className={`truncate text-sm ${
                                bar.onCriticalPath ? "font-bold" : "font-medium"
                              } ${bar.isOverdue ? "text-red-700" : ""}`}
                              title={bar.title}
                            >
                              {bar.title}
                            </div>
                            {bar.sectionLabel && (
                              <div className="text-xs text-muted-foreground">
                                {bar.sectionLabel}
                              </div>
                            )}
                          </div>
                        ))}
                      </div>
                    </div>

                    <div className="flex-1 overflow-x-auto">
                      <div className="relative">
                        <div className="sticky top-0 z-10 h-8 border-b bg-white">
                          {view.months.map((tick) => (
                            <div
                              key={tick.key}
                              className="absolute top-0 h-full border-l pl-1 text-xs text-muted-foreground"
                              style={{ left: `${tick.leftPct}%` }}
                            >
                              {tick.label}
                            </div>
                          ))}
                          <div
                            className="absolute top-0 h-full border-l border-amber-400"
                            style={{ left: `${view.todayPct}%` }}
                          >
                            <span className="ml-1 text-[10px] font-bold text-amber-700">
                              сегодня
                            </span>
                          </div>
                        </div>

                        <div className="relative p-4">
                          {view.months.map((tick) => (
                            <div
                              key={`grid-${tick.key}`}
                              className="pointer-events-none absolute inset-y-0 border-l border-gray-100"
                              style={{ left: `${tick.leftPct}%` }}
                            />
                          ))}
                          <div
                            className="pointer-events-none absolute inset-y-0 border-l border-amber-300"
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

              <div className="flex flex-wrap items-center gap-6 text-xs text-muted-foreground">
                <span className="font-semibold text-foreground">Легенда:</span>
                <span className="flex items-center gap-2">
                  <span className="h-3 w-4 rounded bg-red-600" />
                  просрочено
                </span>
                <span className="flex items-center gap-2">
                  <span className="h-4 w-4 rounded border-2 border-foreground bg-slate-300" />
                  критический путь (жирным)
                </span>
                <span className="flex items-center gap-2">
                  <span className="h-3 w-4 rounded bg-slate-400" />
                  в графике
                </span>
                <span>
                  начало полосы — дата создания задачи (плановой даты начала
                  работ в модели нет)
                </span>
                <span>Диапазон: {view.rangeStartLabel} — {view.rangeEndLabel}</span>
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
                      <div
                        key={row.id}
                        className="flex items-center justify-between gap-3 text-sm"
                      >
                        <span className="truncate">{row.title}</span>
                        <span className="flex items-center gap-2 text-xs text-muted-foreground">
                          <span>создана {row.startLabel}</span>
                          <Badge variant="outline">
                            {statusLabel(row.status, row.statusRaw)}
                          </Badge>
                        </span>
                      </div>
                    ))}
                  </CardContent>
                </Card>
              )}
            </>
          )}
        </>
      )}
    </div>
  )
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
      <div className="flex items-start gap-2 rounded-md border border-foreground/20 bg-muted/40 px-4 py-3 text-sm">
        <Flag className="mt-0.5 h-4 w-4" />
        <span>
          Критический путь рассчитан по зависимостям задач и выделен{" "}
          <span className="font-bold">жирным</span>.
        </span>
      </div>
    )
  }
  return (
    <div
      className="flex items-start gap-2 rounded-md border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-900"
      role="status"
    >
      <AlertTriangle className="mt-0.5 h-4 w-4 flex-shrink-0" />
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
          bar.isOverdue ? "bg-red-600 text-white" : "bg-slate-400 text-white",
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
          <span className="absolute -top-4 left-0 whitespace-nowrap text-[10px] font-semibold text-red-700">
            просрочено
          </span>
        )}
      </div>
    </div>
  )
}

function statusLabel(status: string | null, statusRaw: string | null): string {
  if (status === null) {
    return statusRaw ? `не распознан (${statusRaw})` : "не распознан"
  }
  return TASK_STATUS_LABELS[status as TaskStatus] ?? status
}
