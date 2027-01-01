import assert from "node:assert/strict"
import test from "node:test"

import {
  CDE_SORTABLE,
  nextCdeSort,
  sortIndicator,
  virtualWindow,
} from "../src/lib/cdeTable.ts"

test("сортировка: новая колонка — asc, повтор — desc, третий клик — сброс на id asc", () => {
  const initial = { sort: "id", order: "asc" as const }
  const byComplex = nextCdeSort(initial, "complex")
  assert.deepEqual(byComplex, { sort: "complex", order: "asc" })

  const desc = nextCdeSort(byComplex, "complex")
  assert.deepEqual(desc, { sort: "complex", order: "desc" })

  const reset = nextCdeSort(desc, "complex")
  assert.deepEqual(reset, { sort: "id", order: "asc" })

  // клик по id при уже выбранном id desc — сброс на id asc
  assert.deepEqual(nextCdeSort({ sort: "id", order: "desc" }, "id"), {
    sort: "id",
    order: "asc",
  })
})

test("сортировка: несортируемые колонки не меняют состояние", () => {
  const state = { sort: "id", order: "asc" as const }
  assert.deepEqual(nextCdeSort(state, "comment"), state)
  assert.deepEqual(nextCdeSort(state, "sheet_group"), state)
  assert.equal(CDE_SORTABLE.comment, null)
})

test("индикатор сортировки соответствует полю и направлению", () => {
  assert.equal(sortIndicator("id", "asc", "id"), "▲")
  assert.equal(sortIndicator("id", "desc", "id"), "▼")
  assert.equal(sortIndicator("id", "asc", "complex"), "")
  assert.equal(sortIndicator("id", "asc", "comment"), "")
})

test("виртуальное окно: пустой список — пустое окно", () => {
  assert.deepEqual(virtualWindow(0, 0, 500, 48), {
    start: 0,
    end: 0,
    top: 0,
    bottom: 0,
  })
})

test("виртуальное окно: начало списка включает overscan и нижнюю распорку", () => {
  const w = virtualWindow(1000, 0, 480, 48, 6)
  assert.equal(w.start, 0)
  assert.equal(w.end, 0 + Math.ceil(480 / 48) + 1 + 6)
  assert.equal(w.top, 0)
  assert.equal(w.bottom, (1000 - w.end) * 48)
})

test("виртуальное окно: середина списка центрируется вокруг scrollTop", () => {
  const w = virtualWindow(1000, 48 * 500, 480, 48, 6)
  assert.ok(w.start <= 500)
  assert.ok(w.end > 500)
  assert.equal(w.top, w.start * 48)
  assert.equal(w.bottom, (1000 - w.end) * 48)
  // видимые строки внутри окна
  assert.ok(500 >= w.start && 500 < w.end)
})

test("виртуальное окно: конец списка — окно сжато, нижней распорки нет", () => {
  const w = virtualWindow(10, 48 * 100, 480, 48, 6)
  assert.equal(w.end, 10)
  assert.equal(w.bottom, 0)
  assert.ok(w.start >= 0 && w.start <= w.end)
  assert.equal(w.top, w.start * 48)
})
