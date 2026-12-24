import { useEffect, useState, type ReactNode } from "react"
import { Link, useParams, useSearchParams } from "react-router-dom"
import { useQuery } from "@tanstack/react-query"
import {
  Archive,
  ArrowLeft,
  CircleCheck,
  CircleDashed,
  CircleSlash,
  CircleX,
  Clock,
  LoaderCircle,
  TriangleAlert,
} from "lucide-react"
import { Badge } from "@/components/ui/badge"
import { Button, buttonVariants } from "@/components/ui/button"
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
import { CardSkeleton } from "@/components/CardSkeleton"
import { ChartSkeleton } from "@/components/ChartSkeleton"
import { ConfirmDialog } from "@/components/ConfirmDialog"
import { EmptyState } from "@/components/EmptyState"
import { ErrorState } from "@/components/ErrorState"
import { StatusBadge, type StatusTone } from "@/components/StatusBadge"
import { useToast } from "@/components/ToastHost"
import { BurnupChart } from "@/components/BurnupChart"
import { IncrementStatusBadge } from "@/components/IncrementStatusBadge"
import { ManagementDecisionPanel } from "@/components/ManagementDecisionPanel"
import { canManageDecisionTransitions } from "@/lib/managementActions"
import { PresentationOutcomesPanel } from "@/components/PresentationOutcomesPanel"
import { SpineHealthPanel } from "@/components/SpineHealthPanel"
import { useAuth } from "@/auth/AuthContext"
import { API_ERROR_MESSAGES, toApiError } from "@/lib/apiError"
import { cn } from "@/lib/utils"
import {
  MILESTONE_TYPE_TONE,
  RELEASE_STAGE_STATUS_TONE,
  SECTION_STATE_TONE,
  sectionIsMissing,
  uncoveredSectionTone,
} from "@/lib/statusTones"
import { formatIsoDate } from "@/api/rfiApi"
import {
  type K4CycleRow,
  type K4SpeedSummary,
  type K5Summary,
  type PullContract,
  type ReleaseStageStatus,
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
  PRESENTATION_OUTCOME_LABELS,
  RELEASE_STAGE_STATUS_LABELS,
  SECTION_STATE_LABELS,
  SEVERITY_LABELS,
  STAGE_TYPE_LABELS,
  dictionaryLabel,
} from "@/api/spineDictionary"
import {
  usePullContract,
  useReleaseStageOverview,
  useSyncStage,
} from "@/hooks/useReleaseStage"
import { projectsApi } from "@/api/projectsApi"

const PULL_CONTRACTS: PullContract[] = ["K3", "K4", "K5"]

/** Иконки семи тонов: бейдж всегда «иконка + текст» (Спека §4.5, ТЗ §8.1.2). */
const TONE_ICONS: Record<StatusTone, ReactNode> = {
  wait: <CircleDashed />,
  progress: <LoaderCircle />,
  review: <Clock />,
  attention: <TriangleAlert />,
  done: <CircleCheck />,
  closed: <CircleSlash />,
  canceled: <CircleX />,
}

/** Иконки статуса этапа — те же, что в хабе проекта (ProjectPage). */
const RELEASE_STAGE_STATUS_ICONS: Record<ReleaseStageStatus, ReactNode> = {
  plan: <Clock />,
  in_progress: <LoaderCircle />,
  accepted: <CircleCheck />,
  closed: <Archive />,
  cancelled: <CircleX />,
}

/** Диагностика ошибки запроса: HTTP-код + человеческий `detail` (Спека §4.7). */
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
 * Человеческий текст ошибки мутации (ТЗ §7.6, Спека §6.1).
 *
 * `422` разбирается по `detail[]` (Спека §4.3): сообщения полей называются
 * явно, иначе показывалось бы общее «ошибка запроса». Внутренние UUID
 * скрыты, как и в остальных текстах этапа (план 5.3 §0 п. 4).
 */
function mutationErrorText(error: unknown): string {
  const apiErr = toApiError(error)
  if (apiErr.status === 422) {
    const issues = apiErr.fields
      .map((issue) =>
        issue.field ? `${issue.field}: ${issue.message}` : issue.message,
      )
      .filter((text) => Boolean(text))
    const tail = issues.join("; ") || apiErr.detail
    return tail
      ? `${API_ERROR_MESSAGES.validation}: ${hideUuids(tail)}`
      : API_ERROR_MESSAGES.validation
  }
  return hideUuids(describeApiError(error))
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
            <p className="text-body text-muted-foreground">
              Ограничение не задано — поле области в СОД не отправляется.
              Пустой выбор означает «все разделы», а не «выпускаем ничего».
            </p>
          </>
        ) : (
          <>
            <div className="flex flex-wrap items-center gap-1">
              {codes.map((code) => (
                <Badge key={code} variant="secondary">
                  {code}
                </Badge>
              ))}
            </div>
            <p className="text-body text-muted-foreground">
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
  const [searchParams] = useSearchParams()
  // G-F05: точечные переходы сквозного следа к решению/плану/строке состава.
  const focusedDecisionId = searchParams.get("decision")
  const focusedPlanId = searchParams.get("plan")
  const focusedBacklogId = searchParams.get("backlog")
  const toast = useToast()
  const { user } = useAuth()
  // Действия спайна «вниз» — только ГИП/ADMIN (API.md §21d, ТЗ §6.9):
  // OBSERVER и остальные роли изменяющих кнопок не видят. Сверено с backend
  // `require_gip_or_admin`: роль GIP или ADMIN (легаси-флаг прав не даёт).
  const canManageSpine = canManageDecisionTransitions(user?.role)
  const {
    data: overview,
    isPending,
    isError,
    error,
    refetch,
  } = useReleaseStageOverview(stageId!)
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

  // G-F05: переход по ссылке ?backlog=<id> — скролл к строке состава работ,
  // на которую ссылается строка плана реализации.
  useEffect(() => {
    if (!focusedBacklogId || !overview) return
    document
      .getElementById(`backlog-${focusedBacklogId}`)
      ?.scrollIntoView({ behavior: "smooth", block: "center" })
  }, [focusedBacklogId, overview])

  // Отказ СОД по К2 — отдельный канал и отдельный тон: он не «успех» и не
  // «сбой связи» (аудит Г9, m2). В Г11 для этого класса исходов уже заведено
  // предупреждение, здесь тот же принцип.
  const [refusalText, setRefusalText] = useState<string | null>(null)
  const [syncConfirmOpen, setSyncConfirmOpen] = useState(false)

  const backLink = (
    <Link
      to={`/projects/${projectId}`}
      aria-label="Назад к проекту"
      className={buttonVariants({ variant: "ghost", size: "icon" })}
    >
      <ArrowLeft aria-hidden="true" />
    </Link>
  )

  const handleSync = async () => {
    if (!canManageSpine || syncStage.isPending) return
    setRefusalText(null)
    try {
      const result = await syncStage.mutateAsync({
        contracts: ["K1", "K2"],
        goal_candidate: null,
        force: false,
      })
      const description =
        `Статус: ${result.status}` +
        (result.diagnostics.length > 0
          ? `. Диагностика: ${result.diagnostics.join("; ")}`
          : "")
      if (result.status === "failed") {
        toast.error("Синхронизация (К1/К2) не выполнена", description)
      } else {
        toast.success("Синхронизация (К1/К2) выполнена", description)
      }
    } catch (err) {
      // `409` по К2 — не сбой связи и не «ошибка запроса»: СОД ответил
      // отказом, и причин у этого кода несколько (Г9, §8). Показываем
      // текст СОД **как есть**: список кодов в нём уже полный, второй раз
      // его дописывать не нужно (аудит Г9, m1).
      const refusal = sectionScopeRefusal(err)
      if (refusal) {
        setRefusalText(refusal.message)
      } else {
        toast.error("Синхронизация (К1/К2) не выполнена", mutationErrorText(err))
      }
    } finally {
      setSyncConfirmOpen(false)
    }
  }

  const handlePull = async (contract: PullContract) => {
    if (!canManageSpine || pullContract.isPending) return
    setRefusalText(null)
    try {
      const result = await pullContract.mutateAsync(contract)
      // `not_ready`/`partial` — не успех: тон ошибки, причина — в тексте.
      if (result.status === "ok" || result.status === "duplicate") {
        toast.success(`Обновление ${contract}`, pullNotice(result))
      } else {
        toast.error(`Обновление ${contract}: данные неполные`, pullNotice(result))
      }
    } catch (err) {
      // `422` отказа pull приходит телом с `diagnostics` (без `detail`):
      // сообщения СОД показываются как есть.
      const diagnostics = pullRejectionDiagnostics(err)
      if (diagnostics) {
        toast.error(
          `Обновление ${contract}: отказ`,
          diagnostics.length > 0
            ? diagnostics.join("; ")
            : "причина в ответе СОД",
        )
        return
      }
      toast.error(`Обновление ${contract} не выполнено`, mutationErrorText(err))
    }
  }

  if (isPending) {
    return (
      <div className="space-y-4" aria-busy="true">
        {backLink}
        <CardSkeleton count={1} />
        <ChartSkeleton />
      </div>
    )
  }

  if (isError || !overview) {
    const stageError = isError ? toApiError(error) : null
    const notFound = !isError || stageError?.status === 404
    const forbidden = stageError?.status === 403
    const message = forbidden
      ? "Нет доступа к этапу"
      : notFound
        ? "Этап не найден"
        : "Не удалось загрузить этап"
    return (
      <div className="space-y-4">
        {backLink}
        <ErrorState
          message={message}
          detail={apiErrorDetail(error)}
          onRetry={
            notFound || forbidden
              ? undefined
              : () => {
                  void refetch()
                }
          }
          action={
            <Link
              to={`/projects/${projectId}`}
              className={buttonVariants({ variant: "outline", size: "sm" })}
            >
              К проекту
            </Link>
          }
        />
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
  // Пустой этап: ни снимков, ни вех, ни состава, ни предъявлений — это не
  // «всё хорошо», а отсутствие данных К3/К4/К5 (Спека §10, «Этап без данных»).
  const hasStageData =
    progress.length > 0 ||
    milestones.length > 0 ||
    backlog_items.length > 0 ||
    presentations.length > 0

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start gap-3">
        {backLink}
        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-display break-words">{stage.name}</h1>
            <StatusBadge
              tone={RELEASE_STAGE_STATUS_TONE[stage.status] ?? "wait"}
              icon={
                RELEASE_STAGE_STATUS_ICONS[stage.status] ?? <CircleDashed />
              }
              label={dictionaryLabel(RELEASE_STAGE_STATUS_LABELS, stage.status)}
            />
          </div>
          <p className="text-body text-muted-foreground">
            Этап проекта · {dictionaryLabel(STAGE_TYPE_LABELS, stage.stage)} ·{" "}
            {formatIsoDate(stage.planned_start_date)} —{" "}
            {formatIsoDate(stage.planned_end_date)}
          </p>
        </div>
      </div>

      {refusalText && (
        // Отказ СОД по К2: причина названа ответом, действие зависит от неё —
        // поэтому не «успех» и не «сбой запроса» (они уходят тостами).
        <Alert variant="destructive">
          <AlertDescription>{refusalText}</AlertDescription>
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
          {canManageSpine ? (
            <>
              <Button
                onClick={() => setSyncConfirmOpen(true)}
                disabled={syncStage.isPending}
              >
                {syncStage.isPending
                  ? "Синхронизация..."
                  : "Синхронизировать (К1/К2)"}
              </Button>
              <span className="ml-2 text-body text-muted-foreground">
                Обновить из СОД:
              </span>
              {PULL_CONTRACTS.map((contract) => (
                <Button
                  key={contract}
                  variant="outline"
                  size="sm"
                  disabled={pullPending}
                  onClick={() => {
                    void handlePull(contract)
                  }}
                >
                  {pullPending ? "Обновление..." : contract}
                </Button>
              ))}
            </>
          ) : (
            <p className="text-body text-muted-foreground">
              Действия спайна доступны только ГИПу и администратору.
            </p>
          )}
        </CardContent>
      </Card>

      <SectionScopeCard sectionCodes={stage.section_codes ?? []} />

      {!hasStageData ? (
        <EmptyState
          icon={<CircleDashed />}
          title="Этап без данных К3/К4/К5"
          hint="Снимков СОД по этапу пока нет: синхронизируйте этап и запросите К3/К4/К5. До этого показывать нечего."
          action={
            canManageSpine ? (
              <Button onClick={() => setSyncConfirmOpen(true)}>
                Синхронизировать (К1/К2)
              </Button>
            ) : undefined
          }
        />
      ) : (
        <>
      {k4NoticeTitle ? (
        <div className="rounded-md border border-dashed bg-muted/40 p-4 text-body">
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
            <p className="mt-1 text-caption text-muted-foreground">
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
          <CardContent className="space-y-2 text-body">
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
                <span className="ml-2 rounded border px-1 text-caption text-muted-foreground">
                  приближение
                </span>
              ) : null}
              <span className="ml-4 text-muted-foreground">
                на принятый цикл: {formatHours(k4HoursPerCycle)}
              </span>
            </div>
            {k4Declared.length ? (
              <p className="text-caption text-muted-foreground">
                СОД не отдаёт: {k4Declared.join(", ")}
              </p>
            ) : null}
            {/* База расчёта обязана быть видна и у полного снимка: блок оговорки
                рисуется только при `partial`/`empty` (§4.3 п. 4, аудит S-2). */}
            {k4Completeness?.basis ? (
              <p className="text-caption text-muted-foreground">
                Основание чисел: {k4Completeness.basis}
              </p>
            ) : null}
            {/* Нет не-ядерных групп данных без строки `not_implemented[]` —
                это не «всё хорошо»: пробел назван текстом причины (аудит I-2). */}
            {k4DataState === "complete" && k4Completeness?.missing?.length ? (
              <p className="text-caption text-muted-foreground">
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
                          <span className="ml-2 text-caption text-muted-foreground">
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
            <p className="text-heading tabular-nums">
              {formatIsoDate(latestK4?.forecast_acceptance_date ?? null)}
            </p>
            <p className="text-caption text-muted-foreground">источник: СОД (К4)</p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Принято нормо-часов</CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-heading tabular-nums">
              {formatHours(normAccepted)}{" "}
              <span className="text-body text-muted-foreground">
                из {formatHours(normTotal)}
              </span>
            </p>
            <p className="text-caption text-muted-foreground">факт СОД (К4)</p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Отклонение от плана</CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-heading tabular-nums">
              {formatHours(deviationHours)} ч
            </p>
            <p className="text-caption text-muted-foreground">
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
                className="flex items-center justify-between text-body"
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
          <p className="text-heading tabular-nums">
            Всего: {allRemarks.length}
            <span className="ml-2 text-body font-normal text-muted-foreground">
              (по severity)
            </span>
          </p>
          {severityCounts.map(({ severity, count }) => (
            <div
              key={severity}
              className="flex items-center justify-between text-body"
            >
              <span className="text-muted-foreground">
                {dictionaryLabel(SEVERITY_LABELS, severity)}
              </span>
              <span className="font-medium">{count}</span>
            </div>
          ))}
          <div className="mt-2 border-t pt-2 text-caption text-muted-foreground">
            Исходы:{" "}
            {outcomeCounts
              .map(
                ({ outcome, count }) =>
                  `${PRESENTATION_OUTCOME_LABELS[outcome]} — ${count}`,
              )
              .join(" · ")}
          </div>
          {k5WithoutOutcome !== null ? (
            <div className="mt-1 text-caption text-muted-foreground">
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
        <CardContent className="space-y-2 text-body">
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
                const tone = uncoveredSectionTone(state)
                return (
                  <li key={code} className="flex items-center gap-1">
                    <StatusBadge
                      tone={tone}
                      icon={TONE_ICONS[tone]}
                      label={code}
                    />
                    {isMissing && (
                      <span className="text-caption text-muted-foreground">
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
              <p className="text-caption text-muted-foreground">
                Состояние разделов области по снимку К3 (§5.8.1):
              </p>
              <ul className="flex flex-wrap gap-x-3 gap-y-1">
                {nonActiveStateRows.map((row) => (
                  <li key={row.code} className="flex items-center gap-1">
                    <StatusBadge
                      tone={SECTION_STATE_TONE[row.section_state] ?? "wait"}
                      icon={
                        TONE_ICONS[SECTION_STATE_TONE[row.section_state] ?? "wait"]
                      }
                      label={row.code}
                      title={
                        SECTION_STATE_LABELS[row.section_state] ??
                        `неизвестное состояние «${row.section_state}»`
                      }
                    />
                    <span className="text-caption text-muted-foreground">
                      {SECTION_STATE_LABELS[row.section_state] ??
                        `неизвестное состояние «${row.section_state}» (сохранено как есть)`}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {coverageSnapshot && (coverageSnapshot.out_of_scope_waves ?? 0) > 0 && (
            <p className="text-caption text-muted-foreground">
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
            <p className="py-4 text-center text-body text-muted-foreground">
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
                    <StatusBadge
                      tone={MILESTONE_TYPE_TONE[milestone.milestone_type] ?? "wait"}
                      icon={
                        TONE_ICONS[
                          MILESTONE_TYPE_TONE[milestone.milestone_type] ?? "wait"
                        ]
                      }
                      label={dictionaryLabel(
                        MILESTONE_TYPE_LABELS,
                        milestone.milestone_type,
                      )}
                    />
                    <span>{milestone.formulation}</span>
                  </div>
                  <span className="text-body text-muted-foreground">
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
            <p className="py-4 text-center text-body text-muted-foreground">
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
                    id={`backlog-${item.id}`}
                    className={cn(
                      item.rfi_sla_overdue && "bg-status-attention-subtle",
                      focusedBacklogId === item.id && "ring-2 ring-primary",
                    )}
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
                        <StatusBadge
                          tone="attention"
                          icon={<TriangleAlert />}
                          label="Просрочен"
                        />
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
        </>
      )}

      <ManagementDecisionPanel
        projectId={projectId!}
        stageId={stageId!}
        canWrite={canManageSpine}
        focusedDecisionId={focusedDecisionId}
        focusedPlanId={focusedPlanId}
        backlogItems={backlog_items}
      />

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

      <p className="text-caption text-muted-foreground">
        Снимки К3/К4/К5 — факты СОД; последний принятый снимок:{" "}
        {latestK4 ? formatDateTime(latestK4.received_at) : "—"}
      </p>

      <ConfirmDialog
        open={syncConfirmOpen}
        title={`Синхронизировать этап «${stage.name}» (К1/К2)?`}
        description="Состав работ (К1) и календарь этапа (К2) уйдут в СОД. Отправляются оба контракта; отказ СОД по области этапа вернёт причину на экран."
        confirmLabel="Синхронизировать"
        pending={syncStage.isPending}
        onConfirm={() => {
          void handleSync()
        }}
        onCancel={() => {
          if (!syncStage.isPending) setSyncConfirmOpen(false)
        }}
      />
    </div>
  )
}
