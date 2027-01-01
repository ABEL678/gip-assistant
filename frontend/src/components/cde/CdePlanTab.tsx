import { useMemo, useRef, useState } from "react"
import { Cell, Pie, PieChart, ResponsiveContainer } from "recharts"
import { Download, RefreshCw, Trash2, Upload } from "lucide-react"
import {
  cdeApi,
  type CdePlanItem,
  type CdePlanQuery,
  type CdePlanTotals,
} from "@/api/cdeApi"
import {
  useCdePlanClear,
  useCdePlanDueDates,
  useCdePlanOverview,
  useCdePlanSheets,
  useCdePlanUploadDrawings,
  useCdePlanUploadKits,
  useCdePlanUploadLog,
} from "@/hooks/useCde"
import {
  formatCount,
  kitsDonutSegments,
  sheetsDonutSegments,
  filenameFromDisposition,
  type DonutSegment,
} from "@/lib/cdePlan"
import { toApiError } from "@/lib/apiError"
import type { CdeFilterState } from "@/lib/cdeFilters"
import { useToast } from "@/components/ToastHost"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { Input } from "@/components/ui/input"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import { Skeleton } from "@/components/ui/skeleton"
import { EmptyState } from "@/components/EmptyState"
import { ErrorState } from "@/components/ErrorState"

/**
 * Вкладка «План выдачи комплектов» (этап 7).
 *
 * Загрузка ведомостей (шаблоны + файлы + журнал), общая таблица комплектов
 * со статусами и редактируемым сроком готовности, бублики «всего/план»,
 * детальный план по листам за период с выгрузкой в Excel и «Обновить
 * статусы» во внешнем Excel. Все цифры и страницы считает сервер.
 */

const ALL = "__all__"

const SHEET_COLUMNS = [
  "Дисциплина",
  "Раздел",
  "Комплект(ы)",
  "Номер листа",
  "Шифр листа",
  "Наименование листа",
  "Плановая дата",
  "Фактическая дата",
  "Статус выдачи",
  "В ведомости",
  "Статус листа в Витро",
] as const

function saveBlob(blob: Blob, filename: string | null, fallback: string) {
  const url = URL.createObjectURL(blob)
  const a = document.createElement("a")
  a.href = url
  a.download = filename || fallback
  document.body.appendChild(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(url)
}

function Donut({
  title,
  segments,
  total,
}: {
  title: string
  segments: DonutSegment[]
  total: number
}) {
  const nonZero = segments.filter((s) => s.value > 0)
  return (
    <div className="flex items-center gap-4">
      <div className="relative h-32 w-32 shrink-0">
        {nonZero.length === 0 ? (
          <div className="flex h-full w-full items-center justify-center rounded-full border border-line text-caption text-muted-foreground">
            нет данных
          </div>
        ) : (
          <>
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={nonZero}
                  dataKey="value"
                  nameKey="name"
                  innerRadius={40}
                  outerRadius={62}
                  paddingAngle={1}
                  isAnimationActive={false}
                >
                  {nonZero.map((s) => (
                    <Cell key={s.name} fill={s.color} />
                  ))}
                </Pie>
              </PieChart>
            </ResponsiveContainer>
            <div className="pointer-events-none absolute inset-0 flex items-center justify-center text-body font-semibold tabular-nums">
              {formatCount(total)}
            </div>
          </>
        )}
      </div>
      <div className="space-y-1 text-body">
        <div className="font-medium">{title}</div>
        {segments.map((s) => (
          <div key={s.name} className="flex items-center gap-2">
            <span
              aria-hidden="true"
              className="inline-block size-2.5 rounded-full"
              style={{ backgroundColor: s.color }}
            />
            <span className="text-muted-foreground">{s.name}</span>
            <span className="font-medium tabular-nums">{formatCount(s.value)}</span>
          </div>
        ))}
      </div>
    </div>
  )
}

function DueDateCell({
  code,
  dueDate,
  disabled,
  onSave,
}: {
  code: string
  dueDate: string | null
  disabled: boolean
  onSave: (code: string, value: string | null) => void
}) {
  // Родитель задаёт key по сохранённой дате — после сохранения поле
  // перемонтируется со свежим значением без useEffect.
  const [value, setValue] = useState(dueDate ?? "")

  return (
    <Input
      type="date"
      aria-label={`Срок готовности ${code}`}
      value={value}
      disabled={disabled}
      onChange={(e) => setValue(e.target.value)}
      onBlur={() => {
        const next = value || null
        const prev = dueDate || null
        if (next !== prev) onSave(code, next)
      }}
      className="h-7 min-w-[140px]"
    />
  )
}

function OverviewTable({
  items,
  allowWrite,
  onSaveDueDate,
}: {
  items: CdePlanItem[]
  allowWrite: boolean
  onSaveDueDate: (code: string, value: string | null) => void
}) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-body" data-testid="plan-overview-table">
        <thead>
          <tr className="border-b text-left text-caption text-muted-foreground">
            <th className="py-1 pr-4">Шифр комплекта</th>
            <th className="py-1 pr-4">Наименование</th>
            <th className="py-1 pr-4">Дисциплина</th>
            <th className="py-1 pr-4">Раздел</th>
            <th className="py-1 pr-4">Общий статус</th>
            <th className="py-1 pr-4 text-right">Листов в Витро</th>
            <th className="py-1 pr-4 text-right">Листов (план)</th>
            <th className="py-1">Срок готовности</th>
          </tr>
        </thead>
        <tbody>
          {items.map((row, idx) => {
            if (row.kind === "group") {
              return (
                <tr key={`g-${idx}`} className="bg-muted/50 font-medium">
                  <td className="py-1 pr-4" colSpan={4}>
                    {row.code} · {row.name}
                  </td>
                  <td className="py-1 pr-4" />
                  <td className="py-1 pr-4 text-right tabular-nums">
                    {formatCount(row.sheets_vitro)}
                  </td>
                  <td className="py-1 pr-4 text-right tabular-nums">
                    {formatCount(row.sheets_plan)}
                  </td>
                  <td className="py-1" />
                </tr>
              )
            }
            if (row.kind === "total") {
              return (
                <tr key={`t-${idx}`} className="border-t font-semibold">
                  <td className="py-1 pr-4">{row.code}</td>
                  <td className="py-1 pr-4" colSpan={3}>
                    {row.name}
                  </td>
                  <td className="py-1 pr-4" />
                  <td className="py-1 pr-4 text-right tabular-nums">
                    {formatCount(row.sheets_vitro)}
                  </td>
                  <td className="py-1 pr-4 text-right tabular-nums">
                    {formatCount(row.sheets_plan)}
                  </td>
                  <td className="py-1" />
                </tr>
              )
            }
            return (
              <tr key={row.code} className="border-b border-hairline last:border-0">
                <td className="py-1 pr-4 font-medium">{row.code}</td>
                <td className="py-1 pr-4">{row.name || "—"}</td>
                <td className="py-1 pr-4">{row.discipline || "—"}</td>
                <td className="py-1 pr-4">{row.section || "—"}</td>
                <td className="py-1 pr-4">
                  <Badge variant={row.in_vitro ? "secondary" : "outline"}>
                    {row.status || "—"}
                  </Badge>
                </td>
                <td className="py-1 pr-4 text-right tabular-nums">
                  {formatCount(row.sheets_vitro)}
                </td>
                <td className="py-1 pr-4 text-right tabular-nums">
                  {formatCount(row.sheets_plan)}
                </td>
                <td className="py-1">
                  <DueDateCell
                    key={`${row.code}-${row.due_date ?? ""}`}
                    code={row.code}
                    dueDate={row.due_date}
                    disabled={!allowWrite || row.status === "Только в Витро"}
                    onSave={onSaveDueDate}
                  />
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

function PlanUploadLogCard({ projectId }: { projectId: string }) {
  const query = useCdePlanUploadLog(projectId, 30)
  return (
    <Card>
      <CardHeader>
        <CardTitle>Журнал загрузок плана</CardTitle>
        <CardDescription>
          Сохранение ведомостей и очистка плана; предупреждения парсера — отдельные
          строки.
        </CardDescription>
      </CardHeader>
      <CardContent>
        {query.isPending ? (
          <Skeleton className="h-20 w-full" />
        ) : query.isError ? (
          <ErrorState
            message={toApiError(query.error).detail ?? "Не удалось загрузить журнал"}
            onRetry={() => void query.refetch()}
          />
        ) : query.data.items.length === 0 ? (
          <EmptyState title="Журнал пуст" hint="Ведомости плана ещё не загружались." />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-body">
              <thead>
                <tr className="border-b text-left text-caption text-muted-foreground">
                  <th className="py-1 pr-4">Дата</th>
                  <th className="py-1 pr-4">Тип</th>
                  <th className="py-1 pr-4">Файл</th>
                  <th className="py-1 pr-4 text-right">Строк</th>
                  <th className="py-1 pr-4">Статус</th>
                  <th className="py-1">Сообщение</th>
                </tr>
              </thead>
              <tbody>
                {query.data.items.map((entry, idx) => (
                  <tr key={entry.id ?? idx} className="border-b border-hairline last:border-0">
                    <td className="py-1 pr-4 tabular-nums">
                      {(entry.uploaded_at ?? "").replace("T", " ").slice(0, 19) || "—"}
                    </td>
                    <td className="py-1 pr-4">{entry.kind ?? "—"}</td>
                    <td className="py-1 pr-4">{entry.filename ?? "—"}</td>
                    <td className="py-1 pr-4 text-right tabular-nums">
                      {entry.rows ?? "—"}
                    </td>
                    <td className="py-1 pr-4">
                      <Badge variant={entry.status === "OK" ? "secondary" : "destructive"}>
                        {entry.status}
                      </Badge>
                    </td>
                    <td className="py-1">{entry.message ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </CardContent>
    </Card>
  )
}

export interface CdePlanTabProps {
  projectId: string
  filters: CdeFilterState
  allowWrite: boolean
}

export function CdePlanTab({ projectId, filters, allowWrite }: CdePlanTabProps) {
  const toast = useToast()
  const [kitStatus, setKitStatus] = useState("")
  const [onlyDated, setOnlyDated] = useState(false)
  const [dateFrom, setDateFrom] = useState("")
  const [dateTo, setDateTo] = useState("")
  const [replace, setReplace] = useState(false)
  const [defaultKit, setDefaultKit] = useState("")
  const [kitsFiles, setKitsFiles] = useState<File[]>([])
  const [drawingFiles, setDrawingFiles] = useState<File[]>([])
  const [statusFile, setStatusFile] = useState<File | null>(null)
  const [warnings, setWarnings] = useState<string[]>([])
  const kitsInputRef = useRef<HTMLInputElement | null>(null)
  const drawingsInputRef = useRef<HTMLInputElement | null>(null)
  const statusInputRef = useRef<HTMLInputElement | null>(null)

  const query: CdePlanQuery = useMemo(
    () => ({
      discipline: filters.discipline ? [filters.discipline] : undefined,
      section: filters.section ? [filters.section] : undefined,
      location: filters.location ? [filters.location] : undefined,
      complex: filters.complex ? [filters.complex] : undefined,
      marka: filters.marka || undefined,
      kit_status: kitStatus ? [kitStatus] : undefined,
      only_dated: onlyDated || undefined,
      date_from: dateFrom || undefined,
      date_to: dateTo || undefined,
    }),
    [filters, kitStatus, onlyDated, dateFrom, dateTo],
  )

  const overview = useCdePlanOverview(projectId, query)
  const sheets = useCdePlanSheets(projectId, query)
  const uploadKits = useCdePlanUploadKits(projectId)
  const uploadDrawings = useCdePlanUploadDrawings(projectId)
  const dueDates = useCdePlanDueDates(projectId)
  const clearPlan = useCdePlanClear(projectId)

  const downloadTemplate = async (kind: "kits" | "drawings") => {
    try {
      const res = await cdeApi.downloadPlanTemplate(projectId, kind)
      saveBlob(
        res.blob,
        filenameFromDisposition(res.filename),
        kind === "kits"
          ? "Шаблон_Ведомость_основных_комплектов.xlsx"
          : "Шаблон_Ведомость_чертежей.xlsx",
      )
    } catch (err) {
      toast.error("Не удалось скачать шаблон", toApiError(err).detail ?? undefined)
    }
  }

  const runUploadKits = () => {
    if (kitsFiles.length === 0 || !allowWrite) return
    uploadKits.mutate(
      { files: kitsFiles, replace },
      {
        onSuccess: (res) => {
          setWarnings(res.warnings ?? [])
          toast.success(
            `Ведомость комплектов загружена: ${res.saved} строк` +
              (res.removed ? `, удалено устаревших: ${res.removed}` : ""),
          )
          setKitsFiles([])
          if (kitsInputRef.current) kitsInputRef.current.value = ""
        },
        onError: (err) =>
          toast.error(
            "Ведомость отклонена",
            toApiError(err).detail ?? "Проверьте формат файла",
          ),
      },
    )
  }

  const runUploadDrawings = () => {
    if (drawingFiles.length === 0 || !allowWrite) return
    uploadDrawings.mutate(
      { files: drawingFiles, defaultKit },
      {
        onSuccess: (res) => {
          setWarnings(res.warnings ?? [])
          toast.success(`Ведомости чертежей загружены: ${res.saved} листов`)
          setDrawingFiles([])
          if (drawingsInputRef.current) drawingsInputRef.current.value = ""
        },
        onError: (err) =>
          toast.error(
            "Ведомость отклонена",
            toApiError(err).detail ?? "Проверьте формат файла",
          ),
      },
    )
  }

  const runClear = () => {
    if (!allowWrite) return
    if (!window.confirm("Очистить план выдачи (комплекты и чертежи)?")) return
    clearPlan.mutate(undefined, {
      onSuccess: () => toast.success("План выдачи очищен"),
      onError: (err) =>
        toast.error("Не удалось очистить план", toApiError(err).detail ?? undefined),
    })
  }

  const saveDueDate = (code: string, value: string | null) => {
    dueDates.mutate(
      { [code]: value },
      {
        onSuccess: () => toast.success("Срок готовности сохранён"),
        onError: (err) =>
          toast.error("Не удалось сохранить срок", toApiError(err).detail ?? undefined),
      },
    )
  }

  const runExport = async () => {
    try {
      const res = await cdeApi.exportPlanSheets(projectId, query)
      saveBlob(
        res.blob,
        filenameFromDisposition(res.filename),
        "План_выдачи_листы.xlsx",
      )
    } catch (err) {
      toast.error("Не удалось выгрузить Excel", toApiError(err).detail ?? undefined)
    }
  }

  const runUpdateStatuses = async () => {
    if (!statusFile) return
    try {
      const res = await cdeApi.updatePlanStatuses(projectId, statusFile)
      saveBlob(res.blob, filenameFromDisposition(res.filename), "статусы.xlsx")
      setStatusFile(null)
      if (statusInputRef.current) statusInputRef.current.value = ""
      toast.success("Статусы обновлены — файл скачан")
    } catch (err) {
      toast.error(
        "Не удалось обновить статусы",
        toApiError(err).detail ?? "Проверьте файл Excel",
      )
    }
  }

  const totals: CdePlanTotals | undefined = overview.data?.totals
  const kitOptions = overview.data?.kit_status_options ?? []

  return (
    <div className="space-y-4">
      {/* Вводные данные: шаблоны и загрузка ведомостей */}
      <Card>
        <CardHeader>
          <CardTitle>Вводные данные — ведомости плана</CardTitle>
          <CardDescription>
            Шаблоны Excel, загрузка «Ведомости основных комплектов» и «Ведомостей
            чертежей каждого комплекта», журнал загрузок — ниже.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <Button type="button" variant="outline" size="sm" onClick={() => void downloadTemplate("kits")}>
              <Download aria-hidden="true" />
              Шаблон ведомости комплектов
            </Button>
            <Button type="button" variant="outline" size="sm" onClick={() => void downloadTemplate("drawings")}>
              <Download aria-hidden="true" />
              Шаблон ведомости чертежей
            </Button>
            <Button
              type="button"
              variant="ghost"
              size="sm"
              disabled={!allowWrite || clearPlan.isPending}
              onClick={runClear}
            >
              <Trash2 aria-hidden="true" />
              Очистить план
            </Button>
          </div>

          <div className="flex flex-wrap items-end gap-3 rounded-lg border border-line p-2">
            <div className="flex flex-col gap-1">
              <span className="text-caption text-muted-foreground">
                Ведомость основных комплектов (.xlsx)
              </span>
              <input
                ref={kitsInputRef}
                type="file"
                accept=".xlsx"
                multiple
                disabled={!allowWrite}
                onChange={(e) => setKitsFiles(Array.from(e.target.files ?? []))}
                className="text-body"
              />
            </div>
            <label className="flex items-center gap-2 text-body">
              <Checkbox
                checked={replace}
                disabled={!allowWrite}
                onCheckedChange={(v) => setReplace(Boolean(v))}
              />
              Заменить план
            </label>
            <Button
              type="button"
              size="sm"
              disabled={!allowWrite || kitsFiles.length === 0 || uploadKits.isPending}
              onClick={runUploadKits}
            >
              <Upload aria-hidden="true" />
              Загрузить комплекты
            </Button>
          </div>

          <div className="flex flex-wrap items-end gap-3 rounded-lg border border-line p-2">
            <div className="flex flex-col gap-1">
              <span className="text-caption text-muted-foreground">
                Ведомости чертежей комплектов (.xlsx)
              </span>
              <input
                ref={drawingsInputRef}
                type="file"
                accept=".xlsx"
                multiple
                disabled={!allowWrite}
                onChange={(e) => setDrawingFiles(Array.from(e.target.files ?? []))}
                className="text-body"
              />
            </div>
            <div className="flex flex-col gap-1">
              <span className="text-caption text-muted-foreground">
                Шифр по умолчанию (если нет шапки)
              </span>
              <Input
                aria-label="Шифр по умолчанию"
                value={defaultKit}
                onChange={(e) => setDefaultKit(e.target.value)}
                disabled={!allowWrite}
                placeholder="АТ-РД-ОВ1-С-00"
                className="min-w-[180px]"
              />
            </div>
            <Button
              type="button"
              size="sm"
              disabled={
                !allowWrite || drawingFiles.length === 0 || uploadDrawings.isPending
              }
              onClick={runUploadDrawings}
            >
              <Upload aria-hidden="true" />
              Загрузить чертежи
            </Button>
          </div>

          {warnings.length > 0 && (
            <div className="rounded-lg border border-line bg-muted/40 p-2 text-body">
              <div className="font-medium">Замечания последней загрузки</div>
              <ul className="mt-1 list-disc pl-5 text-caption text-muted-foreground">
                {warnings.map((w, i) => (
                  <li key={i}>{w}</li>
                ))}
              </ul>
            </div>
          )}
          {!allowWrite && (
            <div className="text-caption text-muted-foreground">
              Только чтение: загрузка ведомостей и правка сроков недоступны наблюдателю.
            </div>
          )}
        </CardContent>
      </Card>

      {/* Фильтр статуса, периода и бублики */}
      <Card>
        <CardHeader>
          <CardTitle>Бублики «всего / план»</CardTitle>
          <CardDescription>
            Рассчитаны по результату текущей фильтрации (без периода).
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="flex flex-wrap items-end gap-3">
            <div className="flex flex-col gap-1">
              <span className="text-caption text-muted-foreground">Статус комплекта</span>
              <Select
                value={kitStatus || ALL}
                onValueChange={(v) => setKitStatus(v === ALL ? "" : v)}
              >
                <SelectTrigger className="min-w-[200px]" aria-label="Статус комплекта">
                  <SelectValue placeholder="Все" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={ALL}>Все</SelectItem>
                  {kitOptions.map((s) => (
                    <SelectItem key={s} value={s}>
                      {s}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="flex flex-col gap-1">
              <span className="text-caption text-muted-foreground">Период: с</span>
              <Input
                type="date"
                aria-label="Период с"
                value={dateFrom}
                onChange={(e) => setDateFrom(e.target.value)}
                className="min-w-[150px]"
              />
            </div>
            <div className="flex flex-col gap-1">
              <span className="text-caption text-muted-foreground">по</span>
              <Input
                type="date"
                aria-label="Период по"
                value={dateTo}
                onChange={(e) => setDateTo(e.target.value)}
                className="min-w-[150px]"
              />
            </div>
            <label className="flex items-center gap-2 text-body">
              <Checkbox
                checked={onlyDated}
                onCheckedChange={(v) => setOnlyDated(Boolean(v))}
              />
              Только позиции со сроками
            </label>
          </div>

          {overview.isPending ? (
            <Skeleton className="h-32 w-full" />
          ) : overview.isError ? (
            <ErrorState
              message={
                toApiError(overview.error).detail ??
                "Не удалось загрузить план выдачи"
              }
              onRetry={() => void overview.refetch()}
            />
          ) : totals ? (
            <div className="grid gap-4 lg:grid-cols-2">
              <div data-testid="plan-donut-kits">
                <Donut
                  title={`Комплектов всего: ${formatCount(totals.kits_total)} · план к загрузке: ${formatCount(totals.kits_plan)}`}
                  segments={kitsDonutSegments(totals)}
                  total={totals.kits_total}
                />
              </div>
              <div data-testid="plan-donut-sheets">
                <Donut
                  title={`Листов всего: ${formatCount(totals.sheets_total)} · в Витро: ${formatCount(totals.sheets_vitro)} · по плану: ${formatCount(totals.sheets_plan)}`}
                  segments={sheetsDonutSegments(totals)}
                  total={totals.sheets_total}
                />
              </div>
            </div>
          ) : null}
          {totals && totals.sheets_excess > 0 && (
            <div className="text-caption text-muted-foreground">
              Листов сверх плана: {formatCount(totals.sheets_excess)}
            </div>
          )}
        </CardContent>
      </Card>

      {/* Общая таблица комплектов */}
      <Card>
        <CardHeader>
          <CardTitle>Сводный план готовности комплектов</CardTitle>
          <CardDescription>
            Группировка «Дисциплина → Раздел»; срок готовности редактируется и
            сохраняется в БД. Период: {overview.data?.period_label ?? "все даты"}.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {overview.isPending ? (
            <Skeleton className="h-48 w-full" />
          ) : overview.isError ? (
            <ErrorState
              message={
                toApiError(overview.error).detail ??
                "Не удалось загрузить общую таблицу"
              }
              onRetry={() => void overview.refetch()}
            />
          ) : !overview.data?.has_plan_data && overview.data.items.length === 0 ? (
            <EmptyState
              title="План пуст"
              hint="Загрузите «Ведомость основных комплектов» и «Ведомости чертежей»."
            />
          ) : overview.data.items.length === 0 ? (
            <EmptyState
              title="Комплектов по фильтру нет"
              hint="Измените фильтры или период."
            />
          ) : (
            <OverviewTable
              items={overview.data.items}
              allowWrite={allowWrite}
              onSaveDueDate={saveDueDate}
            />
          )}
        </CardContent>
      </Card>

      {/* Детальный план по листам + выгрузка */}
      <Card>
        <CardHeader>
          <CardTitle>Детальный план по листам комплекта</CardTitle>
          <CardDescription>
            Период: {sheets.data?.period_label ?? "все даты"} · показано{" "}
            {sheets.data?.shown ?? 0} из {sheets.data?.total ?? 0}. Дата позиции —
            плановая дата листа, иначе срок готовности комплекта.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <Button type="button" size="sm" onClick={() => void runExport()}>
              <Download aria-hidden="true" />
              Выгрузить Excel за период
            </Button>
          </div>
          {sheets.isPending ? (
            <Skeleton className="h-40 w-full" />
          ) : sheets.isError ? (
            <ErrorState
              message={
                toApiError(sheets.error).detail ??
                "Не удалось загрузить детальный план"
              }
              onRetry={() => void sheets.refetch()}
            />
          ) : (sheets.data?.items.length ?? 0) === 0 ? (
            <EmptyState
              title="Позиций по фильтру и периоду нет"
              hint="Измените период или фильтры."
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-body" data-testid="plan-sheets-table">
                <thead>
                  <tr className="border-b text-left text-caption text-muted-foreground">
                    {SHEET_COLUMNS.map((col) => (
                      <th key={col} className="py-1 pr-4">
                        {col}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {sheets.data!.items.map((row, idx) => (
                    <tr key={idx} className="border-b border-hairline last:border-0">
                      {SHEET_COLUMNS.map((col) => (
                        <td key={col} className="py-1 pr-4">
                          {row[col] ?? ""}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Обновить статусы во внешнем Excel */}
      <Card>
        <CardHeader>
          <CardTitle>Обновить статусы комплектов во внешнем Excel</CardTitle>
          <CardDescription>
            Загрузите перечень комплектов (Excel): справа от таблицы появятся
            «Статус комплекта», «Ревизия комплекта», «Дата ревизии»; исходное
            форматирование сохраняется.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-wrap items-end gap-3">
          <input
            ref={statusInputRef}
            type="file"
            accept=".xlsx"
            onChange={(e) => setStatusFile(e.target.files?.[0] ?? null)}
            className="text-body"
          />
          <Button
            type="button"
            size="sm"
            disabled={!statusFile}
            onClick={() => void runUpdateStatuses()}
          >
            <RefreshCw aria-hidden="true" />
            Обновить и скачать Excel
          </Button>
        </CardContent>
      </Card>

      <PlanUploadLogCard projectId={projectId} />
    </div>
  )
}
