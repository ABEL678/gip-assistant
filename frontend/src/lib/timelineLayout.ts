/**
 * Геометрия плана-графика «Ось времени».
 *
 * Здесь вся арифметика шкалы (проценты, тики месяцев, признак просрочки,
 * отметка критического пути), чтобы страница оставалась тонким рендером, а
 * расчёт проверялся без браузера: `frontend/tests/timeline-layout.test.ts`
 * запускается через `node --test` (в проекте нет тестового раннера React,
 * а новые зависимости добавлять нельзя).
 *
 * Модуль чистый: ни axios, ни React — только данные и даты.
 */

/** Строка ответа `GET /api/projects/{id}/timeline`. */
export interface TimelineRow {
  task_id: string
  title: string
  status: string | null
  status_raw: string | null
  start_date: string
  end_date: string | null
  is_overdue: boolean
  overdue_days: number
  on_critical_path: boolean
  section_code: string | null
  to_section_code: string | null
}

/** Состояние критического пути в ответе эндпоинта. */
export interface CriticalPathInfo {
  available: boolean
  reason: string | null
  task_ids?: string[]
}

/** Ответ `GET /api/projects/{id}/timeline`. */
export interface TimelineResponse {
  project_id: string
  range_start: string | null
  range_end: string | null
  rows: TimelineRow[]
  critical_path: CriticalPathInfo
  /** Строк в окне больше, чем помещается в `limit`: показана только часть. */
  truncated?: boolean
}

/** Полоса задачи на шкале. */
export interface TimelineBarView {
  id: string
  title: string
  status: string | null
  statusRaw: string | null
  /** Просрочена — рисуется КРАСНЫМ. */
  isOverdue: boolean
  overdueDays: number
  /** Критический путь — рисуется ЖИРНЫМ (только по реальным данным). */
  onCriticalPath: boolean
  leftPct: number
  widthPct: number
  startLabel: string
  endLabel: string | null
  sectionLabel: string | null
}

/** Задача без срока: полосы нет, строка показывается отдельным списком. */
export interface TimelineUnscheduledView {
  id: string
  title: string
  status: string | null
  statusRaw: string | null
  isOverdue: boolean
  startLabel: string
}

/** Тик месяца на шкале. */
export interface TimelineMonthTick {
  key: string
  label: string
  leftPct: number
}

/** Готовая модель страницы. */
export interface TimelineView {
  isEmpty: boolean
  criticalPathAvailable: boolean
  criticalPathReason: string | null
  /** Выдача усечена лимитом строк — страница обязана это подписать. */
  truncated: boolean
  overdueCount: number
  onCriticalPathCount: number
  bars: TimelineBarView[]
  unscheduled: TimelineUnscheduledView[]
  months: TimelineMonthTick[]
  todayPct: number
  rangeStartLabel: string
  rangeEndLabel: string
}

const MS_PER_DAY = 86_400_000

const SHORT_MONTHS = [
  "янв", "фев", "мар", "апр", "май", "июн",
  "июл", "авг", "сен", "окт", "ноя", "дек",
]

/** Номер дня (UTC) для ISO-даты `YYYY-MM-DD`. */
export function dayNumber(iso: string): number {
  const [year, month, day] = iso.slice(0, 10).split("-").map(Number)
  return Math.floor(Date.UTC(year, month - 1, day) / MS_PER_DAY)
}

/** ISO-дата (`YYYY-MM-DD`) из номера дня UTC. */
export function isoFromDay(day: number): string {
  return new Date(day * MS_PER_DAY).toISOString().slice(0, 10)
}

/** Локальная дата `Date` → ISO-дата `YYYY-MM-DD` (без сдвига часового пояса). */
export function toIsoDate(date: Date): string {
  const year = date.getFullYear()
  const month = `${date.getMonth() + 1}`.padStart(2, "0")
  const day = `${date.getDate()}`.padStart(2, "0")
  return `${year}-${month}-${day}`
}

/** ISO-дата → `ДД.ММ.ГГГГ`. */
export function formatDateRu(iso: string): string {
  const [year, month, day] = iso.slice(0, 10).split("-")
  return `${day}.${month}.${year}`
}

/** Подпись просрочки: «просрочено на N дн.» (0 дней — «просрочено»). */
export function overdueLabel(days: number): string {
  return days > 0 ? `просрочено на ${days} дн.` : "просрочено"
}

function pct(day: number, startDay: number, span: number): number {
  return ((day - startDay) / span) * 100
}

/**
 * Собрать модель плана-графика.
 *
 * Шкала строится по данным **и** по сегодняшнему дню: маркер «сегодня» виден
 * даже у проекта, все задачи которого в прошлом. Пустой проект даёт пустую
 * модель (`isEmpty: true`) — страница показывает пустое состояние, а не
 * делит на ноль.
 */
export function buildTimelineView(
  data: TimelineResponse,
  today: Date = new Date(),
): TimelineView {
  const rows = data.rows ?? []
  const criticalPathAvailable = data.critical_path?.available === true
  const criticalPathReason = data.critical_path?.reason ?? null
  const truncated = data.truncated === true
  const todayDay = dayNumber(toIsoDate(today))

  if (rows.length === 0) {
    return {
      isEmpty: true,
      criticalPathAvailable,
      criticalPathReason,
      truncated,
      overdueCount: 0,
      onCriticalPathCount: 0,
      bars: [],
      unscheduled: [],
      months: [],
      todayPct: 0,
      rangeStartLabel: "",
      rangeEndLabel: "",
    }
  }

  const startDays = rows.map((row) => dayNumber(row.start_date))
  const endDays = rows.map((row) =>
    row.end_date === null ? dayNumber(row.start_date) : dayNumber(row.end_date),
  )
  const startDay = Math.min(todayDay, ...startDays)
  const lastDay = Math.max(todayDay, ...endDays)
  // Длина шкалы в днях, включительно: полоса задачи тоже считается
  // включительно (`end - start + 1`), поэтому последний день не выезжает за
  // правый край на лишний день. Один и тот же день (задача «сегодня»)
  // по-прежнему даёт длину 1, а не деление на ноль.
  const span = Math.max(lastDay - startDay + 1, 1)

  const bars: TimelineBarView[] = []
  const unscheduled: TimelineUnscheduledView[] = []

  for (const row of rows) {
    const barStart = dayNumber(row.start_date)
    // Критический путь подсвечивается только когда данные о зависимостях
    // реально есть: иначе признак строки игнорируется.
    const onCriticalPath = criticalPathAvailable && row.on_critical_path === true
    if (row.end_date === null) {
      unscheduled.push({
        id: row.task_id,
        title: row.title,
        status: row.status,
        statusRaw: row.status_raw,
        isOverdue: row.is_overdue,
        startLabel: formatDateRu(row.start_date),
      })
      continue
    }
    const barEnd = dayNumber(row.end_date)
    bars.push({
      id: row.task_id,
      title: row.title,
      status: row.status,
      statusRaw: row.status_raw,
      isOverdue: row.is_overdue,
      overdueDays: row.overdue_days,
      onCriticalPath,
      leftPct: pct(barStart, startDay, span),
      widthPct: Math.max(
        ((Math.max(barEnd, barStart) - barStart + 1) / span) * 100,
        0.8,
      ),
      startLabel: formatDateRu(row.start_date),
      endLabel: formatDateRu(row.end_date),
      sectionLabel: sectionLabel(row),
    })
  }

  return {
    isEmpty: false,
    criticalPathAvailable,
    criticalPathReason,
    truncated,
    overdueCount: rows.filter((row) => row.is_overdue).length,
    onCriticalPathCount: bars.filter((bar) => bar.onCriticalPath).length,
    bars,
    unscheduled,
    months: monthTicks(startDay, lastDay, span),
    todayPct: pct(todayDay, startDay, span),
    rangeStartLabel: formatDateRu(isoFromDay(startDay)),
    rangeEndLabel: formatDateRu(isoFromDay(lastDay)),
  }
}

function sectionLabel(row: TimelineRow): string | null {
  if (row.section_code && row.to_section_code) {
    return `${row.section_code} → ${row.to_section_code}`
  }
  return row.section_code ?? row.to_section_code ?? null
}

function monthTicks(firstDay: number, lastDay: number, span: number): TimelineMonthTick[] {
  const first = new Date(firstDay * MS_PER_DAY)
  const last = new Date(lastDay * MS_PER_DAY)
  const ticks: TimelineMonthTick[] = []
  const cursor = new Date(Date.UTC(first.getUTCFullYear(), first.getUTCMonth(), 1))
  cursor.setUTCMonth(cursor.getUTCMonth() + 1)

  while (cursor.getTime() <= last.getTime()) {
    const iso = cursor.toISOString().slice(0, 10)
    ticks.push({
      key: iso,
      label: `${SHORT_MONTHS[cursor.getUTCMonth()]} ${cursor.getUTCFullYear()}`,
      leftPct: pct(dayNumber(iso), firstDay, span),
    })
    cursor.setUTCMonth(cursor.getUTCMonth() + 1)
  }
  return ticks
}
