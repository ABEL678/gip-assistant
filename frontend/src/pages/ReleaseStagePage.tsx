import { useState } from "react"
import { Link, useParams } from "react-router-dom"
import { useQuery } from "@tanstack/react-query"
import { ArrowLeft } from "lucide-react"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { BurnupChart } from "@/components/BurnupChart"
import { IncrementStatusBadge } from "@/components/IncrementStatusBadge"
import { ManagementDecisionPanel } from "@/components/ManagementDecisionPanel"
import { PresentationOutcomesPanel } from "@/components/PresentationOutcomesPanel"
import { SpineHealthPanel } from "@/components/SpineHealthPanel"
import { formatIsoDate } from "@/api/rfiApi"
import {
  type K4CycleRow,
  type K4SpeedSummary,
  type K5Summary,
  type PullContract,
  type SpinePullResult,
  describeApiError,
  hideUuids,
  sectionScopeRefusal,
  toNumber,
} from "@/api/releaseStageApi"
import {
  BACKLOG_ITEM_STATE_LABELS,
  INCREMENT_STATUS_LABELS,
  INCREMENT_STATUS_ORDER,
  MILESTONE_TYPE_LABELS,
  MILESTONE_TYPE_TONE,
  PRESENTATION_OUTCOME_LABELS,
  RELEASE_STAGE_STATUS_LABELS,
  LEGACY_RELEASE_STAGE_STATUS_TONE,
  SECTION_STATE_LABELS,
  SECTION_STATE_TONE,
  SEVERITY_LABELS,
  STAGE_TYPE_LABELS,
  LEGACY_SPINE_STATUS_CLASSES,
  dictionaryLabel,
  sectionIsMissing,
  uncoveredSectionTone,
} from "@/api/spineDictionary"
import {
  usePullContract,
  useReleaseStageOverview,
  useSyncStage,
} from "@/hooks/useReleaseStage"
import { projectsApi } from "@/api/projectsApi"

const PULL_CONTRACTS: PullContract[] = ["K3", "K4", "K5"]

const SEVERITIES = ["blocking", "major", "minor"] as const

const OUTCOMES = [
  "accepted",
  "accepted_with_remarks",
  "rejected",
] as const

const numberFormat = new Intl.NumberFormat("ru-RU", {
  maximumFractionDigits: 2,
})

function formatHours(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—"
  return numberFormat.format(value)
}

function formatDateTime(value: string | null): string {
  if (!value) return "—"
  return `${formatIsoDate(value.slice(0, 10))} ${value.slice(11, 16)}`.trim()
}

/** Диагностика отказа pull приходит телом 422 без поля `detail`. */
function pullRejectionDiagnostics(error: unknown): string[] | null {
  if (typeof error !== "object" || error === null) return null
  const response = (error as { response?: { data?: unknown } }).response
  const data = response?.data
  if (typeof data !== "object" || data === null) return null
  const diagnostics = (data as { diagnostics?: unknown }).diagnostics
  if (!Array.isArray(diagnostics)) return null
  return diagnostics.map((item) => hideUuids(String(item)))
}

function pullNotice(result: SpinePullResult): string {
  const base =
    `Обновление ${result.contract}: принято ${result.accepted}, ` +
    `дублей ${result.duplicates}`
  // `not_ready`/`partial` — не успех: причина называется первой, иначе пустой
  // конверт читается как «всё хорошо, просто ноль» (аудит 2026-12-15).
  const notReady =
    result.status === "not_ready"
      ? `Данных ${result.contract} в ответе СОД нет. `
      : result.status === "partial"
        ? `Данные ${result.contract} неполные. `
        : ""
  if (result.diagnostics.length === 0) return `${notReady}${base}`
  return `${notReady}${base}. Диагностика: ${result.diagnostics.join("; ")}`
}

/**
 * Область этапа: ограничение части разделов проекта (П5, ред. 2.5 §5.2.1).
 *
 * Пустая область — не «ничего не выпускаем», а «все разделы»: поле в СОД не
 * отправляется. Так и написано человеку рядом с кодами, чтобы ограничение
 * нельзя было прочитать как «этап по всему проекту» или наоборот.
 */
function SectionScopeCard({ sectionCodes }: { sectionCodes: string[] }) {
  const codes = sectionCodes.filter((code) => code.trim().length > 0)
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Область этапа</CardTitle>
        <CardDescription>
          Область — ограничение: этап относится к перечисленным разделам, а не
          ко всему проекту. В СОД уходят только коды разделов, без
          наименований.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-2">
        {codes.length === 0 ? (
          <>
            <p className="font-medium">Все разделы проекта</p>
            <p className="text-sm text-muted-foreground">
              Ограничение не задано — поле области в СОД не отправляется.
              Пустой выбор означает «все разделы», а не «выпускаем ничего».
            </p>
          </>
        ) : (
          <>
            <div className="flex flex-wrap items-center gap-1">
              {codes.map((code) => (
                <Badge key={code} className={LEGACY_SPINE_STATUS_CLASSES.neutral}>
                  {code}
                </Badge>
              ))}
            </div>
            <p className="text-sm text-muted-foreground">
              Этап ограничен этими разделами ({codes.length}). Область меняется
              там, где этап создавался и ведётся: очистка области означает
              «все разделы» — пустая область в СОД не отправляется.
            </p>
          </>
        )}
      </CardContent>
    </Card>
  )
}

export function ReleaseStagePage() {
  const { id: projectId, stageId } = useParams<{
    id: string
    stageId: string
  }>()
  const { data: overview, isLoading, isError, error } = useReleaseStageOverview(
    stageId!,
  )
  // Код проекта нужен pull-триггерам: адрес называет проект
  // (`/spine/projects/{code}/pull/k3`), по нему сервер проверяет членство.
  // Кэш общий с ProjectPage (`queryKey: ["project", id]`) — лишнего запроса нет.
  const { data: project } = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => projectsApi.getById(projectId!),
    enabled: !!projectId,
  })
  const syncStage = useSyncStage(stageId!)
  const pullContract = usePullContract(project?.code ?? "", stageId!)

  const [errorText, setErrorText] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  // Отказ СОД по К2 — отдельный канал и отдельный тон: он не «успех» и не
  // «сбой связи» (аудит Г9, m2). В Г11 для этого класса исходов уже заведено
  // предупреждение, здесь тот же принцип.
  const [refusalText, setRefusalText] = useState<string | null>(null)

  const handleSync = () => {
    setErrorText(null)
    setNotice(null)
    setRefusalText(null)
    syncStage.mutate(
      { contracts: ["K1", "K2"], goal_candidate: null, force: false },
      {
        onSuccess: (result) =>
          setNotice(
            `Синхронизация (К1/К2): ${result.status}` +
              (result.diagnostics.length > 0
                ? `. Диагностика: ${result.diagnostics.join("; ")}`
                : ""),
          ),
        onError: (err) => {
          // `409` по К2 — не сбой связи и не «ошибка запроса»: СОД ответил
          // отказом, и причин у этого кода несколько (Г9, §8). Показываем
          // текст СОД **как есть**: список кодов в нём уже полный, второй раз
          // его дописывать не нужно (аудит Г9, m1).
          const refusal = sectionScopeRefusal(err)
          if (refusal) {
            setRefusalText(refusal.message)
            return
          }
          setErrorText(describeApiError(err))
        },
      },
    )
  }

  const handlePull = (contract: PullContract) => {
    setErrorText(null)
    setNotice(null)
    setRefusalText(null)
    pullContract.mutate(contract, {
      onSuccess: (result) => setNotice(pullNotice(result)),
      onError: (err) => {
        const diagnostics = pullRejectionDiagnostics(err)
        if (diagnostics) {
          setNotice(
            `Обновление ${contract}: отказ` +
              (diagnostics.length > 0 ? ` — ${diagnostics.join("; ")}` : ""),
          )
          return
        }
        setErrorText(describeApiError(err))
      },
    })
  }

  if (isLoading) {
    return <div className="text-muted-foreground">Загрузка этапа...</div>
  }

  if (isError || !overview) {
    return (
      <div className="space-y-4">
        <Alert variant="destructive">
          <AlertDescription>
            {describeApiError(error ?? new Error("Этап не найден"))}
          </AlertDescription>
        </Alert>
        <Link to={`/projects/${projectId}`}>
          <Button variant="outline">← К проекту</Button>
        </Link>
      </div>
    )
  }

  const { stage, milestones, backlog_items, progress, presentations, diagnostics } =
    overview

  const latestK4 = progress
    .filter((item) => item.contract === "K4")
    .sort((a, b) => b.received_at.localeCompare(a.received_at))[0]

  // К4: пустая/частичная панель обязана объяснить причину (дефект «молча
  // пустая панель»). `complete` или отсутствие маркеров — оговорки не нужны.
  const k4Completeness = latestK4?.completeness ?? null
  const k4DataState = latestK4?.data_state ?? null
  const k4NoticeTitle = !latestK4
    ? "Снимок К4 ещё не получен"
    : k4DataState === "not_implemented"
      ? "СОД сообщает, что К4 ещё не реализован"
      : k4DataState === "empty"
        ? "Данных скорости пока нет"
        : k4DataState === "partial"
          ? "Данные К4 неполные"
          : null
  const k4NoticeReason =
    k4Completeness?.reason ??
    (latestK4
      ? null
      : "Запросите К4 у СОД кнопкой выше — до этого показывать нечего.")

  // Снимок К5: состояние полноты конверта (пусто/частично/не реализовано).
  // Панель предъявлений без него показывала бы молчаливую пустоту.
  const latestK5 = progress
    .filter((item) => item.contract === "K5")
    .sort((a, b) => b.received_at.localeCompare(a.received_at))[0]
  const k5DataState = latestK5?.data_state ?? null
  const k5Completeness = latestK5?.completeness ?? null
  // Счётчики К5 ред. 2.7 (§4.2): протоколы без записанного исхода в
  // `presentations[]` не приходят — без счётчика они невидимы (Г-8).
  const k5Summary = (latestK5?.summary ?? null) as K5Summary | null
  const k5WithoutOutcome = k5Summary?.presentations_without_outcome ?? null

  // Сводка скорости К4 ред. 2.7 (§4.1): числа лежат в `summary`/`cycles[]`,
  // и `approximation: true` обязана стоять рядом с числом, а не в стороне.
  const k4Summary = (latestK4?.summary ?? null) as K4SpeedSummary | null
  const k4Cycles: K4CycleRow[] = latestK4?.cycles ?? []
  const k4Declared = latestK4?.not_implemented_fields ?? []
  // Пометка приближения опирается на нормализованный бэкендом признак, а не на
  // строгое `=== true`: СОД мог прислать `"true"` строкой, и тогда бейдж
  // «приближение» скрывался — число выглядело точным (§4.5, аудит S-1).
  const k4Approximate =
    Boolean(k4Summary?.approximation) || Boolean(k4Completeness?.approximation)
  const k4SpeedHours = toNumber(
    k4Summary?.norm_hours_cycles_with_acceptance ?? null,
  )
  const k4HoursPerCycle = toNumber(
    k4Summary?.norm_hours_per_accepted_cycle ?? null,
  )

  // Снимок покрытия разделов (§5.8): у него заполнен `coverage_applied`,
  // в отличие от строк комплектов К3 и снимка К4.
  const coverageSnapshot = progress
    .filter(
      (item) =>
        item.contract === "K3" &&
        item.coverage_applied !== null &&
        item.coverage_applied !== undefined,
    )
    .sort((a, b) => b.received_at.localeCompare(a.received_at))[0]

  const coverageRows = coverageSnapshot?.section_coverage ?? []
  // К3-4 (б): `missing` — раздела нет в составе проекта; показывается отдельно
  // от `archived`, чтобы «архив» не читался как «удалён». Неизвестное значение
  // (терпимость приёма) выводится как есть, без подписи из словаря.
  const nonActiveStateRows = coverageRows.filter(
    (row) => row.section_state !== "active",
  )
  const sectionStateOf = (code: string): string | null =>
    coverageRows.find((row) => row.code === code)?.section_state ?? null

  const normAccepted = latestK4 ? toNumber(latestK4.norm_hours_accepted) : null
  const normTotal = latestK4 ? toNumber(latestK4.norm_hours_total) : null
  const deviationHours =
    latestK4?.plan_deviation_norm_hours === null ||
    latestK4?.plan_deviation_norm_hours === undefined
      ? null
      : toNumber(latestK4.plan_deviation_norm_hours)
  const deviationDays = latestK4?.plan_deviation_days ?? null

  const incrementCounts = INCREMENT_STATUS_ORDER.map((status) => ({
    status,
    count: backlog_items.filter((item) => item.increment_status === status).length,
  }))

  const allRemarks = presentations.flatMap((item) => item.remarks)
  const severityCounts = SEVERITIES.map((severity) => ({
    severity,
    count: allRemarks.filter((remark) => remark.severity === severity).length,
  }))
  const outcomeCounts = OUTCOMES.map((outcome) => ({
    outcome,
    count: presentations.filter((item) => item.outcome === outcome).length,
  }))

  const pullPending = pullContract.isPending

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-4">
        <Link to={`/projects/${projectId}`}>
          <Button variant="ghost" size="icon">
            <ArrowLeft className="h-4 w-4" />
          </Button>
        </Link>
        <div>
          <h1 className="text-2xl font-bold">{stage.name}</h1>
          <p className="text-sm text-muted-foreground">
            Этап проекта · {dictionaryLabel(STAGE_TYPE_LABELS, stage.stage)} ·
            {` ${formatIsoDate(stage.planned_start_date)} — ${formatIsoDate(stage.planned_end_date)}`}
          </p>
        </div>
        <Badge
          className={
            LEGACY_SPINE_STATUS_CLASSES[
              LEGACY_RELEASE_STAGE_STATUS_TONE[stage.status] ?? "neutral"
            ]
          }
        >
          {dictionaryLabel(RELEASE_STAGE_STATUS_LABELS, stage.status)}
        </Badge>
      </div>

      {errorText && (
        <Alert variant="destructive">
          <AlertDescription>{errorText}</AlertDescription>
        </Alert>
      )}
      {refusalText && (
        // Отказ СОД по К2: причина названа ответом, действие зависит от неё —
        // поэтому не «успех» (`notice`) и не «сбой запроса» (`errorText`).
        <Alert variant="destructive">
          <AlertDescription>{refusalText}</AlertDescription>
        </Alert>
      )}
      {notice && (
        <Alert>
          <AlertDescription>{notice}</AlertDescription>
        </Alert>
      )}

      <Card>
        <CardHeader>
          <CardTitle>Действия по этапу</CardTitle>
          <CardDescription>
            Синхронизация вниз (К1/К2) и обновление фактов из СОД (К3/К4/К5)
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-wrap items-center gap-2">
          <Button onClick={handleSync} disabled={syncStage.isPending}>
            {syncStage.isPending ? "Синхронизация..." : "Синхронизировать (К1/К2)"}
          </Button>
          <span className="ml-2 text-sm text-muted-foreground">
            Обновить из СОД:
          </span>
          {PULL_CONTRACTS.map((contract) => (
            <Button
              key={contract}
              variant="outline"
              size="sm"
              disabled={pullPending}
              onClick={() => handlePull(contract)}
            >
              {pullPending ? "Обновление..." : contract}
            </Button>
          ))}
        </CardContent>
      </Card>

      <SectionScopeCard sectionCodes={stage.section_codes ?? []} />

      {k4NoticeTitle ? (
        <div className="rounded-md border border-dashed bg-muted/40 p-4 text-sm">
          <p className="font-medium">{k4NoticeTitle}</p>
          {k4NoticeReason ? (
            <p className="mt-1 text-muted-foreground">{k4NoticeReason}</p>
          ) : null}
          {k4Completeness?.approximation ? (
            <p className="mt-1 text-muted-foreground">
              Оговорка СОД: {k4Completeness.approximation}
            </p>
          ) : null}
          {k4Completeness?.basis ? (
            <p className="mt-1 text-muted-foreground">
              Основание чисел: {k4Completeness.basis}
            </p>
          ) : null}
          {k4DataState === "partial" && k4Completeness?.missing?.length ? (
            <p className="mt-1 text-xs text-muted-foreground">
              Нет групп данных: {k4Completeness.missing.join(", ")}
            </p>
          ) : null}
        </div>
      ) : null}

      {k4Summary || k4Cycles.length ? (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Скорость по циклам (К4)</CardTitle>
            <CardDescription>
              Сводка этапа из конверта СОД ред. 2.7: нормо-часы циклов,
              в которых есть приёмка
              {k4Approximate
                ? " — это приближение, а не принятые нормо-часы"
                : ""}
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-2 text-sm">
            <div className="flex flex-wrap gap-x-6 gap-y-1">
              <span>
                Циклов: {k4Summary?.cycles_total ?? "—"}
                <span className="text-muted-foreground">
                  {" "}
                  (с приёмкой: {k4Summary?.cycles_accepted ?? "—"})
                </span>
              </span>
              <span>
                Комплектов: {k4Summary?.increments_count ?? "—"}
                <span className="text-muted-foreground">
                  {" "}
                  (принято: {k4Summary?.accepted_increments_count ?? "—"})
                </span>
              </span>
              <span>
                Вне этапа циклов: {k4Summary?.unassigned_cycles ?? "—"}
              </span>
            </div>
            <div>
              Нормо-часы циклов с приёмкой:{" "}
              <span className="font-medium">{formatHours(k4SpeedHours)}</span>
              {k4Approximate ? (
                <span className="ml-2 rounded border px-1 text-xs text-muted-foreground">
                  приближение
                </span>
              ) : null}
              <span className="ml-4 text-muted-foreground">
                на принятый цикл: {formatHours(k4HoursPerCycle)}
              </span>
            </div>
            {k4Declared.length ? (
              <p className="text-xs text-muted-foreground">
                СОД не отдаёт: {k4Declared.join(", ")}
              </p>
            ) : null}
            {/* База расчёта обязана быть видна и у полного снимка: блок оговорки
                рисуется только при `partial`/`empty` (§4.3 п. 4, аудит S-2). */}
            {k4Completeness?.basis ? (
              <p className="text-xs text-muted-foreground">
                Основание чисел: {k4Completeness.basis}
              </p>
            ) : null}
            {/* Нет не-ядерных групп данных без строки `not_implemented[]` —
                это не «всё хорошо»: пробел назван текстом причины (аудит I-2). */}
            {k4DataState === "complete" && k4Completeness?.missing?.length ? (
              <p className="text-xs text-muted-foreground">
                Нет групп данных: {k4Completeness.missing.join(", ")}
              </p>
            ) : null}
            {k4Cycles.length ? (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Цикл</TableHead>
                    <TableHead>Состояние</TableHead>
                    <TableHead>Комплектов</TableHead>
                    <TableHead>Заданий с оценкой</TableHead>
                    <TableHead>Нормо-часы</TableHead>
                    <TableHead>Вклад в скорость</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {k4Cycles.map((cycle) => (
                    <TableRow
                      key={`${cycle.wave_id ?? "x"}-${cycle.wave_number ?? "y"}`}
                    >
                      <TableCell>{cycle.wave_number ?? "—"}</TableCell>
                      <TableCell>
                        {cycle.wave_status ?? "—"}
                        {cycle.is_accepted ? (
                          <span className="ml-2 text-xs text-muted-foreground">
                            принят
                          </span>
                        ) : null}
                      </TableCell>
                      <TableCell>
                        {cycle.increments_count ?? "—"}
                        <span className="text-muted-foreground">
                          {" "}
                          / принято {cycle.accepted_increments_count ?? "—"}
                        </span>
                      </TableCell>
                      {/* «Оценок не заводили» и «оценки нулевые» различаются
                          парой `tasks_count` + `norm_hours` (§4.5). */}
                      <TableCell>{cycle.tasks_count ?? "—"}</TableCell>
                      <TableCell>
                        {cycle.tasks_count === 0
                          ? "оценок не заведено"
                          : formatHours(toNumber(cycle.norm_hours ?? null))}
                      </TableCell>
                      <TableCell>
                        {formatHours(
                          toNumber(
                            cycle.norm_hours_cycles_with_acceptance ?? null,
                          ),
                        )}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            ) : null}
          </CardContent>
        </Card>
      ) : null}

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-4">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Прогноз приёмки</CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-xl font-semibold">
              {formatIsoDate(latestK4?.forecast_acceptance_date ?? null)}
            </p>
            <p className="text-xs text-muted-foreground">источник: СОД (К4)</p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Принято нормо-часов</CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-xl font-semibold">
              {formatHours(normAccepted)}{" "}
              <span className="text-sm text-muted-foreground">
                из {formatHours(normTotal)}
              </span>
            </p>
            <p className="text-xs text-muted-foreground">факт СОД (К4)</p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Отклонение от плана</CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-xl font-semibold">
              {formatHours(deviationHours)} ч
            </p>
            <p className="text-xs text-muted-foreground">
              {deviationDays === null ? "дни: —" : `дни: ${deviationDays}`}
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Комплекты</CardTitle>
          </CardHeader>
          <CardContent className="space-y-1">
            {incrementCounts.map(({ status, count }) => (
              <div
                key={status}
                className="flex items-center justify-between text-sm"
              >
                <span className="text-muted-foreground">
                  {INCREMENT_STATUS_LABELS[status]}
                </span>
                <span className="font-medium">{count}</span>
              </div>
            ))}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Замечания предъявлений</CardTitle>
        </CardHeader>
        <CardContent className="space-y-1">
          <p className="text-xl font-semibold">
            Всего: {allRemarks.length}
            <span className="ml-2 text-sm font-normal text-muted-foreground">
              (по severity)
            </span>
          </p>
          {severityCounts.map(({ severity, count }) => (
            <div
              key={severity}
              className="flex items-center justify-between text-sm"
            >
              <span className="text-muted-foreground">
                {dictionaryLabel(SEVERITY_LABELS, severity)}
              </span>
              <span className="font-medium">{count}</span>
            </div>
          ))}
          <div className="mt-2 border-t pt-2 text-xs text-muted-foreground">
            Исходы:{" "}
            {outcomeCounts
              .map(
                ({ outcome, count }) =>
                  `${PRESENTATION_OUTCOME_LABELS[outcome]} — ${count}`,
              )
              .join(" · ")}
          </div>
          {k5WithoutOutcome !== null ? (
            <div className="mt-1 text-xs text-muted-foreground">
              Протоколов без записанных исходов (на согласовании):{" "}
              {k5WithoutOutcome}
              {k5Summary?.presentations_total !== null &&
              k5Summary?.presentations_total !== undefined
                ? ` из ${k5Summary.presentations_total}`
                : ""}
            </div>
          ) : null}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Burn-up приёмки</CardTitle>
          <CardDescription>
            Нормо-часы по разделам ПП № 87 на снимках К4; прогноз — факт СОД
          </CardDescription>
        </CardHeader>
        <CardContent>
          <BurnupChart progress={progress} />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Разделы в области этапа без покрытия</CardTitle>
          <CardDescription>
            Отчёт СОД в снимке К3 (контракт §5.8): разделы, объявленные в
            этапе, под которые в этом выпуске не отгружается ничего
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-2 text-sm">
          {!coverageSnapshot ? (
            <p className="text-muted-foreground">
              Снимок покрытия не получен: выполните приём К3.
            </p>
          ) : coverageSnapshot.coverage_applied === false ? (
            <p className="text-muted-foreground">
              Область не ограничена, покрытие не считается: у этапа не задан
              перечень разделов.
            </p>
          ) : (coverageSnapshot.uncovered_sections ?? []).length === 0 ? (
            <p className="text-muted-foreground">
              Все разделы области покрыты выпуском.
            </p>
          ) : (
            <ul className="flex flex-wrap gap-2">
              {coverageSnapshot.uncovered_sections.map((code) => {
                const state = sectionStateOf(code)
                const isMissing = sectionIsMissing(state)
                return (
                  <li key={code} className="flex items-center gap-1">
                    <Badge
                      className={
                        LEGACY_SPINE_STATUS_CLASSES[uncoveredSectionTone(state)]
                      }
                    >
                      {code}
                    </Badge>
                    {isMissing && (
                      <span className="text-xs text-muted-foreground">
                        {SECTION_STATE_LABELS.missing}
                      </span>
                    )}
                  </li>
                )
              })}
            </ul>
          )}
          {nonActiveStateRows.length > 0 && (
            <div className="space-y-1 border-t pt-2">
              <p className="text-xs text-muted-foreground">
                Состояние разделов области по снимку К3 (§5.8.1):
              </p>
              <ul className="flex flex-wrap gap-x-3 gap-y-1">
                {nonActiveStateRows.map((row) => (
                  <li key={row.code} className="flex items-center gap-1">
                    <Badge
                      className={
                        LEGACY_SPINE_STATUS_CLASSES[
                          SECTION_STATE_TONE[row.section_state] ?? "neutral"
                        ]
                      }
                    >
                      {row.code}
                    </Badge>
                    <span className="text-xs text-muted-foreground">
                      {SECTION_STATE_LABELS[row.section_state] ??
                        `неизвестное состояние «${row.section_state}» (сохранено как есть)`}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {coverageSnapshot && (coverageSnapshot.out_of_scope_waves ?? 0) > 0 && (
            <p className="text-xs text-muted-foreground">
              Циклов этапа вне объявленной области:{" "}
              {coverageSnapshot.out_of_scope_waves} — не отвязаны, показаны
              отдельно (§5.3.1)
            </p>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Вехи приёмки</CardTitle>
        </CardHeader>
        <CardContent>
          {milestones.length === 0 ? (
            <p className="py-4 text-center text-sm text-muted-foreground">
              Вех пока нет
            </p>
          ) : (
            <ul className="divide-y">
              {milestones.map((milestone) => (
                <li
                  key={milestone.id}
                  className="flex flex-wrap items-center justify-between gap-2 py-2"
                >
                  <div className="flex items-center gap-2">
                    <Badge
                      className={
                        LEGACY_SPINE_STATUS_CLASSES[
                          MILESTONE_TYPE_TONE[milestone.milestone_type] ?? "neutral"
                        ]
                      }
                    >
                      {dictionaryLabel(
                        MILESTONE_TYPE_LABELS,
                        milestone.milestone_type,
                      )}
                    </Badge>
                    <span>{milestone.formulation}</span>
                  </div>
                  <span className="text-sm text-muted-foreground">
                    План: {formatIsoDate(milestone.planned_date)} · Факт:{" "}
                    {formatIsoDate(milestone.actual_date)}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Элементы состава работ</CardTitle>
          <CardDescription>
            Статус комплекта из К3, замечания и просроченный RFI-SLA
          </CardDescription>
        </CardHeader>
        <CardContent>
          {backlog_items.length === 0 ? (
            <p className="py-4 text-center text-sm text-muted-foreground">
              Элементов состава пока нет
            </p>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>№</TableHead>
                  <TableHead>Формулировка</TableHead>
                  <TableHead>Раздел</TableHead>
                  <TableHead>Оценка, ч</TableHead>
                  <TableHead>Состояние</TableHead>
                  <TableHead>Статус комплекта</TableHead>
                  <TableHead>RFI-SLA</TableHead>
                  <TableHead>Замечания</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {backlog_items.map((item, index) => (
                  <TableRow
                    key={item.id}
                    className={item.rfi_sla_overdue ? "bg-red-50" : undefined}
                  >
                    <TableCell>{index + 1}</TableCell>
                    <TableCell className="max-w-[28rem] truncate">
                      {item.formulation}
                    </TableCell>
                    <TableCell>{item.section_code}</TableCell>
                    <TableCell>
                      {formatHours(toNumber(item.estimate_norm_hours))}
                    </TableCell>
                    <TableCell>
                      {dictionaryLabel(BACKLOG_ITEM_STATE_LABELS, item.state)}
                    </TableCell>
                    <TableCell>
                      <IncrementStatusBadge status={item.increment_status} />
                    </TableCell>
                    <TableCell>
                      {item.rfi_sla_overdue ? (
                        <Badge className={LEGACY_SPINE_STATUS_CLASSES.danger}>
                          Просрочен
                        </Badge>
                      ) : (
                        <span className="text-muted-foreground">—</span>
                      )}
                    </TableCell>
                    <TableCell>
                      {item.remarks_count ? item.remarks_count : "—"}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      <PresentationOutcomesPanel
        presentations={presentations}
        dataState={k5DataState}
        completeness={k5Completeness}
      />

      <ManagementDecisionPanel stageId={stageId!} />

      <SpineHealthPanel />

      {diagnostics.length > 0 && (
        <Alert>
          <AlertTitle>Диагностика обзора</AlertTitle>
          <AlertDescription>
            <ul className="list-disc pl-4">
              {diagnostics.map((item, index) => (
                <li key={`${index}-${item}`}>{hideUuids(item)}</li>
              ))}
            </ul>
          </AlertDescription>
        </Alert>
      )}

      <p className="text-xs text-muted-foreground">
        Снимки К3/К4/К5 — факты СОД; последний принятый снимок:{" "}
        {latestK4 ? formatDateTime(latestK4.received_at) : "—"}
      </p>
    </div>
  )
}
