import type { ReactNode } from "react"
import { Link, useParams } from "react-router-dom"
import { useQueries, useQuery } from "@tanstack/react-query"
import {
  ArrowLeft,
  CircleCheck,
  CircleDashed,
  CircleX,
  Clock,
  Layers,
  MessageSquare,
  Send,
  TriangleAlert,
} from "lucide-react"
import { buttonVariants } from "@/components/ui/button"
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { CardSkeleton } from "@/components/CardSkeleton"
import { DeadlineStageCard } from "@/components/DeadlineStageCard"
import { EmptyState } from "@/components/EmptyState"
import { ErrorState } from "@/components/ErrorState"
import { StatusBadge } from "@/components/StatusBadge"
import { projectsApi } from "@/api/projectsApi"
import { releaseStageApi } from "@/api/releaseStageApi"
import {
  RFI_STATE_LABELS,
  formatIsoDate,
  type RfiState,
} from "@/api/rfiApi"
import { useRfiAgentOverdue } from "@/hooks/useRfiAgent"
import { useRfis } from "@/hooks/useRfis"
import { useReleaseStages } from "@/hooks/useReleaseStage"
import { toApiError } from "@/lib/apiError"
import {
  NO_DATA_LABEL,
  classifyRfiDeadlines,
  formatOverdueDays,
  sortOverdueRfis,
  summarizeStageDeadlines,
  todayIso,
} from "@/lib/deadlineDashboard"
import { RFI_STATE_TONE } from "@/lib/statusTones"

/** Иконки статуса RFI — как в хабе проекта (иконка + текст, не только цвет). */
const RFI_STATUS_ICONS: Record<RfiState, ReactNode> = {
  open: <CircleDashed />,
  sent: <Send />,
  answered: <MessageSquare />,
  registered: <CircleCheck />,
  closed: <CircleX />,
  escalated: <TriangleAlert />,
}

/** Диагностика ошибки запроса: HTTP-код + человеческий `detail`. */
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

interface KpiCardProps {
  label: string
  value: string
  hint: string
  attention?: boolean
}

/** Сводная карточка-счётчик: число только из загруженного источника. */
function KpiCard({ label, value, hint, attention = false }: KpiCardProps) {
  return (
    <Card>
      <CardHeader className="gap-1 pb-2">
        <CardDescription>{label}</CardDescription>
        <CardTitle className="text-heading tabular-nums">
          {attention ? (
            <span className="inline-flex items-center gap-2 text-status-attention-on">
              <TriangleAlert
                aria-hidden="true"
                className="size-5 text-status-attention"
              />
              {value}
            </span>
          ) : (
            value
          )}
        </CardTitle>
      </CardHeader>
      <CardContent>
        <p className="text-caption text-muted-foreground">{hint}</p>
      </CardContent>
    </Card>
  )
}

/**
 * G-F09: дашборд «Что горит» (ТЗ 8.0 §3.6 Т5, §5.4; план G-F09).
 *
 * Только фактические данные существующих API ГИП:
 * - `GET /api/agents/rfi/overdue` — просроченные RFI (проекция агента RFI);
 * - `GET /api/projects/{id}/rfis` — ближайшие сроки RFI (сегодня / неделя);
 * - `GET /api/release-stages` + `GET /api/release-stages/{id}/overview` —
 *   сроки и вехи этапа, факты К4 (принято/всего нормо-часов, прогноз
 *   приёмки СОД, скорость по циклам, burn-up по разделам), RFI-SLA состава.
 *
 * Чего API не отдаёт (отдельное поле «готовность», чтение К6, ИИ-прогноз) —
 * не рисуется: блок «Границы данных дашборда» называет это прямо, а пустые
 * поля показываются как «нет данных», не нулём.
 */
export function DeadlineDashboardPage() {
  const { id: projectId } = useParams<{ id: string }>()
  const pid = projectId ?? ""
  const today = todayIso()

  const { data: project } = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => projectsApi.getById(projectId!),
    enabled: !!projectId,
  })

  const overdueQuery = useRfiAgentOverdue(pid)
  const rfisQuery = useRfis(pid)
  const stagesQuery = useReleaseStages(pid)

  const stages = stagesQuery.data ?? []
  const overviewQueries = useQueries({
    queries: stages.map((stage) => ({
      queryKey: ["release-stage", stage.id],
      queryFn: () => releaseStageApi.fetchOverview(stage.id),
    })),
  })

  const overdueRfis = sortOverdueRfis(overdueQuery.data ?? [])
  const rfiBuckets = classifyRfiDeadlines(rfisQuery.data ?? [], today)
  const upcomingRfis = [
    ...rfiBuckets.today.map((rfi) => ({ rfi, when: "today" as const })),
    ...rfiBuckets.thisWeek.map((rfi) => ({ rfi, when: "week" as const })),
  ]

  const milestonesState: "pending" | "error" | "ready" = stagesQuery.isPending
    ? "pending"
    : stagesQuery.isError
      ? "error"
      : overviewQueries.some((query) => query.isPending)
        ? "pending"
        : overviewQueries.some((query) => query.isError)
          ? "error"
          : "ready"
  const overdueMilestonesCount =
    milestonesState === "ready"
      ? overviewQueries.reduce(
          (total, query) =>
            total +
            (query.data
              ? summarizeStageDeadlines(query.data, today).overdueMilestones
                  .length
              : 0),
          0,
        )
      : 0

  const rfisHref = `/projects/${pid}/rfis`
  const projectHref = `/projects/${pid}`
  const rfiAnchor = (rfiId: string) => `${rfisHref}#rfi-${rfiId}`

  const kpiFromQuery = (
    state: "pending" | "error" | "ready",
    count: number,
  ): string =>
    state === "pending" ? "…" : state === "error" ? NO_DATA_LABEL : String(count)

  const overdueState = overdueQuery.isPending
    ? "pending"
    : overdueQuery.isError
      ? "error"
      : "ready"
  const rfisState = rfisQuery.isPending
    ? "pending"
    : rfisQuery.isError
      ? "error"
      : "ready"

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start gap-3">
        <Link
          to={projectHref}
          aria-label="Назад к проекту"
          className={buttonVariants({ variant: "ghost", size: "icon" })}
        >
          <ArrowLeft aria-hidden="true" />
        </Link>
        <div className="min-w-0 flex-1 space-y-1">
          <h1 className="text-display break-words">Что горит</h1>
          <p className="text-body break-words text-muted-foreground">
            Просроченные RFI, сроки релиз-этапов, готовность и прогноз приёмки
            по фактическим данным
            {project ? (
              <>
                {" "}
                · проект{" "}
                <span className="text-foreground">{project.name}</span>
              </>
            ) : null}
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-4">
        <KpiCard
          label="Просроченные RFI"
          value={kpiFromQuery(overdueState, overdueRfis.length)}
          hint="Срок истёк, состояние не терминальное (проекция агента RFI)."
          attention={overdueState === "ready" && overdueRfis.length > 0}
        />
        <KpiCard
          label="RFI сегодня"
          value={kpiFromQuery(rfisState, rfiBuckets.today.length)}
          hint="Срок наступает сегодня."
          attention={rfisState === "ready" && rfiBuckets.today.length > 0}
        />
        <KpiCard
          label="RFI на этой неделе"
          value={kpiFromQuery(rfisState, rfiBuckets.thisWeek.length)}
          hint="Срок после сегодня и до воскресенья включительно."
        />
        <KpiCard
          label="Просроченные вехи этапов"
          value={kpiFromQuery(milestonesState, overdueMilestonesCount)}
          hint="Плановый срок вехи в прошлом, факта выполнения нет."
          attention={milestonesState === "ready" && overdueMilestonesCount > 0}
        />
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Просроченные RFI</CardTitle>
          <CardDescription>
            Проекция агента RFI: срок rfi_due_date истёк, состояние не
            терминальное (закрыт, отвечен, зарегистрирован, эскалирован — не
            просрочены)
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          {overdueQuery.isPending ? (
            <CardSkeleton count={1} />
          ) : overdueQuery.isError ? (
            <ErrorState
              message="Не удалось загрузить просроченные RFI"
              detail={apiErrorDetail(overdueQuery.error)}
              onRetry={() => {
                void overdueQuery.refetch()
              }}
            />
          ) : overdueRfis.length === 0 ? (
            <EmptyState
              icon={<CircleCheck />}
              title="Просроченных RFI нет"
              hint="По проекции агента RFI у проекта нет RFI с истёкшим сроком среди незакрытых состояний."
            />
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>RFI</TableHead>
                  <TableHead>Срок</TableHead>
                  <TableHead>Просрочка</TableHead>
                  <TableHead>Состояние</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {overdueRfis.map((rfi) => {
                  const overdueText = formatOverdueDays(rfi.rfi_due_date, today)
                  return (
                    <TableRow key={rfi.id}>
                      <TableCell className="font-medium">
                        <Link
                          to={rfiAnchor(rfi.id)}
                          className="rounded-sm text-primary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:shadow-ring"
                        >
                          {rfi.title}
                        </Link>
                      </TableCell>
                      <TableCell className="tabular-nums">
                        {formatIsoDate(rfi.rfi_due_date)}
                      </TableCell>
                      <TableCell>
                        <span className="inline-flex items-center gap-1 font-medium text-status-attention-on">
                          <TriangleAlert
                            aria-hidden="true"
                            className="size-3.5 text-status-attention"
                          />
                          {overdueText
                            ? `просрочен ${overdueText}`
                            : "срок истёк"}
                        </span>
                      </TableCell>
                      <TableCell>
                        {rfi.rfi_state ? (
                          <StatusBadge
                            tone={RFI_STATE_TONE[rfi.rfi_state] ?? "wait"}
                            icon={
                              RFI_STATUS_ICONS[rfi.rfi_state] ?? (
                                <CircleDashed />
                              )
                            }
                            label={
                              RFI_STATE_LABELS[rfi.rfi_state] ?? rfi.rfi_state
                            }
                          />
                        ) : (
                          NO_DATA_LABEL
                        )}
                      </TableCell>
                    </TableRow>
                  )
                })}
              </TableBody>
            </Table>
          )}
          <p className="text-caption text-muted-foreground">
            Источник: проекция агента RFI проекта.{" "}
            <Link
              to={rfisHref}
              className="rounded-sm text-primary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:shadow-ring"
            >
              Открыть реестр RFI
            </Link>
          </p>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Ближайшие сроки RFI</CardTitle>
          <CardDescription>
            Сегодня и до конца текущей недели (воскресенье) по реестру RFI
            проекта; просроченные, терминальные и RFI без срока не входят
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          {rfisQuery.isPending ? (
            <CardSkeleton count={1} />
          ) : rfisQuery.isError ? (
            <ErrorState
              message="Не удалось загрузить сроки RFI"
              detail={apiErrorDetail(rfisQuery.error)}
              onRetry={() => {
                void rfisQuery.refetch()
              }}
            />
          ) : upcomingRfis.length === 0 ? (
            <EmptyState
              icon={<Clock />}
              title="Ближайших сроков RFI нет"
              hint="На сегодня и до конца текущей недели сроков RFI по реестру проекта нет."
            />
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>RFI</TableHead>
                  <TableHead>Срок</TableHead>
                  <TableHead>Когда</TableHead>
                  <TableHead>Состояние</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {upcomingRfis.map(({ rfi, when }) => (
                  <TableRow key={rfi.id}>
                    <TableCell className="font-medium">
                      <Link
                        to={rfiAnchor(rfi.id)}
                        className="rounded-sm text-primary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:shadow-ring"
                      >
                        {rfi.title}
                      </Link>
                    </TableCell>
                    <TableCell className="tabular-nums">
                      {formatIsoDate(rfi.rfi_due_date)}
                    </TableCell>
                    <TableCell>
                      <StatusBadge
                        tone={when === "today" ? "review" : "wait"}
                        icon={<Clock />}
                        label={
                          when === "today"
                            ? "сегодня"
                            : "на этой неделе"
                        }
                      />
                    </TableCell>
                    <TableCell>
                      <StatusBadge
                        tone={RFI_STATE_TONE[rfi.rfi_state] ?? "wait"}
                        icon={RFI_STATUS_ICONS[rfi.rfi_state] ?? <CircleDashed />}
                        label={
                          RFI_STATE_LABELS[rfi.rfi_state] ?? rfi.rfi_state
                        }
                      />
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      <section className="space-y-4" aria-labelledby="deadline-stages-heading">
        <div className="space-y-1">
          <h2 id="deadline-stages-heading" className="text-heading">
            Релиз-этапы: сроки, готовность, прогноз
          </h2>
          <p className="text-body text-muted-foreground">
            Факты СОД по обзору этапа: вехи и плановые сроки, принятые
            нормо-часы и прогноз приёмки (К4), скорость по циклам, burn-up по
            разделам, просроченные RFI-SLA элементов состава
          </p>
        </div>

        {stagesQuery.isPending ? (
          <CardSkeleton count={2} />
        ) : stagesQuery.isError ? (
          <ErrorState
            message="Не удалось загрузить релиз-этапы"
            detail={apiErrorDetail(stagesQuery.error)}
            onRetry={() => {
              void stagesQuery.refetch()
            }}
          />
        ) : stages.length === 0 ? (
          <EmptyState
            icon={<Layers />}
            title="Релиз-этапов пока нет"
            hint="Когда проект разобьют на релиз-этапы, здесь появятся их сроки, готовность по К4 и прогноз приёмки из фактов СОД."
            action={
              <Link
                to={projectHref}
                className={buttonVariants({ variant: "outline", size: "sm" })}
              >
                К проекту
              </Link>
            }
          />
        ) : (
          <div className="space-y-4">
            {stages.map((stage, index) => {
              const query = overviewQueries[index]
              if (!query || query.isPending) {
                return (
                  <CardSkeleton key={stage.id} count={1} />
                )
              }
              if (query.isError || !query.data) {
                return (
                  <ErrorState
                    key={stage.id}
                    message={`Не удалось загрузить этап «${stage.name}»`}
                    detail={
                      query.isError ? apiErrorDetail(query.error) : undefined
                    }
                    onRetry={() => {
                      void query.refetch()
                    }}
                  />
                )
              }
              return (
                <DeadlineStageCard
                  key={stage.id}
                  projectId={pid}
                  overview={query.data}
                  today={today}
                />
              )
            })}
          </div>
        )}
      </section>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">
            Границы данных дашборда
          </CardTitle>
          <CardDescription>
            Чего API ГИП не отдаёт и что здесь не рассчитывается
          </CardDescription>
        </CardHeader>
        <CardContent>
          <ul className="list-disc space-y-2 pl-5 text-body text-muted-foreground">
            <li>
              <span className="font-medium text-foreground">
                Готовность отдельным полем не отдаётся.
              </span>{" "}
              В карточках этапов показана только расчётная доля принятых
              нормо-часов от общего объёма по факту К4. Если СОД не прислал
              числа, снимок пуст или не реализован — «нет данных», а не 0%.
            </li>
            <li>
              <span className="font-medium text-foreground">
                К6 «срез производства» не отдаётся.
              </span>{" "}
              Чтения срезов К6 в API ГИП нет — скорость и готовность по К6 не
              строятся.
            </li>
            <li>
              <span className="font-medium text-foreground">
                ИИ-прогноз не формируется.
              </span>{" "}
              Дата прогноза приёмки — только факт СОД из снимка К4; при
              отсутствии — «нет данных».
            </li>
          </ul>
        </CardContent>
      </Card>
    </div>
  )
}
