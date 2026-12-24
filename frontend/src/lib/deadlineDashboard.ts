/**
 * G-F09: чистые помощники дашборда «Что горит» (сроки, готовность, прогноз).
 *
 * Модуль не делает запросов и не импортирует runtime-код API: только типы,
 * поэтому его можно проверять через `node --test` без браузера и axios.
 *
 * Принцип честности: отсутствующее значение (`null`/`undefined`/пустая строка/
 * нечисловой мусор) — это «нет данных», а не 0. Ноль показывается как ноль,
 * только если он реально пришёл числом. Расчётные величины (доля принятых
 * нормо-часов) строятся только из фактических полей К4 и только когда оба
 * числа присутствуют; при `data_state = empty | not_implemented` числовые
 * поля снимка не трактуются как факт.
 */
import type {
  BurnupSection,
  DecimalLike,
  K4Completeness,
  K4DataState,
  K4SpeedSummary,
  MilestoneType,
  ReleaseStageMilestone,
  ReleaseStageOverview,
  StageProgress,
} from "../api/releaseStageApi.ts"

/** Единая подпись отсутствующих данных (не «—» и не «0»). */
export const NO_DATA_LABEL = "нет данных"

const hoursFormat = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 })
const percentFormat = new Intl.NumberFormat("ru-RU", {
  maximumFractionDigits: 1,
})

/** Конечное число из JSON (число или Decimal-строка); иначе `null`. */
export function parseFiniteNumber(value: unknown): number | null {
  if (value === null || value === undefined) return null
  if (typeof value === "number") return Number.isFinite(value) ? value : null
  if (typeof value === "string") {
    const trimmed = value.trim()
    if (!trimmed) return null
    const parsed = Number(trimmed)
    return Number.isFinite(parsed) ? parsed : null
  }
  return null
}

/** Нормо-часы: отсутствие — «нет данных», реальный 0 — «0». */
export function formatHoursOrNoData(
  value: DecimalLike | null | undefined,
): string {
  const parsed = parseFiniteNumber(value)
  return parsed === null ? NO_DATA_LABEL : hoursFormat.format(parsed)
}

/** Процент (уже в шкале 0..100): отсутствие — «нет данных». */
export function formatPercentOrNoData(
  value: number | null | undefined,
): string {
  const parsed = parseFiniteNumber(value)
  return parsed === null ? NO_DATA_LABEL : `${percentFormat.format(parsed)}%`
}

// ====== Даты (локальная календарная дата, без TZ-сдвигов) ======

/** Сегодняшняя дата в локальном поясе как `YYYY-MM-DD`. */
export function todayIso(now: Date = new Date()): string {
  const month = String(now.getMonth() + 1).padStart(2, "0")
  const day = String(now.getDate()).padStart(2, "0")
  return `${now.getFullYear()}-${month}-${day}`
}

const ISO_DATE = /^(\d{4})-(\d{2})-(\d{2})/

/** Полночь UTC для ISO-даты (`YYYY-MM-DD` или ISO-datetime); иначе `null`. */
function isoToUtcMs(value: string | null | undefined): number | null {
  if (!value) return null
  const match = ISO_DATE.exec(value)
  if (!match) return null
  const year = Number(match[1])
  const month = Number(match[2])
  const day = Number(match[3])
  const ms = Date.UTC(year, month - 1, day)
  const date = new Date(ms)
  if (
    date.getUTCFullYear() !== year ||
    date.getUTCMonth() !== month - 1 ||
    date.getUTCDate() !== day
  ) {
    return null
  }
  return ms
}

/** Разница в календарных днях `to - from`; `null`, если дата не разобрана. */
export function daysBetweenIso(
  fromIso: string | null | undefined,
  toIso: string | null | undefined,
): number | null {
  const from = isoToUtcMs(fromIso)
  const to = isoToUtcMs(toIso)
  if (from === null || to === null) return null
  return Math.round((to - from) / 86_400_000)
}

function addDaysIso(iso: string, days: number): string | null {
  const ms = isoToUtcMs(iso)
  if (ms === null) return null
  return new Date(ms + days * 86_400_000).toISOString().slice(0, 10)
}

/** Воскресенье недели, в которую входит `todayIso` (неделя Пн–Вс). */
export function endOfWeekIso(todayIsoValue: string): string | null {
  const ms = isoToUtcMs(todayIsoValue)
  if (ms === null) return null
  const weekday = new Date(ms).getUTCDay() // 0 — воскресенье
  const daysUntilSunday = (7 - weekday) % 7
  return addDaysIso(todayIsoValue, daysUntilSunday)
}

/** Русское слово после числительного: 1 день, 2 дня, 5 дней. */
export function daysWord(count: number): string {
  const abs = Math.abs(count)
  const lastTwo = abs % 100
  if (lastTwo >= 11 && lastTwo <= 14) return "дней"
  const last = abs % 10
  if (last === 1) return "день"
  if (last >= 2 && last <= 4) return "дня"
  return "дней"
}

/** Сколько полных календарных дней просрочки; `null` — не просрочено. */
export function daysOverdue(
  dueIso: string | null | undefined,
  todayIsoValue: string,
): number | null {
  const diff = daysBetweenIso(dueIso, todayIsoValue)
  return diff !== null && diff > 0 ? diff : null
}

/** «на 4 дня» / «на 1 день»; `null` — срок не истёк или дата не разобрана. */
export function formatOverdueDays(
  dueIso: string | null | undefined,
  todayIsoValue: string,
): string | null {
  const overdue = daysOverdue(dueIso, todayIsoValue)
  if (overdue === null) return null
  return `на ${overdue} ${daysWord(overdue)}`
}

// ====== RFI: просрочка и ближайшие сроки ======

/**
 * Терминальные состояния RFI — как в `RfiAgentService.TERMINAL_STATES`
 * (backend): ответ получен, вопрос снят или уже эскалирован.
 */
export const RFI_TERMINAL_STATES: ReadonlySet<string> = new Set([
  "closed",
  "answered",
  "registered",
  "escalated",
])

export interface RfiDeadlineLike {
  id: string
  title: string
  rfi_due_date: string | null
  rfi_state: string | null
}

/**
 * Просрочен ли RFI на дату `today`: `rfi_due_date < today` и состояние не
 * терминальное. Точное повторение правила `RfiAgentService.is_overdue`.
 */
export function isRfiOverdue(
  rfi: Pick<RfiDeadlineLike, "rfi_due_date" | "rfi_state">,
  today: string,
): boolean {
  if (rfi.rfi_due_date === null || rfi.rfi_due_date === undefined) return false
  if (rfi.rfi_state !== null && RFI_TERMINAL_STATES.has(rfi.rfi_state)) {
    return false
  }
  const diff = daysBetweenIso(rfi.rfi_due_date, today)
  return diff !== null && diff > 0
}

function byDueThenTitle<
  T extends { rfi_due_date: string | null; title: string },
>(
  a: T,
  b: T,
): number {
  // Строки без срока (в buckets их нет, но тип это допускает) — в конце.
  const byDate = (a.rfi_due_date ?? "9999-12-31").localeCompare(
    b.rfi_due_date ?? "9999-12-31",
  )
  return byDate !== 0 ? byDate : a.title.localeCompare(b.title, "ru")
}

/** Просроченные RFI: самые давние первыми; исходный массив не меняется. */
export function sortOverdueRfis<T extends { rfi_due_date: string; title: string }>(
  items: readonly T[],
): T[] {
  return [...items].sort(byDueThenTitle)
}

export interface RfiDeadlineBuckets<T extends RfiDeadlineLike> {
  /** Срок истекает сегодня. */
  today: T[]
  /** Срок истекает после сегодня и не позже воскресенья текущей недели. */
  thisWeek: T[]
}

/**
 * Ближайшие сроки RFI из реестра проекта: «сегодня» и «на этой неделе».
 * Просроченные, терминальные и без срока сюда не попадают — они не «горят
 * впереди», а уже просрочены либо закрыты.
 */
export function classifyRfiDeadlines<T extends RfiDeadlineLike>(
  rfis: readonly T[],
  today: string,
): RfiDeadlineBuckets<T> {
  const weekEnd = endOfWeekIso(today)
  const buckets: RfiDeadlineBuckets<T> = { today: [], thisWeek: [] }
  for (const rfi of rfis) {
    const due = rfi.rfi_due_date
    if (due === null || due === undefined) continue
    if (rfi.rfi_state !== null && RFI_TERMINAL_STATES.has(rfi.rfi_state)) {
      continue
    }
    const diff = daysBetweenIso(today, due)
    if (diff === null) continue
    const dueDay = due.slice(0, 10)
    if (diff === 0) {
      buckets.today.push(rfi)
    } else if (diff > 0 && weekEnd !== null && dueDay <= weekEnd) {
      buckets.thisWeek.push(rfi)
    }
  }
  buckets.today.sort(byDueThenTitle)
  buckets.thisWeek.sort(byDueThenTitle)
  return buckets
}

// ====== Релиз-этап: сроки, готовность по К4, прогноз, burn-up ======

export type MilestoneDeadlineState =
  | "done"
  | "overdue"
  | "today"
  | "planned"
  | "no-plan"

export interface MilestoneDeadlineView {
  id: string
  formulation: string
  milestoneType: MilestoneType
  plannedDate: string | null
  actualDate: string | null
  state: MilestoneDeadlineState
}

/** Статус срока вехи: факт → выполнена; план в прошлом → просрочена. */
export function milestoneDeadlineState(
  milestone: Pick<ReleaseStageMilestone, "planned_date" | "actual_date">,
  today: string,
): MilestoneDeadlineState {
  if (milestone.actual_date) return "done"
  if (!milestone.planned_date) return "no-plan"
  const diff = daysBetweenIso(today, milestone.planned_date)
  if (diff === null) return "no-plan"
  if (diff < 0) return "overdue"
  if (diff === 0) return "today"
  return "planned"
}

export interface BurnupRowView {
  sectionCode: string
  acceptedHours: number | null
  totalHours: number | null
  percent: number | null
}

export interface RfiSlaOverdueItem {
  id: string
  formulation: string
}

export interface StageDeadlinesSummary {
  stageId: string
  /** Снимок К4, из которого взяты факты (`null` — снимка нет). */
  k4Snapshot: StageProgress | null
  k4DataState: K4DataState | null
  /** Заголовок оговорки о полноте К4; `null` — оговорка не нужна. */
  k4NoticeTitle: string | null
  k4NoticeReason: string | null
  k4MissingGroups: string[]
  /** Имена величин, которые СОД не отдаёт (`not_implemented[]`). */
  notImplementedFields: string[]
  approximation: boolean
  basis: string | null
  /**
   * Можно ли показывать числовые факты снимка. `false` при отсутствии
   * снимка и при `empty`/`not_implemented`: пустой конверт — не нули.
   */
  factsUsable: boolean
  forecastDate: string | null
  forecastGeneratedAt: string | null
  acceptedHours: number | null
  totalHours: number | null
  /** Расчётная доля принятых нормо-часов, % (0..100); иначе `null`. */
  readinessPercent: number | null
  readinessDetail: string
  forecastDetail: string
  hasSpeedSummary: boolean
  cyclesTotal: number | null
  cyclesAccepted: number | null
  incrementsCount: number | null
  acceptedIncrementsCount: number | null
  hoursPerAcceptedCycle: number | null
  speedHoursCyclesWithAcceptance: number | null
  deviationHours: number | null
  deviationDays: number | null
  burnup: BurnupRowView[]
  burnupNote: string | null
  milestones: MilestoneDeadlineView[]
  overdueMilestones: MilestoneDeadlineView[]
  rfiSlaOverdueItems: RfiSlaOverdueItem[]
  diagnostics: string[]
}

/** Последний снимок К4: `latest_k4` обзора, иначе самый свежий из `progress`. */
export function latestK4Snapshot(
  overview: Pick<ReleaseStageOverview, "latest_k4" | "progress">,
): StageProgress | null {
  if (overview.latest_k4) return overview.latest_k4
  const rows = (overview.progress ?? []).filter(
    (row) => row.contract === "K4",
  )
  if (rows.length === 0) return null
  return (
    [...rows].sort((a, b) =>
      (b.received_at ?? "").localeCompare(a.received_at ?? ""),
    )[0] ?? null
  )
}

function sharePercent(
  accepted: number | null,
  total: number | null,
): number | null {
  if (accepted === null || total === null || total <= 0) return null
  return Math.round((accepted / total) * 1000) / 10
}

/**
 * Сводка по одному релиз-этапу для дашборда. Ничего не домысливает:
 * берёт только поля `overview` (факты К3/К4/К5, вехи, элементы, диагностику).
 */
export function summarizeStageDeadlines(
  overview: ReleaseStageOverview,
  today: string,
): StageDeadlinesSummary {
  const snapshot = latestK4Snapshot(overview)
  const dataState: K4DataState | null = snapshot?.data_state ?? null
  const completeness: K4Completeness | null = snapshot?.completeness ?? null
  const summary = (snapshot?.summary ?? null) as K4SpeedSummary | null

  const noticeTitle = !snapshot
    ? "Снимок К4 ещё не получен"
    : dataState === "not_implemented"
      ? "СОД сообщает, что К4 ещё не реализован"
      : dataState === "empty"
        ? "Данных скорости пока нет"
        : dataState === "partial"
          ? "Данные К4 неполные"
          : null
  const noticeReason =
    completeness?.reason ??
    (snapshot
      ? null
      : "Запросите К4 у СОД на странице релиз-этапа — до этого показывать нечего.")

  const factsUsable =
    snapshot !== null &&
    dataState !== "empty" &&
    dataState !== "not_implemented"

  const acceptedHours = factsUsable
    ? parseFiniteNumber(snapshot.norm_hours_accepted)
    : null
  const totalHours = factsUsable
    ? parseFiniteNumber(snapshot.norm_hours_total)
    : null
  const readinessPercent = factsUsable
    ? sharePercent(acceptedHours, totalHours)
    : null

  let readinessDetail: string
  if (!snapshot) {
    readinessDetail = "снимок К4 не получен"
  } else if (!factsUsable) {
    readinessDetail = "СОД не отдал данные К4"
  } else if (acceptedHours === null || totalHours === null) {
    readinessDetail = "нормо-часы не отданы — доля не рассчитана"
  } else if (totalHours <= 0) {
    readinessDetail = `принято ${formatHoursOrNoData(acceptedHours)} из ${formatHoursOrNoData(totalHours)} нормо-часов — общий объём не задан, доля не рассчитана`
  } else {
    readinessDetail = `принято ${formatHoursOrNoData(acceptedHours)} из ${formatHoursOrNoData(totalHours)} нормо-часов`
  }

  const forecastDate = factsUsable
    ? (snapshot.forecast_acceptance_date ?? null)
    : null
  const forecastGeneratedAt = factsUsable
    ? (snapshot.forecast_generated_at ?? null)
    : null
  const forecastDetail = !snapshot
    ? "снимок К4 не получен — прогноза нет"
    : !factsUsable
      ? "СОД не отдал прогноз"
      : forecastDate
        ? "источник: СОД (К4); ИИ-прогноз не формируется"
        : "СОД не указал дату прогноза"

  const notImplementedFields = Array.from(
    new Set([
      ...(snapshot?.not_implemented_fields ?? []),
      ...(completeness?.not_implemented_fields ?? []),
    ]),
  ).filter((name) => name.trim().length > 0)

  const burnup: BurnupRowView[] = factsUsable
    ? (snapshot.burnup ?? []).map((row: BurnupSection) => {
        const accepted = parseFiniteNumber(row.accepted_norm_hours)
        const total = parseFiniteNumber(row.total_norm_hours)
        return {
          sectionCode: row.section_code,
          acceptedHours: accepted,
          totalHours: total,
          percent: sharePercent(accepted, total),
        }
      })
    : []
  const burnupNote = !snapshot
    ? "Нет снимка К4 — burn-up появится после обновления из СОД."
    : !factsUsable
      ? "Снимок К4 не содержит данных для burn-up (СОД не отдал)."
      : burnup.length === 0
        ? "СОД не прислал разбивку burn-up по разделам — нет данных."
        : null

  const milestones: MilestoneDeadlineView[] = (overview.milestones ?? []).map(
    (milestone) => ({
      id: milestone.id,
      formulation: milestone.formulation,
      milestoneType: milestone.milestone_type,
      plannedDate: milestone.planned_date,
      actualDate: milestone.actual_date,
      state: milestoneDeadlineState(milestone, today),
    }),
  )

  const rfiSlaOverdueItems: RfiSlaOverdueItem[] = (
    overview.backlog_items ?? []
  )
    .filter(
      (item) =>
        item.rfi_sla_overdue === true ||
        (item.rfi_links ?? []).some((link) => link.is_overdue === true),
    )
    .map((item) => ({ id: item.id, formulation: item.formulation }))

  return {
    stageId: overview.stage.id,
    k4Snapshot: snapshot,
    k4DataState: dataState,
    k4NoticeTitle: noticeTitle,
    k4NoticeReason: noticeReason,
    k4MissingGroups: completeness?.missing ?? [],
    notImplementedFields,
    approximation:
      Boolean(summary?.approximation) || Boolean(completeness?.approximation),
    basis: completeness?.basis ?? summary?.basis ?? null,
    factsUsable,
    forecastDate,
    forecastGeneratedAt,
    acceptedHours,
    totalHours,
    readinessPercent,
    readinessDetail,
    forecastDetail,
    hasSpeedSummary: summary !== null,
    cyclesTotal: factsUsable
      ? parseFiniteNumber(summary?.cycles_total)
      : null,
    cyclesAccepted: factsUsable
      ? parseFiniteNumber(summary?.cycles_accepted)
      : null,
    incrementsCount: factsUsable
      ? parseFiniteNumber(summary?.increments_count)
      : null,
    acceptedIncrementsCount: factsUsable
      ? parseFiniteNumber(summary?.accepted_increments_count)
      : null,
    hoursPerAcceptedCycle: factsUsable
      ? parseFiniteNumber(summary?.norm_hours_per_accepted_cycle)
      : null,
    speedHoursCyclesWithAcceptance: factsUsable
      ? parseFiniteNumber(summary?.norm_hours_cycles_with_acceptance)
      : null,
    deviationHours: factsUsable
      ? parseFiniteNumber(snapshot.plan_deviation_norm_hours)
      : null,
    deviationDays: factsUsable
      ? parseFiniteNumber(snapshot.plan_deviation_days)
      : null,
    burnup,
    burnupNote,
    milestones,
    overdueMilestones: milestones.filter((m) => m.state === "overdue"),
    rfiSlaOverdueItems,
    diagnostics: overview.diagnostics ?? [],
  }
}
