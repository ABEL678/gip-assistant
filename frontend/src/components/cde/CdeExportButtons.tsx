import { useState } from "react"
import { Download } from "lucide-react"
import { cdeApi } from "@/api/cdeApi"
import {
  exportFallbackFilename,
  exportFormatsFor,
  type CdeExportFormat,
  type CdeExportKind,
} from "@/lib/cdeExport"
import { filenameFromDisposition } from "@/lib/cdePlan"
import { cdeFiltersToApi, type CdeFilterState } from "@/lib/cdeFilters"
import { toApiError } from "@/lib/apiError"
import { useToast } from "@/components/ToastHost"
import { Button } from "@/components/ui/button"

/**
 * Кнопки выгрузки отчётов CDE-tracker (этап 8): Excel и PDF по текущим
 * фильтрам страницы. Форматированный отчёт (`kind="report"`) — только Excel.
 * Ошибка генерации показывается тостом с текстом сервера (без traceback).
 */

export interface CdeExportButtonsProps {
  projectId: string
  filters: CdeFilterState
  kind: CdeExportKind
  /** Вид аналитики для `kind="analytics"`. */
  analyticsKind?: "authors" | "dynamics" | "lagging"
  /** Вид сводки для `kind="summary"`. */
  summaryKind?: "discipline" | "complex"
  /** Вид форматированного отчёта для `kind="report"`. */
  reportKind?: "discipline" | "all"
  reportDiscipline?: string
  label?: string
}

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

export function CdeExportButtons({
  projectId,
  filters,
  kind,
  analyticsKind = "authors",
  summaryKind = "discipline",
  reportKind = "all",
  reportDiscipline,
  label,
}: CdeExportButtonsProps) {
  const toast = useToast()
  const [pending, setPending] = useState<CdeExportFormat | null>(null)

  const run = async (fmt: CdeExportFormat) => {
    setPending(fmt)
    try {
      const apiFilters = cdeFiltersToApi(filters)
      const res =
        kind === "comments"
          ? await cdeApi.exportComments(projectId, apiFilters, fmt)
          : kind === "summary"
            ? await cdeApi.exportSummary(projectId, apiFilters, summaryKind, fmt)
            : kind === "analytics"
              ? await cdeApi.exportAnalytics(
                  projectId,
                  apiFilters,
                  analyticsKind,
                  fmt,
                )
              : await cdeApi.exportReport(
                  projectId,
                  reportKind,
                  reportDiscipline,
                )
      saveBlob(
        res.blob,
        filenameFromDisposition(res.filename),
        exportFallbackFilename(kind, fmt),
      )
    } catch (err) {
      toast.error(
        "Не удалось сформировать отчёт",
        toApiError(err).detail ?? "Повторите попытку позже",
      )
    } finally {
      setPending(null)
    }
  }

  return (
    <div className="flex flex-wrap items-center gap-2">
      {label && (
        <span className="text-caption text-muted-foreground">{label}:</span>
      )}
      {exportFormatsFor(kind).map((fmt) => (
        <Button
          key={fmt}
          type="button"
          variant="outline"
          size="sm"
          disabled={pending !== null}
          onClick={() => void run(fmt)}
        >
          <Download aria-hidden="true" />
          {pending === fmt ? "Собираю…" : fmt === "xlsx" ? "Excel" : "PDF"}
        </Button>
      ))}
    </div>
  )
}
