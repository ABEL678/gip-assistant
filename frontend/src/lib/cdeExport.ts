/**
 * Экспорт отчётов CDE-tracker (этап 8): чистые помощники UI.
 * Покрыты node-тестами (`tests/cde-export.test.ts`).
 */

export type CdeExportFormat = "xlsx" | "pdf"

export type CdeExportKind = "comments" | "summary" | "analytics" | "report"

const EXPORT_LABELS: Record<CdeExportKind, string> = {
  comments: "Замечания",
  summary: "Сводка",
  analytics: "Аналитика",
  report: "Отчёт",
}

/** Доступные форматы выгрузки: форматированный отчёт — только Excel. */
export function exportFormatsFor(kind: CdeExportKind): CdeExportFormat[] {
  return kind === "report" ? ["xlsx"] : ["xlsx", "pdf"]
}

/** Имя файла по умолчанию, если сервер не прислал Content-Disposition. */
export function exportFallbackFilename(
  kind: CdeExportKind,
  fmt: CdeExportFormat,
): string {
  return `${EXPORT_LABELS[kind]}.${fmt}`
}
