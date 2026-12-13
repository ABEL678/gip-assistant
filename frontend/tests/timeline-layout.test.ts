import assert from "node:assert/strict"
import test from "node:test"

import {
  buildTimelineView,
  type TimelineResponse,
  type TimelineRow,
} from "../src/lib/timelineLayout.ts"

const TODAY = new Date(2026, 2, 1) // 01.03.2026, локальная дата

function row(overrides: Partial<TimelineRow> & { task_id: string; title: string }): TimelineRow {
  return {
    status: "IN_PROGRESS",
    status_raw: null,
    start_date: "2026-02-01",
    end_date: "2026-02-20",
    is_overdue: false,
    overdue_days: 0,
    on_critical_path: false,
    section_code: "АР",
    to_section_code: "КР",
    ...overrides,
  }
}

function payload(
  rows: TimelineRow[],
  criticalPath: TimelineResponse["critical_path"] = {
    available: false,
    reason: "В модели задачи нет связей «предшественник → последователь»",
    task_ids: [],
  },
): TimelineResponse {
  return {
    project_id: "p-1",
    range_start: rows[0]?.start_date ?? null,
    range_end: rows[rows.length - 1]?.end_date ?? null,
    rows,
    critical_path: criticalPath,
  }
}

test("данные без просрочек: ни одна полоса не красная", () => {
  const view = buildTimelineView(
    payload([
      row({ task_id: "1", title: "Сдать том 7", end_date: "2026-03-10" }),
      row({ task_id: "2", title: "Согласовать планировку", end_date: "2026-04-01" }),
    ]),
    TODAY,
  )

  assert.equal(view.isEmpty, false)
  assert.equal(view.bars.length, 2)
  assert.equal(view.overdueCount, 0)
  assert.deepEqual(view.bars.map((bar) => bar.isOverdue), [false, false])
})

test("данные с просрочкой: просроченная полоса помечена, закрытая — нет", () => {
  const view = buildTimelineView(
    payload([
      row({
        task_id: "1",
        title: "Просроченная",
        end_date: "2026-02-20",
        is_overdue: true,
        overdue_days: 9,
      }),
      row({
        task_id: "2",
        title: "Закрытая",
        end_date: "2026-02-20",
        status: "DONE",
      }),
    ]),
    TODAY,
  )

  const [overdue, closed] = view.bars
  assert.equal(overdue.isOverdue, true)
  assert.equal(overdue.overdueDays, 9)
  assert.equal(overdue.endLabel, "20.02.2026")
  assert.equal(closed.isOverdue, false)
  assert.equal(view.overdueCount, 1)
})

test("просрочка рисуется красным независимо от критического пути", () => {
  const view = buildTimelineView(
    payload([
      row({
        task_id: "1",
        title: "Просроченная",
        end_date: "2026-02-20",
        is_overdue: true,
        overdue_days: 9,
      }),
    ]),
    TODAY,
  )

  assert.equal(view.bars[0].isOverdue, true)
  assert.equal(view.bars[0].onCriticalPath, false)
})

test("критический путь недоступен: причина есть, жирных полос нет", () => {
  const view = buildTimelineView(
    payload(
      [
        row({ task_id: "1", title: "А", end_date: "2026-03-10" }),
        row({ task_id: "2", title: "Б", end_date: "2026-03-20" }),
      ],
      {
        available: false,
        reason: "В модели задачи нет связей «предшественник → последователь»",
        task_ids: [],
      },
    ),
    TODAY,
  )

  assert.equal(view.criticalPathAvailable, false)
  assert.match(view.criticalPathReason ?? "", /зависимост|связей/)
  assert.equal(view.onCriticalPathCount, 0)
  assert.deepEqual(view.bars.map((bar) => bar.onCriticalPath), [false, false])
})

test("критический путь доступен: жирными становятся только помеченные строки", () => {
  const view = buildTimelineView(
    payload(
      [
        row({
          task_id: "1",
          title: "Критическая",
          end_date: "2026-03-10",
          on_critical_path: true,
        }),
        row({ task_id: "2", title: "Обычная", end_date: "2026-03-20" }),
      ],
      { available: true, reason: null, task_ids: ["1"] },
    ),
    TODAY,
  )

  assert.equal(view.criticalPathAvailable, true)
  assert.equal(view.criticalPathReason, null)
  assert.equal(view.onCriticalPathCount, 1)
  assert.equal(view.bars[0].onCriticalPath, true)
  assert.equal(view.bars[1].onCriticalPath, false)
})

test("признак критического пути строки игнорируется, если расчёт недоступен", () => {
  const view = buildTimelineView(
    payload([
      row({
        task_id: "1",
        title: "Помечена ошибочно",
        end_date: "2026-03-10",
        on_critical_path: true,
      }),
    ]),
    TODAY,
  )

  assert.equal(view.criticalPathAvailable, false)
  assert.equal(view.bars[0].onCriticalPath, false)
})

test("пустой проект не ломает страницу", () => {
  const view = buildTimelineView(payload([]), TODAY)

  assert.equal(view.isEmpty, true)
  assert.deepEqual(view.bars, [])
  assert.deepEqual(view.unscheduled, [])
  assert.deepEqual(view.months, [])
  assert.equal(view.overdueCount, 0)
  assert.equal(view.criticalPathAvailable, false)
  assert.ok(view.criticalPathReason)
})

test("задача без срока уходит в список «без срока», а не в шкалу", () => {
  const view = buildTimelineView(
    payload([
      row({ task_id: "1", title: "Без срока", end_date: null }),
      row({ task_id: "2", title: "Со сроком", end_date: "2026-03-10" }),
    ]),
    TODAY,
  )

  assert.deepEqual(view.unscheduled.map((item) => item.title), ["Без срока"])
  assert.deepEqual(view.bars.map((bar) => bar.title), ["Со сроком"])
})

test("шкала строится по данным и включает сегодняшний день", () => {
  const view = buildTimelineView(
    payload([
      row({
        task_id: "1",
        title: "Старая",
        start_date: "2026-01-05",
        end_date: "2026-01-20",
      }),
    ]),
    TODAY,
  )

  assert.equal(view.bars[0].leftPct, 0)
  assert.equal(view.bars[0].widthPct > 0, true)
  assert.equal(view.rangeStartLabel, "05.01.2026")
  assert.equal(view.rangeEndLabel, "01.03.2026") // сегодня входит в шкалу
  assert.ok(view.todayPct > 95 && view.todayPct < 100)
  assert.ok(view.months.some((tick) => tick.label === "фев 2026"))
})

test("проценты полосы не выходят за шкалу", () => {
  const view = buildTimelineView(
    payload([
      row({ task_id: "1", title: "А", start_date: "2026-02-01", end_date: "2026-02-10" }),
      row({ task_id: "2", title: "Б", start_date: "2026-02-15", end_date: "2026-03-05" }),
    ]),
    TODAY,
  )

  for (const bar of view.bars) {
    assert.ok(bar.leftPct >= 0 && bar.leftPct <= 100, `leftPct=${bar.leftPct}`)
    assert.ok(bar.widthPct > 0)
    assert.ok(bar.leftPct + bar.widthPct <= 101, `right=${bar.leftPct + bar.widthPct}`)
  }
})
