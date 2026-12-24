import assert from "node:assert/strict"
import test from "node:test"

import {
  PENDING_DATA_SECURITY_VIEW,
  RF_AVAILABILITY_NO_DATA,
  describeDataSecurityLevel,
  describeLlmSettings,
  describeLlmStatus,
  describePlacement,
  describeProviderPolicy,
  evaluateAiCall,
  isKnownDataSecurityLevel,
  providerLabel,
  resolveActiveLlmSettings,
} from "../src/lib/aiSecurity.ts"

// ====== G-F03: светофор данных проекта ======

test("green/yellow/red: текст, тон и явное предупреждение", () => {
  const green = describeDataSecurityLevel("green")
  assert.equal(green.key, "green")
  assert.equal(green.tone, "done")
  assert.match(green.label, /зелёный/i)
  assert.equal(green.warning, null)

  const yellow = describeDataSecurityLevel("yellow")
  assert.equal(yellow.key, "yellow")
  assert.equal(yellow.tone, "review")
  assert.match(yellow.label, /жёлтый/i)
  assert.ok(yellow.warning)
  assert.match(yellow.warning, /внешн/i)
  assert.match(yellow.warning, /запрещен/i)

  const red = describeDataSecurityLevel("red")
  assert.equal(red.key, "red")
  assert.equal(red.tone, "attention")
  assert.match(red.label, /красный/i)
  assert.ok(red.ariaLabel.length > 0)
  assert.ok(red.warning)
  assert.match(red.warning, /внешняя модель запрещена/i)
  assert.match(red.warning, /локальн/i)
})

test("null/undefined/неизвестное значение — «не задан», не зелёный и не разрешён", () => {
  for (const value of [null, undefined, "", "purple", "GREEN", 1, {}]) {
    const view = describeDataSecurityLevel(value)
    assert.equal(view.key, "unset")
    assert.notEqual(view.tone, "done")
    assert.match(view.label, /не задан/i)
    assert.match(view.description, /классификация не выполнена/i)
    assert.ok(view.warning)
    assert.match(view.warning, /запрещен/i)
    assert.equal(isKnownDataSecurityLevel(value), false)
  }
  assert.equal(isKnownDataSecurityLevel("red"), true)
  assert.equal(isKnownDataSecurityLevel(null), false)
})

test("уровень ещё грузится — «загрузка», не «не задан» и не зелёный", () => {
  assert.equal(PENDING_DATA_SECURITY_VIEW.tone, "wait")
  assert.match(PENDING_DATA_SECURITY_VIEW.label, /загрузка/i)
  assert.equal(PENDING_DATA_SECURITY_VIEW.warning, null)
})

// ====== G-F03: провайдер, модель, placement ======

test("placement: local/external/неизвестно; null не считается локальным", () => {
  const local = describePlacement("local")
  assert.equal(local.key, "local")
  assert.equal(local.label, "Локальный контур")
  assert.notEqual(local.tone, "done")

  const external = describePlacement("external")
  assert.equal(external.key, "external")
  assert.equal(external.label, "Внешний контур")

  for (const value of [null, undefined, "", "cloud", "LOCAL", 0]) {
    const unknown = describePlacement(value)
    assert.equal(unknown.key, "unknown")
    assert.match(unknown.label, /не задано/i)
    assert.match(unknown.label, /неизвестно/i)
    assert.equal(unknown.tone, "wait")
    assert.match(unknown.description, /не считается разрешённым/i)
  }
})

test("провайдер: известные подписи, пусто — «не задано», чужое — «неизвестный»", () => {
  assert.equal(providerLabel("qwen"), "Qwen (локальная)")
  assert.equal(providerLabel("openai_compatible"), "OpenAI-совместимый")
  assert.equal(providerLabel(null), "не задано")
  assert.equal(providerLabel(undefined), "не задано")
  assert.equal(providerLabel("   "), "не задано")
  assert.match(providerLabel("anthropic"), /неизвестный провайдер/)
  assert.match(providerLabel("anthropic"), /anthropic/)
})

test("строка настройки: null-поля показываются как «не задано», без подстановки", () => {
  const empty = describeLlmSettings({})
  assert.equal(empty.providerLabel, "не задано")
  assert.equal(empty.modelLabel, "не задано")
  assert.equal(empty.placement.key, "unknown")
  assert.equal(empty.active, false)
  assert.match(empty.policy.allowedDataClasses, /неизвестно/i)

  const nullRow = describeLlmSettings({
    provider: null,
    model_name: null,
    placement: null,
    is_active: null,
  })
  assert.equal(nullRow.providerLabel, "не задано")
  assert.equal(nullRow.modelLabel, "не задано")
  assert.equal(nullRow.placement.key, "unknown")
})

test("строка настройки: заполненные поля и контур", () => {
  const row = describeLlmSettings({
    provider: "qwen",
    model_name: " qwen2.5:7b ",
    placement: "local",
    is_active: true,
  })
  assert.equal(row.providerLabel, "Qwen (локальная)")
  assert.equal(row.modelLabel, "qwen2.5:7b")
  assert.equal(row.placement.key, "local")
  assert.equal(row.active, true)
  assert.match(row.policy.allowedDataClasses, /red, yellow, green/)
})

test("допустимые классы данных по политике G-B01 (справочная маркировка)", () => {
  const qwenLocal = describeProviderPolicy("qwen", "local")
  assert.match(qwenLocal.allowedDataClasses, /red, yellow, green/)

  const qwenExternal = describeProviderPolicy("qwen", "external")
  assert.match(qwenExternal.allowedDataClasses, /green/)
  assert.match(qwenExternal.allowedDataClasses, /red и yellow — запрещено/)

  const openaiLocal = describeProviderPolicy("openai_compatible", "local")
  assert.match(openaiLocal.allowedDataClasses, /red — запрещено/)

  const openaiExternal = describeProviderPolicy("openai_compatible", "external")
  assert.match(openaiExternal.allowedDataClasses, /green/)
  assert.match(openaiExternal.allowedDataClasses, /red и yellow — запрещено/)

  // placement=null: нельзя утверждать допустимость или локальность.
  for (const provider of ["qwen", "openai_compatible", null, "anthropic"]) {
    const unknown = describeProviderPolicy(provider, null)
    assert.match(unknown.allowedDataClasses, /неизвестно/i)
    assert.doesNotMatch(unknown.allowedDataClasses, /red, yellow, green/)
  }
  assert.match(describeProviderPolicy(null, null).allowedDataClasses, /не задан/)
  assert.match(
    describeProviderPolicy("anthropic", "local").allowedDataClasses,
    /не поддерживается/,
  )

  // «доступен в РФ» API не отдаёт — везде «нет данных», не подтверждение.
  for (const notes of [qwenLocal, qwenExternal, openaiLocal, openaiExternal]) {
    assert.equal(notes.rfAvailability, RF_AVAILABILITY_NO_DATA)
    assert.match(notes.rfAvailability, /нет данных/)
  }
})

// ====== Статус активного провайдера ======

test("статус без активного провайдера: «не задано»/«неизвестно», health не подменяется", () => {
  const view = describeLlmStatus(
    {
      provider: null,
      model_name: null,
      is_active: false,
      healthy: false,
    },
    [],
  )
  assert.equal(view.configured, false)
  assert.equal(view.providerLabel, "не задано")
  assert.equal(view.modelLabel, "не задано")
  assert.equal(view.placement.key, "unknown")
  assert.equal(view.healthyLabel, "Недоступен")
  assert.equal(view.healthyTone, "attention")
})

test("статус провайдера: placement берётся только из активной строки настроек", () => {
  const status = {
    provider: "openai_compatible",
    model_name: "gpt-x",
    is_active: true,
    healthy: true,
  }
  const view = describeLlmStatus(status, [
    {
      provider: "openai_compatible",
      model_name: "gpt-x",
      placement: "external",
      is_active: true,
    },
    {
      provider: "qwen",
      model_name: "qwen2.5:7b",
      placement: "local",
      is_active: false,
    },
  ])
  assert.equal(view.configured, true)
  assert.equal(view.providerLabel, "OpenAI-совместимый")
  assert.equal(view.modelLabel, "gpt-x")
  assert.equal(view.placement.key, "external")
  assert.equal(view.healthyLabel, "Доступен")
  assert.equal(view.healthyTone, "done")
  assert.match(view.policy.allowedDataClasses, /red и yellow — запрещено/)
})

test("статус без строк настроек/с null placement — «неизвестно», не local", () => {
  const status = {
    provider: "qwen",
    model_name: "qwen2.5:7b",
    is_active: true,
    healthy: true,
  }
  for (const rows of [undefined, null, [], [
    { provider: "qwen", model_name: "qwen2.5:7b", placement: "local", is_active: false },
  ], [
    { provider: "qwen", model_name: "qwen2.5:7b", placement: null, is_active: true },
  ], [
    { provider: "openai_compatible", model_name: "gpt-x", placement: "external", is_active: true },
  ]]) {
    const view = describeLlmStatus(status, rows as never)
    assert.equal(view.configured, true)
    assert.equal(view.placement.key, "unknown")
    assert.match(view.placement.label, /не задано/i)
    assert.match(view.policy.allowedDataClasses, /неизвестно/i)
  }
})

test("resolveActiveLlmSettings: совпадение по провайдеру и модели, иначе null", () => {
  const rows = [
    { provider: "qwen", model_name: "old", placement: "local", is_active: false },
    { provider: "qwen", model_name: "new", placement: "external", is_active: true },
  ]
  assert.equal(
    resolveActiveLlmSettings({ provider: "qwen", model_name: "new" }, rows)?.placement,
    "external",
  )
  // Статус по другой модели того же активного провайдера — строка находится.
  assert.equal(
    resolveActiveLlmSettings({ provider: "qwen", model_name: "other" }, rows)?.placement,
    "external",
  )
  assert.equal(
    resolveActiveLlmSettings({ provider: "openai_compatible", model_name: "new" }, rows),
    null,
  )
  assert.equal(resolveActiveLlmSettings({ provider: null }, rows), null)
  assert.equal(resolveActiveLlmSettings(null, rows), null)
})

// ====== Предварительная оценка допустимости вызова ======

test("оценка: неизвестные поля никогда не дают «Разрешён»", () => {
  const forbiddenCases = [
    [null, { provider: "qwen", placement: "local" }],
    [undefined, { provider: "qwen", placement: "local" }],
    ["purple", { provider: "qwen", placement: "local" }],
    ["green", null],
    ["green", { provider: null, placement: "local" }],
    ["green", { provider: "anthropic", placement: "local" }],
  ] as const
  for (const [level, settings] of forbiddenCases) {
    const verdict = evaluateAiCall(level, settings)
    assert.equal(verdict.key, "forbidden")
    assert.equal(verdict.tone, "attention")
    assert.notEqual(verdict.label, "Разрешён")
    assert.ok(verdict.reason.length > 0)
  }

  for (const placement of [null, undefined, "", "cloud"]) {
    const verdict = evaluateAiCall("green", { provider: "qwen", placement })
    assert.equal(verdict.key, "unknown")
    assert.notEqual(verdict.label, "Разрешён")
    assert.match(verdict.reason, /не считается разрешённым/i)
  }
})

test("оценка: red запрещает внешнюю модель и не-qwen в локальном контуре", () => {
  assert.equal(
    evaluateAiCall("red", { provider: "qwen", placement: "external" }).key,
    "forbidden",
  )
  assert.equal(
    evaluateAiCall("red", { provider: "openai_compatible", placement: "external" }).key,
    "forbidden",
  )
  assert.equal(
    evaluateAiCall("red", { provider: "openai_compatible", placement: "local" }).key,
    "forbidden",
  )
  const allowed = evaluateAiCall("red", { provider: "qwen", placement: "local" })
  assert.equal(allowed.key, "allowed")
  assert.equal(allowed.label, "Разрешён")
})

test("оценка: yellow наружу запрещён, локальный контур допустим", () => {
  assert.equal(
    evaluateAiCall("yellow", { provider: "qwen", placement: "external" }).key,
    "forbidden",
  )
  assert.equal(
    evaluateAiCall("yellow", { provider: "openai_compatible", placement: "external" }).key,
    "forbidden",
  )
  assert.equal(
    evaluateAiCall("yellow", { provider: "openai_compatible", placement: "local" }).key,
    "allowed",
  )
})

test("оценка: green с внешним контуром — только «требует проверки endpoint»", () => {
  const verdict = evaluateAiCall("green", {
    provider: "openai_compatible",
    placement: "external",
  })
  assert.equal(verdict.key, "conditional")
  assert.equal(verdict.tone, "review")
  assert.match(verdict.reason, /https-endpoint/)
  assert.notEqual(verdict.label, "Разрешён")

  assert.equal(
    evaluateAiCall("green", { provider: "qwen", placement: "local" }).key,
    "allowed",
  )
})
