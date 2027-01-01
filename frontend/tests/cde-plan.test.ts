import assert from "node:assert/strict"
import test from "node:test"

import {
  filenameFromDisposition,
  formatCount,
  kitsDonutSegments,
  sheetsDonutSegments,
} from "../src/lib/cdePlan.ts"

test("имя файла из Content-Disposition: filename*=UTF-8''…", () => {
  const name = filenameFromDisposition(
    "attachment; filename*=UTF-8''%D0%9F%D0%BB%D0%B0%D0%BD%20%D0%B2%D1%8B%D0%B4%D0%B0%D1%87%D0%B8.xlsx",
  )
  assert.equal(name, "План выдачи.xlsx")
  assert.equal(
    filenameFromDisposition('attachment; filename="plan.xlsx"'),
    "plan.xlsx",
  )
  assert.equal(filenameFromDisposition(null), null)
})

test("бублик комплектов: загружено + передано + план = всего", () => {
  const totals = {
    kits_total: 10,
    kits_loaded: 5,
    kits_passed: 2,
    kits_plan: 3,
    sheets_total: 100,
    sheets_vitro: 60,
    sheets_plan: 100,
    sheets_excess: 0,
    sheets_remaining: 40,
    sheets_done: 60,
  }
  const kits = kitsDonutSegments(totals)
  assert.equal(
    kits.reduce((sum, s) => sum + s.value, 0),
    totals.kits_total,
  )
  assert.deepEqual(
    kits.map((s) => s.name),
    ["Загружено в Витро", "Передан (вне Витро)", "План к загрузке"],
  )

  const sheets = sheetsDonutSegments(totals)
  assert.equal(
    sheets.reduce((sum, s) => sum + s.value, 0),
    totals.sheets_total,
  )
  // сверх плана остаток не отрицателен
  const excess = { ...totals, sheets_vitro: 120, sheets_excess: 20, sheets_remaining: 0, sheets_total: 120, sheets_done: 120 }
  assert.equal(
    sheetsDonutSegments(excess).reduce((sum, s) => sum + s.value, 0),
    excess.sheets_total,
  )
})

test("formatCount: пробелы как разделители тысяч", () => {
  assert.equal(formatCount(12880), "12 880")
  assert.equal(formatCount(0), "0")
  assert.equal(formatCount(null), "0")
})
