import assert from "node:assert/strict"
import test from "node:test"

import {
  exportFallbackFilename,
  exportFormatsFor,
} from "../src/lib/cdeExport.ts"

test("форматы выгрузки: Excel и PDF, форматированный отчёт — только Excel", () => {
  assert.deepEqual(exportFormatsFor("comments"), ["xlsx", "pdf"])
  assert.deepEqual(exportFormatsFor("summary"), ["xlsx", "pdf"])
  assert.deepEqual(exportFormatsFor("analytics"), ["xlsx", "pdf"])
  assert.deepEqual(exportFormatsFor("report"), ["xlsx"])
})

test("имя файла по умолчанию соответствует виду и формату", () => {
  assert.equal(exportFallbackFilename("comments", "xlsx"), "Замечания.xlsx")
  assert.equal(exportFallbackFilename("comments", "pdf"), "Замечания.pdf")
  assert.equal(exportFallbackFilename("summary", "xlsx"), "Сводка.xlsx")
  assert.equal(exportFallbackFilename("analytics", "pdf"), "Аналитика.pdf")
  assert.equal(exportFallbackFilename("report", "xlsx"), "Отчёт.xlsx")
})
