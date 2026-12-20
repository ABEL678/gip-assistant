import assert from "node:assert/strict"
import test from "node:test"

import {
  EMPTY_VALUE,
  LLM_CALL_LOG_LIMIT,
  LLM_CALL_OUTCOME_LABELS,
  LLM_CALL_REASON_LABELS,
  LLM_PROVIDER_LABELS,
  LLM_PROVIDER_VALUES,
  LLM_SENSITIVITY_LABELS,
  callLogRangeLabel,
  canGoNext,
  canGoPrev,
  formatCallTime,
  isValidUuid,
  modelLabel,
  nextCallLogOffset,
  normalizeCallLogParams,
  outcomeBadgeVariant,
  outcomeLabel,
  prevCallLogOffset,
  providerLabel,
  reasonLabel,
  sensitivityLabel,
  sensitivityTone,
  shortProjectId,
} from "../src/lib/llmCallLog.ts"

test("провайдеры: mock доступен, подписи из спеки, неизвестный код — как есть", () => {
  assert.deepEqual([...LLM_PROVIDER_VALUES], ["qwen", "openai_compatible", "mock"])
  assert.deepEqual(
    LLM_PROVIDER_VALUES.map((value) => LLM_PROVIDER_LABELS[value]),
    ["Qwen (локальная)", "OpenAI-совместимый", "Mock (dev/CI)"],
  )
  assert.equal(providerLabel("mock"), "Mock (dev/CI)")
  assert.equal(providerLabel("openai_compatible"), "OpenAI-совместимый")
  assert.equal(providerLabel(null), EMPTY_VALUE)
  assert.equal(providerLabel(""), EMPTY_VALUE)
  assert.equal(providerLabel("anthropic"), "anthropic")
})

test("исходы: русские подписи и различимые тона Badge", () => {
  assert.deepEqual(LLM_CALL_OUTCOME_LABELS, {
    ok: "Успех",
    refused: "Отказ",
    error: "Ошибка",
  })
  assert.equal(outcomeLabel("ok"), "Успех")
  assert.equal(outcomeLabel("refused"), "Отказ")
  assert.equal(outcomeLabel("error"), "Ошибка")
  assert.equal(outcomeLabel(null), EMPTY_VALUE)
  assert.equal(outcomeLabel("timeout"), "timeout")

  assert.equal(outcomeBadgeVariant("ok"), "secondary")
  assert.equal(outcomeBadgeVariant("refused"), "default")
  assert.equal(outcomeBadgeVariant("error"), "destructive")
  assert.equal(outcomeBadgeVariant("timeout"), "outline")
  assert.equal(
    new Set(["ok", "refused", "error"].map(outcomeBadgeVariant)).size,
    3,
    "три исхода не должны сливаться в один тон",
  )
})

test("уровни чувствительности: подписи, тоны и безопасный fallback", () => {
  assert.deepEqual(LLM_SENSITIVITY_LABELS, {
    green: "Зелёный",
    yellow: "Жёлтый",
    red: "Красный",
  })
  assert.equal(sensitivityLabel("green"), "Зелёный")
  assert.equal(sensitivityLabel("yellow"), "Жёлтый")
  assert.equal(sensitivityLabel("red"), "Красный")
  assert.equal(sensitivityLabel(null), EMPTY_VALUE)
  assert.equal(sensitivityLabel("purple"), "purple")

  assert.equal(sensitivityTone("green"), "done")
  assert.equal(sensitivityTone("yellow"), "review")
  assert.equal(sensitivityTone("red"), "attention")
  assert.equal(sensitivityTone("purple"), "wait")
  assert.equal(sensitivityTone(null), "wait")
})

test("причины отказа/ошибки: словарь спеки T16 §9, null → «—», неизвестное — как есть", () => {
  assert.equal(
    reasonLabel("yellow_external_forbidden"),
    "Жёлтый уровень × внешний LLM запрещён (ОВ-1)",
  )
  assert.equal(
    reasonLabel("red_external_forbidden"),
    "Красный уровень: внешний LLM запрещён",
  )
  assert.equal(reasonLabel("settings_unavailable"), "Нет активной настройки LLM")
  assert.equal(
    reasonLabel("adapter_unavailable"),
    "Не удалось подготовить провайдер (ключ/адаптер)",
  )
  assert.equal(reasonLabel("provider_error"), "Ошибка провайдера")
  assert.equal(Object.keys(LLM_CALL_REASON_LABELS).length, 5)

  assert.equal(reasonLabel(null), EMPTY_VALUE)
  assert.equal(reasonLabel(""), EMPTY_VALUE)
  assert.equal(reasonLabel("future_reason_code"), "future_reason_code")
})

test("время: формат ru-RU, пустое/невалидное значение → «—»", () => {
  const iso = "2026-12-20T19:00:00.123456+00:00"
  assert.equal(formatCallTime(iso), new Date(iso).toLocaleString("ru-RU"))
  assert.equal(formatCallTime(null), EMPTY_VALUE)
  assert.equal(formatCallTime(""), EMPTY_VALUE)
  assert.equal(formatCallTime("not-a-date"), EMPTY_VALUE)
})

test("проект и модель: короткий UUID (полный — в title), пустота → «—»", () => {
  const uuid = "5b0e2f10-8a55-4b8a-9f7c-1f0e2d3c4b5a"
  assert.equal(shortProjectId(uuid), "5b0e2f10…")
  assert.equal(shortProjectId("short"), "short")
  assert.equal(shortProjectId(null), EMPTY_VALUE)
  assert.equal(shortProjectId("   "), EMPTY_VALUE)

  assert.equal(modelLabel("gpt-4o-mini"), "gpt-4o-mini")
  assert.equal(modelLabel("  mock-1  "), "mock-1")
  assert.equal(modelLabel(null), EMPTY_VALUE)
  assert.equal(modelLabel(""), EMPTY_VALUE)
})

test("UUID проекта: канонический формат принимается, мусор/обрезок — нет", () => {
  assert.equal(isValidUuid("5b0e2f10-8a55-4b8a-9f7c-1f0e2d3c4b5a"), true)
  assert.equal(isValidUuid("  5B0E2F10-8A55-4B8A-9F7C-1F0E2D3C4B5A  "), true)
  assert.equal(isValidUuid("5b0e2f10-8a55-4b8a-9f7c"), false)
  assert.equal(isValidUuid("не-uuid"), false)
  assert.equal(isValidUuid(""), false)
  assert.equal(
    isValidUuid("5b0e2f10-8a55-4b8a-9f7c-1f0e2d3c4b5a-extra"),
    false,
  )
})

test("query журнала: undefined/пустые и default offset не уходят", () => {
  assert.deepEqual(normalizeCallLogParams({}), {})
  assert.deepEqual(
    normalizeCallLogParams({
      project_id: undefined,
      outcome: undefined,
      limit: undefined,
      offset: undefined,
    }),
    {},
  )
  assert.deepEqual(
    normalizeCallLogParams({ project_id: "", outcome: undefined, limit: 50, offset: 0 }),
    { limit: 50 },
  )
  assert.deepEqual(
    normalizeCallLogParams({ project_id: "  ", outcome: "ok", limit: 50, offset: 0 }),
    { outcome: "ok", limit: 50 },
  )
  assert.deepEqual(
    normalizeCallLogParams({
      project_id: "  5b0e2f10-8a55-4b8a-9f7c-1f0e2d3c4b5a ",
      outcome: "refused",
      limit: 50,
      offset: 50,
    }),
    {
      project_id: "5b0e2f10-8a55-4b8a-9f7c-1f0e2d3c4b5a",
      outcome: "refused",
      limit: 50,
      offset: 50,
    },
  )
  assert.deepEqual(normalizeCallLogParams({ limit: Number.NaN, offset: -10 }), {})
})

test("пагинация: границы назад/вперёд, шаг по limit, счётчик «Показано N из M»", () => {
  assert.equal(LLM_CALL_LOG_LIMIT, 50)

  assert.equal(canGoPrev(0), false)
  assert.equal(canGoPrev(50), true)
  assert.equal(canGoNext(0, 50, 120), true)
  assert.equal(canGoNext(50, 50, 120), true)
  assert.equal(canGoNext(100, 50, 120), false)
  assert.equal(canGoNext(0, 50, 50), false)
  assert.equal(canGoNext(0, 50, 51), true)
  assert.equal(canGoNext(0, 50, 0), false)
  assert.equal(canGoNext(0, 0, 10), false)

  assert.equal(nextCallLogOffset(0, 50), 50)
  assert.equal(nextCallLogOffset(50, 50), 100)
  assert.equal(prevCallLogOffset(100, 50), 50)
  assert.equal(prevCallLogOffset(50, 50), 0)
  assert.equal(prevCallLogOffset(20, 50), 0)
  assert.equal(prevCallLogOffset(0, 50), 0)

  assert.equal(callLogRangeLabel(50, 120), "Показано 50 из 120")
  assert.equal(callLogRangeLabel(20, 120), "Показано 20 из 120")
})
