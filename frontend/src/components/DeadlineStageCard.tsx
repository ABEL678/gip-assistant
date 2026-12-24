import type { ReactNode } from "react"
import { Link } from "react-router-dom"
import {
  Archive,
  ArrowRight,
  CircleCheck,
  CircleDashed,
  CircleX,
  Clock,
  LoaderCircle,
  TriangleAlert,
} from "lucide-react"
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
import { StatusBadge, type StatusTone } from "@/components/StatusBadge"
import {
  MILESTONE_TYPE_LABELS,
  RELEASE_STAGE_STATUS_LABELS,
  STAGE_TYPE_LABELS,
  dictionaryLabel,
} from "@/api/spineDictionary"
import {
  type ReleaseStageOverview,
  type ReleaseStageStatus,
} from "@/api/releaseStageApi"
import { formatIsoDate } from "@/api/rfiApi"
import { RELEASE_STAGE_STATUS_TONE } from "@/lib/statusTones"
import {
  type MilestoneDeadlineState,
  formatHoursOrNoData,
  formatPercentOrNoData,
  summarizeStageDeadlines,
} from "@/lib/deadlineDashboard"

/** Иконки статуса этапа — те же, что в хабе проекта и на странице этапа. */
const RELEASE_STAGE_STATUS_ICONS: Record<ReleaseStageStatus, ReactNode> = {
  plan: <Clock />,
  in_progress: <LoaderCircle />,
  accepted: <CircleCheck />,
  closed: <Archive />,
  cancelled: <CircleX />,
}

/**
 * Статус срока вехи: всегда иконка + текст (не только цвет), ТЗ §8.1.2.
 * `done` — факт `actual_date`; `overdue` — план в прошлом без факта.
 */
const MILESTONE_STATE_META: Record<
  MilestoneDeadlineState,
  { tone: StatusTone; icon: ReactNode; label: string }
> = {
  overdue: { tone: "attention", icon: <TriangleAlert />, label: "срок истёк" },
  today: { tone: "review", icon: <Clock />, label: "срок сегодня" },
  planned: { tone: "wait", icon: <Clock />, label: "запланирована" },
  done: { tone: "done", icon: <CircleCheck />, label: "выполнена" },
  "no-plan": {
    tone: "wait",
    icon: <CircleDashed />,
    label: "нет плановой даты",
  },
}

function formatDateTime(value: string | null | undefined): string | null {
  if (!value) return null
  return `${formatIsoDate(value.slice(0, 10))} ${value.slice(11, 16)}`.trim()
}

interface MetricProps {
  label: string
  value: ReactNode
  detail: ReactNode
  valueTitle?: string
}

function Metric({ label, value, detail, valueTitle }: MetricProps) {
  return (
    <div className="rounded-lg border border-line p-3">
      <dt className="text-caption text-muted-foreground">{label}</dt>
      <dd className="mt-1 space-y-1">
        <p
          className="break-words text-heading tabular-nums"
          title={valueTitle}
        >
          {value}
        </p>
        <div className="text-caption text-muted-foreground">{detail}</div>
      </dd>
    </div>
  )
}

export interface DeadlineStageCardProps {
  projectId: string
  overview: ReleaseStageOverview
  /** Локальная дата `YYYY-MM-DD` — для сроков вех. */
  today: string
}

/**
 * G-F09: карточка релиз-этапа на дашборде «Что горит».
 *
 * Показывает только то, что реально отдал API обзора этапа: плановые сроки
 * и вехи, факты К4 (принято/всего нормо-часов, прогноз приёмки СОД, скорость
 * по циклам, burn-up по разделам), просроченные RFI-SLA элементов состава и
 * диагностику. Чего нет — подписано «нет данных»; пустой снимок К4 не
 * превращается в нули; ИИ-прогноз не рисуется.
 */
export function DeadlineStageCard({
  projectId,
  overview,
  today,
}: DeadlineStageCardProps) {
  const stage = overview.stage
  const summary = summarizeStageDeadlines(overview, today)
  const stageHref = `/projects/${projectId}/stages/${stage.id}`
  const snapshotReceivedAt = formatDateTime(
    summary.k4Snapshot?.received_at ?? null,
  )
  const forecastGeneratedAt = formatDateTime(summary.forecastGeneratedAt)

  const speedValue =
    summary.cyclesTotal === null && summary.cyclesAccepted === null
      ? "нет данных"
      : `${formatHoursOrNoData(summary.cyclesAccepted)} из ${formatHoursOrNoData(summary.cyclesTotal)}`
  const speedDetail = !summary.hasSpeedSummary
    ? "СОД не прислал сводку скорости К4"
    : `нормо-часов на принятый цикл: ${formatHoursOrNoData(summary.hoursPerAcceptedCycle)}`
  const speedApproxNote = summary.approximation
    ? "приближение СОД — не принятые нормо-часы"
    : null

  const deviationValue =
    summary.deviationHours === null
      ? "нет данных"
      : `${formatHoursOrNoData(summary.deviationHours)} ч`
  const deviationDetail =
    summary.deviationDays === null
      ? "дни: нет данных"
      : `дни: ${formatHoursOrNoData(summary.deviationDays)}`

  return (
    <Card>
      <CardHeader className="gap-2">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="min-w-0 space-y-1">
            <CardTitle className="break-words text-base">
              <Link
                to={stageHref}
                className="rounded-sm underline-offset-4 hover:underline focus-visible:outline-none focus-visible:shadow-ring"
              >
                {stage.name}
              </Link>
            </CardTitle>
            <CardDescription>
              {dictionaryLabel(STAGE_TYPE_LABELS, stage.stage)} · План:{" "}
              {formatIsoDate(stage.planned_start_date)} —{" "}
              {formatIsoDate(stage.planned_end_date)}
            </CardDescription>
          </div>
          <StatusBadge
            tone={RELEASE_STAGE_STATUS_TONE[stage.status] ?? "wait"}
            icon={
              RELEASE_STAGE_STATUS_ICONS[stage.status] ?? <CircleDashed />
            }
            label={dictionaryLabel(RELEASE_STAGE_STATUS_LABELS, stage.status)}
          />
        </div>
      </CardHeader>

      <CardContent className="space-y-4">
        {summary.k4NoticeTitle ? (
          <div className="rounded-md border border-dashed bg-muted/40 p-3 text-body">
            <p className="font-medium">{summary.k4NoticeTitle}</p>
            {summary.k4NoticeReason ? (
              <p className="mt-1 text-muted-foreground">
                {summary.k4NoticeReason}
              </p>
            ) : null}
            {summary.k4MissingGroups.length > 0 ? (
              <p className="mt-1 text-caption text-muted-foreground">
                Нет групп данных: {summary.k4MissingGroups.join(", ")}
              </p>
            ) : null}
          </div>
        ) : null}

        <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <Metric
            label="Готовность по К4 — расчёт"
            value={
              summary.readinessPercent === null
                ? "нет данных"
                : formatPercentOrNoData(summary.readinessPercent)
            }
            detail={summary.readinessDetail}
            valueTitle="Доля принятых нормо-часов от общего объёма по факту К4. Отдельного поля «готовность» API не отдаёт."
          />
          <Metric
            label="Прогноз приёмки"
            value={
              summary.forecastDate
                ? formatIsoDate(summary.forecastDate)
                : "нет данных"
            }
            detail={
              <>
                {summary.forecastDetail}
                {forecastGeneratedAt ? (
                  <> · сформирован {forecastGeneratedAt}</>
                ) : null}
              </>
            }
          />
          <Metric
            label="Скорость по циклам (К4)"
            value={
              <>
                {speedValue}
                {summary.approximation && speedValue !== "нет данных" ? (
                  <span className="ml-2 rounded border px-1 text-caption font-normal text-muted-foreground">
                    приближение
                  </span>
                ) : null}
              </>
            }
            detail={
              <>
                {speedDetail}
                <span className="block">
                  комплектов принято:{" "}
                  {formatHoursOrNoData(summary.acceptedIncrementsCount)} из{" "}
                  {formatHoursOrNoData(summary.incrementsCount)}
                </span>
                {speedApproxNote ? (
                  <span className="block">{speedApproxNote}</span>
                ) : null}
              </>
            }
            valueTitle="Циклов с приёмкой из общего числа циклов по сводке К4 (summary)"
          />
          <Metric
            label="Отклонение от плана (К4)"
            value={deviationValue}
            detail={deviationDetail}
          />
        </dl>

        {summary.notImplementedFields.length > 0 ? (
          <p className="text-caption text-muted-foreground">
            СОД не отдаёт: {summary.notImplementedFields.join(", ")}
          </p>
        ) : null}
        {summary.basis ? (
          <p className="text-caption text-muted-foreground">
            Основание чисел: {summary.basis}
          </p>
        ) : null}

        <div className="space-y-2">
          <h3 className="text-body font-medium">
            Burn-up приёмки по разделам (К4)
          </h3>
          {summary.burnupNote ? (
            <p className="text-body text-muted-foreground">
              {summary.burnupNote}
            </p>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Раздел ПП № 87</TableHead>
                  <TableHead>Принято нормо-часов</TableHead>
                  <TableHead>Всего нормо-часов</TableHead>
                  <TableHead>Доля</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {summary.burnup.map((row) => (
                  <TableRow key={row.sectionCode}>
                    <TableCell className="font-medium">
                      {row.sectionCode}
                    </TableCell>
                    <TableCell className="tabular-nums">
                      {formatHoursOrNoData(row.acceptedHours)}
                    </TableCell>
                    <TableCell className="tabular-nums">
                      {formatHoursOrNoData(row.totalHours)}
                    </TableCell>
                    <TableCell className="tabular-nums">
                      {formatPercentOrNoData(row.percent)}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
          {snapshotReceivedAt ? (
            <p className="text-caption text-muted-foreground">
              Последний снимок К4 получен: {snapshotReceivedAt}
            </p>
          ) : null}
        </div>

        <div className="space-y-2">
          <h3 className="text-body font-medium">Вехи этапа</h3>
          {summary.overdueMilestones.length > 0 ? (
            <p className="inline-flex items-center gap-1 text-body font-medium text-status-attention-on">
              <TriangleAlert
                aria-hidden="true"
                className="size-4 text-status-attention"
              />
              Просрочено вех: {summary.overdueMilestones.length}
            </p>
          ) : null}
          {summary.milestones.length === 0 ? (
            <p className="text-body text-muted-foreground">
              Вехи этапа не заданы — нет данных.
            </p>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Веха</TableHead>
                  <TableHead>Тип</TableHead>
                  <TableHead>Плановая дата</TableHead>
                  <TableHead>Фактическая дата</TableHead>
                  <TableHead>Срок</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {summary.milestones.map((milestone) => {
                  const meta = MILESTONE_STATE_META[milestone.state]
                  return (
                    <TableRow key={milestone.id}>
                      <TableCell className="font-medium">
                        {milestone.formulation}
                      </TableCell>
                      <TableCell>
                        {dictionaryLabel(
                          MILESTONE_TYPE_LABELS,
                          milestone.milestoneType,
                        )}
                      </TableCell>
                      <TableCell className="tabular-nums">
                        {milestone.plannedDate
                          ? formatIsoDate(milestone.plannedDate)
                          : "нет данных"}
                      </TableCell>
                      <TableCell className="tabular-nums">
                        {milestone.actualDate
                          ? formatIsoDate(milestone.actualDate)
                          : "нет данных"}
                      </TableCell>
                      <TableCell>
                        <StatusBadge
                          tone={meta.tone}
                          icon={meta.icon}
                          label={meta.label}
                        />
                      </TableCell>
                    </TableRow>
                  )
                })}
              </TableBody>
            </Table>
          )}
        </div>

        <div className="space-y-1">
          <h3 className="text-body font-medium">
            RFI-SLA элементов состава
          </h3>
          {summary.rfiSlaOverdueItems.length === 0 ? (
            <p className="text-body text-muted-foreground">
              Просроченных RFI-SLA по элементам состава нет.
            </p>
          ) : (
            <>
              <p className="flex items-center gap-1 text-body font-medium text-status-attention-on">
                <TriangleAlert
                  aria-hidden="true"
                  className="size-4 text-status-attention"
                />
                Просрочен SLA у элементов: {summary.rfiSlaOverdueItems.length}
              </p>
              <ul className="list-disc space-y-1 pl-5 text-body">
                {summary.rfiSlaOverdueItems.map((item) => (
                  <li key={item.id}>
                    <Link
                      to={stageHref}
                      className="rounded-sm text-primary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:shadow-ring"
                    >
                      {item.formulation}
                    </Link>
                  </li>
                ))}
              </ul>
            </>
          )}
        </div>

        {summary.diagnostics.length > 0 ? (
          <div className="rounded-md border border-dashed p-3 text-caption text-muted-foreground">
            <p className="font-medium text-foreground">Диагностика этапа</p>
            <ul className="mt-1 list-disc space-y-1 pl-5">
              {summary.diagnostics.map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
          </div>
        ) : null}

        <Link
          to={stageHref}
          className="inline-flex items-center gap-1 rounded-sm text-body font-medium text-primary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:shadow-ring"
        >
          Открыть релиз-этап
          <ArrowRight aria-hidden="true" className="size-4" />
        </Link>
      </CardContent>
    </Card>
  )
}
