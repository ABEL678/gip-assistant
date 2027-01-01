import type { CdePlanTotals } from "@/api/cdeApi"

/**
 * «План выдачи комплектов»: чистые помощники UI (этап 7).
 * Используются во вкладке «План выдачи» и покрыты node-тестами.
 */

export interface DonutSegment {
  name: string
  value: number
  color: string
}

export const PLAN_STATUS_COLORS: Record<string, string> = {
  "Загружен в Витро": "#2ca02c",
  "Передан (вне Витро)": "#17becf",
  "Загружается (частично)": "#ffdd57",
  "План (не загружен)": "#9467bd",
  "Только в Витро": "#1f77b4",
}

/** Имя файла из заголовка Content-Disposition (filename*=UTF-8''… или filename=…). */
export function filenameFromDisposition(
  header: string | null | undefined,
): string | null {
  if (!header) return null
  const m = /filename\*=UTF-8''([^;]+)/i.exec(header)
  if (m) {
    const raw = m[1].trim().replace(/^"|"$/g, "")
    try {
      return decodeURIComponent(raw)
    } catch {
      return raw
    }
  }
  const m2 = /filename="?([^";]+)"?/i.exec(header)
  return m2 ? m2[1].trim() : null
}

/** Сегменты бублика «Комплектов всего/план». */
export function kitsDonutSegments(totals: CdePlanTotals): DonutSegment[] {
  return [
    { name: "Загружено в Витро", value: totals.kits_loaded, color: "#2ca02c" },
    { name: "Передан (вне Витро)", value: totals.kits_passed, color: "#17becf" },
    { name: "План к загрузке", value: totals.kits_plan, color: "#9467bd" },
  ]
}

/** Сегменты бублика «Листов всего/план». */
export function sheetsDonutSegments(totals: CdePlanTotals): DonutSegment[] {
  return [
    { name: "В Витро", value: totals.sheets_vitro, color: "#2ca02c" },
    { name: "Осталось по плану", value: totals.sheets_remaining, color: "#b0bec5" },
  ]
}

/** Число с пробелами-разделителями тысяч: 12880 → «12 880». */
export function formatCount(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "0"
  return String(Math.trunc(value)).replace(/\B(?=(\d{3})+(?!\d))/g, " ")
}
