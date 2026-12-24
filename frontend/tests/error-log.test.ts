import assert from "node:assert/strict"
import test from "node:test"

import {
  formatErrorForLog,
  safeErrorLogFields,
  sanitizeUrlForLog,
} from "../src/lib/errorLog.ts"

// G-F08 / P2-02: в консоль попадают только метод, путь без query/fragment,
// статус и транспортный код. Body, headers/tokens, config и raw message — нет.

function assertNoLeak(output: string, secrets: string[]): void {
  for (const secret of secrets) {
    assert.equal(
      output.includes(secret),
      false,
      `в безопасный лог не должно попадать: ${secret}`,
    )
  }
}

test("ошибка Axios: логируются только метод, путь, статус и код", () => {
  const error = {
    name: "AxiosError",
    message: "LLM provider error: Иванов И.И., тел. +7 900 000-00-00",
    code: "ERR_BAD_RESPONSE",
    config: {
      method: "get",
      url: "/projects/42/rfi?access_token=SECRET-QUERY&email=ivanov@example.test",
      headers: { Authorization: "Bearer SECRET-TOKEN" },
      data: '{"password":"SECRET-PASSWORD"}',
    },
    response: {
      status: 502,
      data: {
        detail: "raw provider body: персональные данные",
        token: "SECRET-RESPONSE-TOKEN",
      },
      headers: { "set-cookie": "refresh=SECRET-COOKIE" },
    },
    request: {
      responseURL: "https://api.example.test/projects/42/rfi?access_token=SECRET-QUERY",
    },
  }

  const line = formatErrorForLog(error)
  assert.equal(line, "GET /projects/42/rfi status=502 code=ERR_BAD_RESPONSE")
  assertNoLeak(line, [
    "SECRET-QUERY",
    "SECRET-TOKEN",
    "SECRET-PASSWORD",
    "SECRET-RESPONSE-TOKEN",
    "SECRET-COOKIE",
    "provider error",
    "Иванов",
    "+7",
    "ivanov@example.test",
    "персональные данные",
    "Bearer",
    "Authorization",
    "password",
    "set-cookie",
  ])
  // Набор полей закрыт: новых ключей из тела/конфига в логе не появляется.
  assert.deepEqual(Object.keys(safeErrorLogFields(error)).sort(), [
    "code",
    "method",
    "path",
    "status",
  ])
})

test("абсолютный URL: origin, userinfo, query и fragment отбрасываются", () => {
  const line = formatErrorForLog({
    config: {
      method: "post",
      url: "https://user:SECRET-PASS@example.test/api/docs/7?token=SECRET-QUERY#SECRET-FRAGMENT",
    },
    response: { status: 401, data: { detail: "SECRET-BODY" } },
    code: "ERR_BAD_REQUEST",
    message: "SECRET-MESSAGE",
  })

  assert.equal(line, "POST /api/docs/7 status=401 code=ERR_BAD_REQUEST")
  assertNoLeak(line, [
    "SECRET-PASS",
    "SECRET-QUERY",
    "SECRET-FRAGMENT",
    "SECRET-BODY",
    "SECRET-MESSAGE",
    "user",
    "example.test",
    "https://",
  ])
})

test("сетевая ошибка без ответа: статус — прочерк, код сохраняется", () => {
  const line = formatErrorForLog({
    config: { method: "get", url: "/api/projects?token=SECRET-QUERY" },
    response: undefined,
    code: "ERR_NETWORK",
    message: "Network Error: SECRET-MESSAGE",
  })

  assert.equal(line, "GET /api/projects status=- code=ERR_NETWORK")
  assertNoLeak(line, ["SECRET-QUERY", "SECRET-MESSAGE", "Network Error"])
})

test("сырое сообщение и посторонние поля не попадают в лог", () => {
  const line = formatErrorForLog(
    new Error("падение провайдера: секретный промпт пользователя"),
  )
  assert.equal(line, "- - status=- code=-")
  assertNoLeak(line, ["провайдер", "секретный промпт", "Error"])
})

test("не-объекты и пустые значения не роняют форматтер", () => {
  for (const value of [null, undefined, "строка с ПД", 42, true, Symbol("x")]) {
    assert.equal(formatErrorForLog(value), "- - status=- code=-")
  }
})

test("нестандартные метод, статус и код отклоняются", () => {
  const line = formatErrorForLog({
    config: { method: "GET /evil?token=SECRET", url: "/api/x" },
    response: { status: 99 },
    code: "ERR_BAD\nINJECT",
  })
  assert.equal(line, "- /api/x status=- code=-")
  assertNoLeak(line, ["SECRET", "INJECT", "evil"])

  for (const status of [600, 0, -1, 200.5, "500", Number.NaN, Number.POSITIVE_INFINITY]) {
    const fields = safeErrorLogFields({
      config: { method: "GET", url: "/api/x" },
      response: { status },
    })
    assert.equal(fields.status, null, `статус ${String(status)} должен быть отброшен`)
  }
  for (const method of ["TRACE", "GET\r\nX-Evil: 1", "", "getter"]) {
    const fields = safeErrorLogFields({ config: { method, url: "/api/x" } })
    assert.equal(fields.method, null, `метод ${JSON.stringify(method)} должен быть отброшен`)
  }
  for (const code of ["err_lower", "ERR BAD", "A".repeat(65), "", "ТОКЕН"]) {
    const fields = safeErrorLogFields({ code })
    assert.equal(fields.code, null, `код ${JSON.stringify(code)} должен быть отброшен`)
  }
})

test("санитайзер URL оставляет только путь", () => {
  const cases: Array<[unknown, string | null]> = [
    ["/api/projects?token=SECRET", "/api/projects"],
    ["/api/projects#SECRET", "/api/projects"],
    ["https://user:pass@host.example/api/x?token=SECRET#frag", "/api/x"],
    ["//host.example/api/x?token=SECRET", "/api/x"],
    ["api/x?token=SECRET", "/api/x"],
    ["?token=SECRET", "/"],
    ["", null],
    ["   ", null],
    [null, null],
    [undefined, null],
    [123, null],
    [{ url: "/api/x?token=SECRET" }, null],
  ]
  for (const [input, expected] of cases) {
    assert.equal(sanitizeUrlForLog(input), expected, `URL ${JSON.stringify(input)}`)
  }
})

test("битый URL и длинный путь не ломают лог и не протаскивают query", () => {
  const malformed = sanitizeUrlForLog("http://[bad/pa\nth?token=SECRET-QUERY#SECRET-FRAG")
  assert.equal(malformed, "/path")
  assertNoLeak(malformed ?? "", ["SECRET", "token", "\n"])

  const longPath = `/api/${"a".repeat(500)}?token=SECRET`
  const sanitized = sanitizeUrlForLog(longPath)
  assert.ok(sanitized)
  assert.equal(sanitized.length, 301)
  assert.equal(sanitized.endsWith("…"), true)
  assertNoLeak(sanitized, ["SECRET", "token"])
})
