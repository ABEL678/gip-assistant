import assert from "node:assert/strict"
import test from "node:test"

import {
  EMPTY_CDE_FILTERS,
  applyFilterChange,
  cdeFiltersToApi,
  cdeFiltersToSearchParams,
  parseCdeFilters,
} from "../src/lib/cdeFilters.ts"

test("фильтры читаются из URL и возвращаются в URL (ссылка воспроизводит вид)", () => {
  const search = new URLSearchParams(
    "discipline=02_%D0%9A%D0%A0&complex=%D0%90%D0%A2-%D0%A0%D0%94-%D0%9A%D0%96-1&q=%D0%BA%D0%B0%D0%B1%D0%B5%D0%BB%D1%8C",
  )
  const parsed = parseCdeFilters(search)
  assert.equal(parsed.discipline, "02_КР")
  assert.equal(parsed.complex, "АТ-РД-КЖ-1")
  assert.equal(parsed.q, "кабель")

  const serialized = cdeFiltersToSearchParams(parsed)
  const roundtrip = parseCdeFilters(new URLSearchParams(serialized))
  assert.deepEqual(roundtrip, parsed)
  // пустые значения не попадают в URL
  assert.equal("section" in serialized, false)
})

test("пустой URL даёт пустые фильтры", () => {
  assert.deepEqual(parseCdeFilters(new URLSearchParams("")), {
    ...EMPTY_CDE_FILTERS,
  })
})

test("каскад: смена верхнего уровня сбрасывает нижние", () => {
  const initial = {
    ...EMPTY_CDE_FILTERS,
    discipline: "02_КР",
    section: "КР",
    location: "00",
    complex: "АТ-РД-КЖ1-С-00",
    marka: "КЖ1",
    q: "кабель",
  }
  const afterDiscipline = applyFilterChange(initial, "discipline", "03_ЭС")
  assert.equal(afterDiscipline.discipline, "03_ЭС")
  assert.equal(afterDiscipline.section, "")
  assert.equal(afterDiscipline.location, "")
  assert.equal(afterDiscipline.complex, "")
  assert.equal(afterDiscipline.marka, "")
  // поиск не сбрасывается
  assert.equal(afterDiscipline.q, "кабель")

  const afterLocation = applyFilterChange(initial, "location", "01")
  assert.equal(afterLocation.complex, "")
  assert.equal(afterLocation.marka, "")
  assert.equal(afterLocation.section, "КР")

  const afterComplex = applyFilterChange(initial, "complex", "АТ-РД-ОВ1-С-00")
  assert.equal(afterComplex.marka, "")
  assert.equal(afterComplex.complex, "АТ-РД-ОВ1-С-00")
})

test("фильтры UI → query-параметры API (массивы и одиночные)", () => {
  const api = cdeFiltersToApi({
    ...EMPTY_CDE_FILTERS,
    discipline: "02_КР",
    sheet_group: "B — к сдаче",
    marka: "КЖ1",
    q: "кабель",
  })
  assert.deepEqual(api, {
    discipline: ["02_КР"],
    sheet_group: ["B — к сдаче"],
    marka: "КЖ1",
    q: "кабель",
  })
  assert.deepEqual(cdeFiltersToApi({ ...EMPTY_CDE_FILTERS }), {})
})
