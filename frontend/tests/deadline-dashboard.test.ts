import assert from "node:assert/strict"
import test from "node:test"

import {
  NO_DATA_LABEL,
  classifyRfiDeadlines,
  daysBetweenIso,
  daysOverdue,
  daysWord,
  endOfWeekIso,
  formatHoursOrNoData,
  formatOverdueDays,
  formatPercentOrNoData,
  isRfiOverdue,
  latestK4Snapshot,
  milestoneDeadlineState,
  parseFiniteNumber,
  sortOverdueRfis,
  summarizeStageDeadlines,
  todayIso,
} from "../src/lib/deadlineDashboard.ts"
import type {
  ReleaseStageOverview,
  StageProgress,
} from "../src/api/releaseStageApi.ts"

// ====== G-F09: отсутствующие значения — «нет данных», не 0 ======

test("пустые значения — «нет данных», реальный ноль остаётся нулём", () => {
  assert.equal(NO_DATA_LABEL, "нет данных")
  assert.equal(parseFiniteNumber(null), null)
  assert.equal(parseFiniteNumber(undefined), null)
  assert.equal(parseFiniteNumber(""), null)
  assert.equal(parseFiniteNumber("   "), null)
  assert.equal(parseFiniteNumber("abc"), null)
  assert.equal(parseFiniteNumber(Number.NaN), null)
  assert.equal(parseFiniteNumber(Number.POSITIVE_INFINITY), null)
  assert.equal(parseFiniteNumber("12.50"), 12.5)
  assert.equal(parseFiniteNumber(0), 0)
  assert.equal(parseFiniteNumber("0"), 0)

  assert.equal(formatHoursOrNoData(null), "нет данных")
  assert.equal(formatHoursOrNoData(undefined), "нет данных")
  assert.equal(formatHoursOrNoData(0), "0")
  assert.equal(formatHoursOrNoData("0.00"), "0")
  assert.equal(formatHoursOrNoData("12.5"), "12,5")
  assert.equal(formatHoursOrNoData("мусор"), "нет данных")

  assert.equal(formatPercentOrNoData(null), "нет данных")
  assert.equal(formatPercentOrNoData(undefined), "нет данных")
  assert.match(formatPercentOrNoData(0) ?? "", /^0\s?%$/)
  assert.match(formatPercentOrNoData(25) ?? "", /^25\s?%$/)
})

test("todayIso — локальная дата без TZ-сдвига", () => {
  assert.equal(todayIso(new Date(2026, 11, 24, 23, 59)), "2026-12-24")
  assert.equal(todayIso(new Date(2027, 0, 1, 0, 1)), "2027-01-01")
})

test("разница дат и дни просрочки; невалидные даты не роняют расчёт", () => {
  assert.equal(daysBetweenIso("2026-12-20", "2026-12-24"), 4)
  assert.equal(daysBetweenIso("2026-12-24", "2026-12-24"), 0)
  assert.equal(daysBetweenIso("2026-12-25", "2026-12-24"), -1)
  assert.equal(daysBetweenIso("2026-02-31", "2026-03-01"), null)
  assert.equal(daysBetweenIso(null, "2026-12-24"), null)
  assert.equal(daysBetweenIso("мусор", "2026-12-24"), null)

  assert.equal(daysOverdue("2026-12-20", "2026-12-24"), 4)
  assert.equal(daysOverdue("2026-12-24", "2026-12-24"), null)
  assert.equal(daysOverdue("2026-12-25", "2026-12-24"), null)
  assert.equal(daysOverdue(null, "2026-12-24"), null)

  assert.equal(formatOverdueDays("2026-12-20", "2026-12-24"), "на 4 дня")
  assert.equal(formatOverdueDays("2026-12-23", "2026-12-24"), "на 1 день")
  assert.equal(formatOverdueDays("2026-12-13", "2026-12-24"), "на 11 дней")
  assert.equal(formatOverdueDays("2026-12-24", "2026-12-24"), null)
  assert.equal(formatOverdueDays("мусор", "2026-12-24"), null)

  assert.equal(daysWord(1), "день")
  assert.equal(daysWord(2), "дня")
  assert.equal(daysWord(4), "дня")
  assert.equal(daysWord(5), "дней")
  assert.equal(daysWord(11), "дней")
  assert.equal(daysWord(21), "день")
  assert.equal(daysWord(22), "дня")
})

// ====== G-F09: фильтрация просроченных и ближайших RFI ======

const rfi = (
  id: string,
  due: string | null,
  state: string | null = "open",
): { id: string; title: string; rfi_due_date: string | null; rfi_state: string | null } => ({
  id,
  title: `RFI ${id}`,
  rfi_due_date: due,
  rfi_state: state,
})

test("просрочка RFI: срок в прошлом и состояние не терминальное", () => {
  const today = "2026-12-24"
  assert.equal(isRfiOverdue(rfi("1", "2026-12-23", "open"), today), true)
  assert.equal(isRfiOverdue(rfi("2", "2026-12-23", "sent"), today), true)
  assert.equal(isRfiOverdue(rfi("3", "2026-12-23", null), today), true)
  assert.equal(isRfiOverdue(rfi("4", "2026-12-24", "open"), today), false)
  assert.equal(isRfiOverdue(rfi("5", "2026-12-25", "open"), today), false)
  assert.equal(isRfiOverdue(rfi("6", null, "open"), today), false)
  for (const terminal of ["closed", "answered", "registered", "escalated"]) {
    assert.equal(
      isRfiOverdue(rfi("7", "2026-12-01", terminal), today),
      false,
      `терминальное состояние ${terminal} не просрочено`,
    )
  }
  assert.equal(isRfiOverdue(rfi("8", "не дата", "open"), today), false)
})

test("просроченные RFI сортируются от самых давних; исходный массив не мутируется", () => {
  const items = [
    { id: "b", title: "Бета", rfi_due_date: "2026-12-10" },
    { id: "a", title: "Альфа", rfi_due_date: "2026-12-01" },
    { id: "c", title: "Альфа", rfi_due_date: "2026-12-10" },
  ]
  const sorted = sortOverdueRfis(items)
  assert.deepEqual(
    sorted.map((item) => item.id),
    ["a", "c", "b"],
  )
  assert.deepEqual(
    items.map((item) => item.id),
    ["b", "a", "c"],
  )
})

test("конец недели — воскресенье (Пн–Вс), включая переход года", () => {
  assert.equal(endOfWeekIso("2026-12-24"), "2026-12-27") // четверг → воскресенье
  assert.equal(endOfWeekIso("2026-12-27"), "2026-12-27") // воскресенье → сегодня
  assert.equal(endOfWeekIso("2026-12-28"), "2027-01-03") // понедельник → следующее воскресенье
  assert.equal(endOfWeekIso("мусор"), null)
})

test("ближайшие сроки RFI: сегодня / на этой неделе; просроченные и закрытые не попадают", () => {
  const today = "2026-12-24" // четверг, конец недели 2026-12-27
  const rows = [
    rfi("past", "2026-12-23", "open"),
    rfi("closedPast", "2026-12-20", "closed"),
    rfi("today", "2026-12-24", "open"),
    rfi("todayClosed", "2026-12-24", "answered"),
    rfi("sun", "2026-12-27", "sent"),
    rfi("nextWeek", "2026-12-28", "open"),
    rfi("later", "2027-01-15", "open"),
    rfi("noDue", null, "open"),
    rfi("escalatedToday", "2026-12-24", "escalated"),
  ]
  const buckets = classifyRfiDeadlines(rows, today)
  assert.deepEqual(
    buckets.today.map((item) => item.id),
    ["today"],
  )
  assert.deepEqual(
    buckets.thisWeek.map((item) => item.id),
    ["sun"],
  )
})

test("ближайшие сроки RFI сортируются по дате, затем по названию", () => {
  const today = "2026-12-21" // понедельник
  const rows = [
    { ...rfi("b", "2026-12-26"), title: "Бета" },
    { ...rfi("a", "2026-12-22"), title: "Альфа" },
    { ...rfi("c", "2026-12-22"), title: "Альфа-2" },
  ]
  const buckets = classifyRfiDeadlines(rows, today)
  assert.deepEqual(
    buckets.thisWeek.map((item) => item.id),
    ["a", "c", "b"],
  )
  assert.deepEqual(buckets.today, [])
})

// ====== G-F09: сроки вех релиз-этапа ======

test("статус срока вехи: выполнена / просрочена / сегодня / запланирована / без плана", () => {
  const today = "2026-12-24"
  assert.equal(
    milestoneDeadlineState({ planned_date: "2026-12-01", actual_date: "2026-12-05" }, today),
    "done",
  )
  assert.equal(
    milestoneDeadlineState({ planned_date: "2026-12-01", actual_date: "2026-12-30" }, today),
    "done",
  )
  assert.equal(
    milestoneDeadlineState({ planned_date: "2026-12-23", actual_date: null }, today),
    "overdue",
  )
  assert.equal(
    milestoneDeadlineState({ planned_date: "2026-12-24", actual_date: null }, today),
    "today",
  )
  assert.equal(
    milestoneDeadlineState({ planned_date: "2026-12-25", actual_date: null }, today),
    "planned",
  )
  assert.equal(
    milestoneDeadlineState({ planned_date: null, actual_date: null }, today),
    "no-plan",
  )
})

// ====== G-F09: сводка К4 — готовность, прогноз, скорость, burn-up ======

function k4(overrides: Partial<StageProgress> = {}): StageProgress {
  return {
    id: "k4-1",
    release_stage_id: "stage-1",
    contract: "K4",
    external_id: "stage-1",
    increment_status: null,
    status_changed_at: null,
    norm_hours_accepted: null,
    norm_hours_total: null,
    burnup: [],
    increments: [],
    backlog_item_external_ids: [],
    forecast_acceptance_date: null,
    forecast_generated_at: null,
    plan_deviation_norm_hours: null,
    plan_deviation_days: null,
    coverage_applied: null,
    section_scope: null,
    section_coverage: null,
    uncovered_sections: [],
    out_of_scope_waves: null,
    data_state: null,
    completeness: null,
    summary: null,
    cycles: [],
    not_implemented_fields: [],
    source: "sod",
    payload_version: "2.7",
    received_at: "2026-12-20T10:00:00Z",
    ...overrides,
  }
}

function overview(
  overrides: Partial<ReleaseStageOverview> = {},
): ReleaseStageOverview {
  return {
    stage: {
      id: "stage-1",
      project_id: "project-1",
      name: "Этап 1",
      stage: "PD",
      status: "in_progress",
      planned_start_date: "2026-12-01",
      planned_end_date: "2027-01-31",
      actual_start_date: null,
      actual_end_date: null,
      section_codes: [],
      result_ids: [],
    },
    milestones: [],
    backlog_items: [],
    progress: [],
    latest_k4: null,
    presentations: [],
    rfi_links: [],
    diagnostics: [],
    ...overrides,
  }
}

const TODAY = "2026-12-24"

test("этап без снимка К4: готовность/прогноз/burn-up — «нет данных», не нули", () => {
  const summary = summarizeStageDeadlines(overview(), TODAY)
  assert.equal(summary.k4Snapshot, null)
  assert.equal(summary.factsUsable, false)
  assert.equal(summary.k4NoticeTitle, "Снимок К4 ещё не получен")
  assert.match(summary.k4NoticeReason ?? "", /Запросите К4/)
  assert.equal(summary.readinessPercent, null)
  assert.equal(summary.readinessDetail, "снимок К4 не получен")
  assert.equal(summary.forecastDate, null)
  assert.equal(summary.forecastDetail, "снимок К4 не получен — прогноза нет")
  assert.equal(summary.acceptedHours, null)
  assert.equal(summary.totalHours, null)
  assert.equal(summary.hoursPerAcceptedCycle, null)
  assert.deepEqual(summary.burnup, [])
  assert.match(summary.burnupNote ?? "", /Нет снимка К4/)
  assert.deepEqual(summary.notImplementedFields, [])
})

test("data_state=empty: нули пустого конверта не показываются как факт", () => {
  const snapshot = k4({
    data_state: "empty",
    norm_hours_accepted: 0,
    norm_hours_total: 0,
    forecast_acceptance_date: "2027-01-15",
    summary: {
      cycles_total: 0,
      cycles_accepted: 0,
      norm_hours_per_accepted_cycle: 0,
      approximation: true,
    },
    burnup: [
      { section_code: "АР", accepted_norm_hours: 0, total_norm_hours: 0 },
    ],
  })
  const summary = summarizeStageDeadlines(
    overview({ latest_k4: snapshot }),
    TODAY,
  )
  assert.equal(summary.k4DataState, "empty")
  assert.equal(summary.k4NoticeTitle, "Данных скорости пока нет")
  assert.equal(summary.factsUsable, false)
  assert.equal(summary.acceptedHours, null)
  assert.equal(summary.totalHours, null)
  assert.equal(summary.readinessPercent, null)
  assert.equal(summary.readinessDetail, "СОД не отдал данные К4")
  assert.equal(summary.forecastDate, null)
  assert.equal(summary.forecastDetail, "СОД не отдал прогноз")
  assert.equal(summary.cyclesTotal, null)
  assert.equal(summary.hoursPerAcceptedCycle, null)
  assert.deepEqual(summary.burnup, [])
  assert.match(summary.burnupNote ?? "", /не содержит данных/)
})

test("data_state=not_implemented: причина и not_implemented_fields сохраняются", () => {
  const snapshot = k4({
    data_state: "not_implemented",
    completeness: {
      state: "not_implemented",
      reason: "К4 в СОД ещё не реализован",
      not_implemented: true,
      not_implemented_fields: ["cycles", "forecast"],
      approximation: null,
      basis: "план",
      missing: ["cycles"],
    },
    not_implemented_fields: ["cycles", "forecast"],
    norm_hours_accepted: "0.00",
  })
  const summary = summarizeStageDeadlines(
    overview({ latest_k4: snapshot }),
    TODAY,
  )
  assert.equal(
    summary.k4NoticeTitle,
    "СОД сообщает, что К4 ещё не реализован",
  )
  assert.equal(summary.k4NoticeReason, "К4 в СОД ещё не реализован")
  assert.deepEqual(summary.notImplementedFields, ["cycles", "forecast"])
  assert.equal(summary.basis, "план")
  assert.deepEqual(summary.k4MissingGroups, ["cycles"])
  assert.equal(summary.acceptedHours, null)
  assert.equal(summary.readinessPercent, null)
})

test("полный снимок К4: готовность считается из фактов, прогноз — факт СОД", () => {
  const snapshot = k4({
    data_state: "complete",
    norm_hours_accepted: "25.00",
    norm_hours_total: "100.00",
    forecast_acceptance_date: "2027-01-15",
    forecast_generated_at: "2026-12-20T10:00:00Z",
    plan_deviation_norm_hours: "-5.5",
    plan_deviation_days: -3,
    summary: {
      approximation: false,
      basis: "facts",
      cycles_total: 4,
      cycles_accepted: 2,
      increments_count: 10,
      accepted_increments_count: 6,
      norm_hours_per_accepted_cycle: "12.5",
      norm_hours_cycles_with_acceptance: "25.00",
    },
    burnup: [
      { section_code: "АР", accepted_norm_hours: "10", total_norm_hours: "40" },
      { section_code: "КР", accepted_norm_hours: "15.5", total_norm_hours: "60" },
      { section_code: "ОВ", accepted_norm_hours: null, total_norm_hours: "20" },
      { section_code: "ВК", accepted_norm_hours: "0", total_norm_hours: "0" },
    ],
    not_implemented_fields: ["labour_intensity"],
  })
  const summary = summarizeStageDeadlines(
    overview({ latest_k4: snapshot }),
    TODAY,
  )
  assert.equal(summary.factsUsable, true)
  assert.equal(summary.k4NoticeTitle, null)
  assert.equal(summary.acceptedHours, 25)
  assert.equal(summary.totalHours, 100)
  assert.equal(summary.readinessPercent, 25)
  assert.equal(
    summary.readinessDetail,
    "принято 25 из 100 нормо-часов",
  )
  assert.equal(summary.forecastDate, "2027-01-15")
  assert.equal(summary.forecastGeneratedAt, "2026-12-20T10:00:00Z")
  assert.match(summary.forecastDetail, /источник: СОД \(К4\)/)
  assert.equal(summary.approximation, false)
  assert.equal(summary.hasSpeedSummary, true)
  assert.equal(summary.cyclesTotal, 4)
  assert.equal(summary.cyclesAccepted, 2)
  assert.equal(summary.incrementsCount, 10)
  assert.equal(summary.acceptedIncrementsCount, 6)
  assert.equal(summary.hoursPerAcceptedCycle, 12.5)
  assert.equal(summary.speedHoursCyclesWithAcceptance, 25)
  assert.equal(summary.deviationHours, -5.5)
  assert.equal(summary.deviationDays, -3)
  assert.deepEqual(summary.notImplementedFields, ["labour_intensity"])

  assert.equal(summary.burnup.length, 4)
  assert.deepEqual(summary.burnup[0], {
    sectionCode: "АР",
    acceptedHours: 10,
    totalHours: 40,
    percent: 25,
  })
  assert.equal(summary.burnup[1]?.percent, 25.8)
  // null в принятом — «нет данных», а не 0 и не 0%.
  assert.equal(summary.burnup[2]?.acceptedHours, null)
  assert.equal(summary.burnup[2]?.percent, null)
  // Нулевой общий объём: доля не считается (деления на ноль нет).
  assert.equal(summary.burnup[3]?.acceptedHours, 0)
  assert.equal(summary.burnup[3]?.totalHours, 0)
  assert.equal(summary.burnup[3]?.percent, null)
  assert.equal(summary.burnupNote, null)
  assert.equal(formatHoursOrNoData(summary.burnup[2]?.acceptedHours), "нет данных")
  assert.equal(formatHoursOrNoData(summary.burnup[3]?.acceptedHours), "0")
})

test("неполный снимок К4: notice с причиной, approximation и missing видны", () => {
  const snapshot = k4({
    data_state: "partial",
    norm_hours_accepted: "30",
    norm_hours_total: null,
    completeness: {
      state: "partial",
      reason: "часть циклов без оценки",
      not_implemented: false,
      approximation: "нормо-часы приблизительны",
      basis: "оценка",
    },
    summary: { approximation: "true", cycles_total: 3 },
  })
  const summary = summarizeStageDeadlines(
    overview({ latest_k4: snapshot }),
    TODAY,
  )
  assert.equal(summary.k4NoticeTitle, "Данные К4 неполные")
  assert.equal(summary.k4NoticeReason, "часть циклов без оценки")
  assert.equal(summary.approximation, true)
  assert.equal(summary.basis, "оценка")
  assert.deepEqual(summary.k4MissingGroups, [])
  assert.equal(summary.acceptedHours, 30)
  assert.equal(summary.totalHours, null)
  assert.equal(summary.readinessPercent, null)
  assert.match(summary.readinessDetail, /нормо-часы не отданы/)
  assert.equal(summary.cyclesTotal, 3)
  assert.equal(summary.forecastDetail, "СОД не указал дату прогноза")
})

test("нулевой общий объём нормо-часов: доля не рассчитана, а не 0%", () => {
  const snapshot = k4({
    data_state: "complete",
    norm_hours_accepted: "0.00",
    norm_hours_total: "0.00",
  })
  const summary = summarizeStageDeadlines(
    overview({ latest_k4: snapshot }),
    TODAY,
  )
  assert.equal(summary.acceptedHours, 0)
  assert.equal(summary.totalHours, 0)
  assert.equal(summary.readinessPercent, null)
  assert.match(summary.readinessDetail, /доля не рассчитана/)
})

test("latest_k4 отсутствует — берётся самый свежий снимок К4 из progress", () => {
  const older = k4({ id: "old", received_at: "2026-12-01T10:00:00Z" })
  const newer = k4({ id: "new", received_at: "2026-12-20T10:00:00Z" })
  const picked = latestK4Snapshot(
    overview({ progress: [older, newer], latest_k4: null }),
  )
  assert.equal(picked?.id, "new")
  assert.equal(
    latestK4Snapshot(overview({ progress: [older], latest_k4: newer }))?.id,
    "new",
  )
  assert.equal(
    latestK4Snapshot(
      overview({
        progress: [
          k4({ id: "k3", contract: "K3", received_at: "2026-12-25T10:00:00Z" }),
        ],
      }),
    ),
    null,
  )
})

test("вехи и RFI-SLA этапа: просроченные вехи и элементы с просроченным SLA", () => {
  const summary = summarizeStageDeadlines(
    overview({
      milestones: [
        {
          id: "m1",
          release_stage_id: "stage-1",
          formulation: "Приёмка этапа",
          milestone_type: "acceptance",
          planned_date: "2026-12-20",
          actual_date: null,
        },
        {
          id: "m2",
          release_stage_id: "stage-1",
          formulation: "Экспертиза",
          milestone_type: "expertise",
          planned_date: "2026-12-10",
          actual_date: "2026-12-12",
        },
        {
          id: "m3",
          release_stage_id: "stage-1",
          formulation: "Веха без плана",
          milestone_type: "acceptance",
          planned_date: null,
          actual_date: null,
        },
      ],
      backlog_items: [
        {
          id: "item-1",
          formulation: "Раздел АР",
          section_code: "АР",
          estimate_norm_hours: "10",
          priority: 1,
          order_index: 1,
          state: "in_progress",
          rfi_sla_overdue: true,
        },
        {
          id: "item-2",
          formulation: "Раздел КР",
          section_code: "КР",
          estimate_norm_hours: "10",
          priority: 1,
          order_index: 2,
          state: "in_progress",
          rfi_sla_overdue: false,
        },
      ],
      diagnostics: ["элемент X: снимок К3 не принят"],
    }),
    TODAY,
  )
  assert.deepEqual(
    summary.milestones.map((m) => [m.id, m.state]),
    [
      ["m1", "overdue"],
      ["m2", "done"],
      ["m3", "no-plan"],
    ],
  )
  assert.deepEqual(
    summary.overdueMilestones.map((m) => m.id),
    ["m1"],
  )
  assert.deepEqual(summary.rfiSlaOverdueItems, [
    { id: "item-1", formulation: "Раздел АР" },
  ])
  assert.deepEqual(summary.diagnostics, [
    "элемент X: снимок К3 не принят",
  ])
})
