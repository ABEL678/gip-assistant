import { expect, test, type Page, type Route } from "@playwright/test"

/**
 * Сценарий 6.4: запуск шаблона → paused_human → одобрение → succeeded.
 *
 * BFF GIP полностью замокан через `page.route`: реальные сеть, СОД и LLM не
 * используются. Проверяется: запуск шаблона создаёт граф и запуск с
 * `Idempotency-Key`, HITL-форма отправляет resume, опрос доходит до
 * терминального статуса, трасса/replay читает только GET и не шлёт POST
 * запуска/cancel/resume.
 */

const PROJECT = "p1"
const BASE = `/api/agent-builder/projects/${PROJECT}`
const USER = {
  id: "u-1",
  name: "ГИП",
  email: "gip@example.com",
  role: "GIP",
  is_admin: false,
  email_verified: true,
}
const PROJECT_ROW = { id: PROJECT, name: "Объект 1", code: "P-1", stage: "PD" }
const GRAPH_JSON = {
  schema_version: 1,
  id: "7",
  name: "QA-агент",
  mode: "workflow",
  nodes: [
    { id: "start", type: "start", data: {}, position: { x: 0, y: 0 } },
    { id: "human_1", type: "human", data: { prompt: "Подтвердите ответ" }, position: { x: 200, y: 0 } },
    { id: "end", type: "end", data: {}, position: { x: 400, y: 0 } },
  ],
  edges: [],
  settings: {
    max_steps: 20,
    max_tokens: 10000,
    max_cost: null,
    timeout_seconds: 120,
    on_error: "fail",
  },
}

interface RunRow {
  id: number
  status: string
  graph_id: number
  graph_version: number
  input: Record<string, unknown>
  created_at: string
  tokens_in: number
  tokens_out: number
  output?: Record<string, unknown>
}

function json(route: Route, status: number, body: unknown) {
  return route.fulfill({
    status,
    contentType: "application/json",
    body: JSON.stringify(body),
  })
}

test("запуск шаблона → paused_human → одобрение → succeeded; replay только читает GET", async ({
  page,
}: { page: Page }) => {
  let phase: "running" | "paused" | "done" = "running"
  let run: RunRow | null = null
  const runs: RunRow[] = []
  const writes: { method: string; path: string; idempotencyKey?: string; body?: unknown }[] = []
  const eventCalls: number[] = []
  const createdGraphs: unknown[] = []

  const eventsPage = (afterSeq: number) => {
    if (phase === "done" && afterSeq >= 3) {
      return {
        schema_version: "agent-builder-v1",
        run_id: 42,
        status: "succeeded",
        is_terminal: true,
        events: [
          { seq: 4, type: "human.decision", payload: { node_id: "human_1", decision: "approve" } },
          { seq: 5, type: "run.finished", payload: { status: "succeeded" } },
        ],
        next_after_seq: 5,
        has_more: false,
      }
    }
    if (phase === "running" && afterSeq < 2) {
      return {
        schema_version: "agent-builder-v1",
        run_id: 42,
        status: "running",
        is_terminal: false,
        events: [
          { seq: 1, type: "run.started", payload: {} },
          { seq: 2, type: "node.started", payload: { node_id: "human_1" } },
        ],
        next_after_seq: 2,
        has_more: false,
      }
    }
    if (phase !== "done") {
      phase = "paused"
      return {
        schema_version: "agent-builder-v1",
        run_id: 42,
        status: "paused_human",
        is_terminal: false,
        events: [
          {
            seq: 3,
            type: "human.requested",
            payload: {
              node_id: "human_1",
              message: "Подтвердите ответ агента",
              options: ["approve", "reject", "edit"],
              data: { answer: "Черновик ответа" },
            },
          },
        ],
        next_after_seq: 3,
        has_more: false,
      }
    }
    return {
      schema_version: "agent-builder-v1",
      run_id: 42,
      status: "paused_human",
      is_terminal: false,
      events: [],
      next_after_seq: afterSeq,
      has_more: false,
    }
  }

  // Только реальные API-пути: не перехватываем модули Vite `/src/api/*.ts`.
  await page.route(/\/api\/(?:auth|projects|agent-builder)\//, async (route) => {
    const request = route.request()
    const method = request.method()
    const url = new URL(request.url())
    const path = url.pathname

    if (method === "POST" && path === "/api/auth/refresh") {
      await json(route, 200, { access_token: "e2e-access-token", token_type: "bearer", user: USER })
      return
    }
    if (method === "POST" && path !== "/api/auth/refresh") {
      const key = request.headers()["idempotency-key"]
      writes.push({ method, path, idempotencyKey: key, body: request.postDataJSON() })
    }

    if (method === "GET" && path === `/api/projects/${PROJECT}`) {
      await json(route, 200, PROJECT_ROW)
      return
    }
    if (method === "GET" && path === "/api/agent-builder/meta") {
      await json(route, 200, { enabled: true, schema_version: "1" })
      return
    }
    if (method === "GET" && path === `${BASE}/graphs`) {
      const graphs = createdGraphs.length > 0 ? createdGraphs : []
      await json(route, 200, { schema_version: "1", graphs, count: graphs.length })
      return
    }
    if (method === "GET" && path === `${BASE}/templates`) {
      await json(route, 200, {
        schema_version: "1",
        templates: [
          {
            id: "builtin:qa",
            name: "QA-агент",
            description: "Проверки",
            mode: "workflow",
            builtin: true,
            graph_json: GRAPH_JSON,
          },
        ],
        count: 1,
      })
      return
    }
    if (method === "GET" && path === `${BASE}/runs`) {
      await json(route, 200, { schema_version: "1", runs, count: runs.length })
      return
    }
    if (method === "POST" && path === `${BASE}/graphs`) {
      const body = request.postDataJSON() as { name: string; mode?: string }
      const graph = { id: 9, name: body.name, mode: body.mode ?? "workflow", current_version: 1 }
      createdGraphs.push(graph)
      await json(route, 201, { schema_version: "1", graph: { ...graph, graph_json: GRAPH_JSON }, version: 1 })
      return
    }
    if (method === "POST" && path === `${BASE}/runs`) {
      run = {
        id: 42,
        status: "running",
        graph_id: 9,
        graph_version: 1,
        input: { query: "Проверь RFI" },
        created_at: "2026-12-25T10:00:00Z",
        tokens_in: 0,
        tokens_out: 0,
      }
      runs.unshift(run)
      phase = "running"
      await json(route, 201, { schema_version: "1", run })
      return
    }
    if (method === "GET" && path === `${BASE}/runs/42`) {
      const status = phase === "done" ? "succeeded" : phase === "paused" ? "paused_human" : "running"
      await json(route, 200, {
        schema_version: "1",
        run: {
          ...(run ?? { id: 42, graph_id: 9, graph_version: 1, created_at: "2026-12-25T10:00:00Z" }),
          status,
          tokens_in: phase === "done" ? 12 : 0,
          tokens_out: phase === "done" ? 8 : 0,
          output: phase === "done" ? { answer: "Готово" } : undefined,
        },
      })
      return
    }
    if (method === "GET" && path === `${BASE}/runs/42/events`) {
      const afterSeq = Number(url.searchParams.get("after_seq") ?? "0")
      eventCalls.push(afterSeq)
      await json(route, 200, eventsPage(afterSeq))
      return
    }
    if (method === "POST" && path === `${BASE}/runs/42/resume`) {
      phase = "done"
      await json(route, 200, {
        schema_version: "1",
        run: {
          ...(run as RunRow),
          status: "running",
        },
      })
      return
    }
    if (method === "GET" && path === `${BASE}/runs/42/trace`) {
      await json(route, 200, {
        schema_version: "1",
        run_id: 42,
        run: { id: 42, status: "succeeded", graph_id: 9 },
        events: [
          { seq: 1, type: "run.started", payload: {} },
          { seq: 2, type: "node.started", payload: { node_id: "human_1" } },
          {
            seq: 3,
            type: "human.requested",
            payload: {
              node_id: "human_1",
              message: "Подтвердите ответ агента",
              options: ["approve", "reject", "edit"],
              data: { answer: "Черновик ответа" },
            },
          },
          { seq: 4, type: "human.decision", payload: { node_id: "human_1", decision: "approve" } },
          { seq: 5, type: "run.finished", payload: { status: "succeeded" } },
        ],
        spans: [
          {
            id: 1,
            parent_id: null,
            node_id: "human_1",
            kind: "node",
            name: "Шаг подтверждения",
            status: "ok",
            duration_ms: 1500,
            model: null,
            tokens_in: null,
            tokens_out: null,
            meta: { prompt: "[masked]" },
          },
          {
            id: 2,
            parent_id: 1,
            node_id: "human_1",
            kind: "llm",
            name: "LLM-шаг",
            status: "ok",
            duration_ms: 1200,
            model: "demo-model",
            tokens_in: 12,
            tokens_out: 8,
            meta: { response: "[masked]" },
          },
        ],
        summary: { tokens_in: 12, tokens_out: 8 },
      })
      return
    }
    await json(route, 404, { detail: "Объект не найден" })
  })

  const pageErrors: string[] = []
  page.on("pageerror", (error) => pageErrors.push(String(error)))

  await page.goto(`/projects/${PROJECT}/agents/runs`)
  await expect(page.getByRole("heading", { name: /Агенты/ })).toBeVisible()

  // Памятка «Как создать агента: 5 шагов»: раскрыта по умолчанию и сворачивается.
  const guide = page.getByTestId("agent-builder-guide")
  await expect(guide).toBeVisible()
  await expect(guide.getByText("Как создать агента: 5 шагов")).toBeVisible()
  await expect(guide.getByRole("listitem")).toHaveCount(5)
  await expect(guide).toContainText(
    "Графы и запуски хранятся в СОД: созданное в СОД видно здесь, а созданное здесь — в СОД.",
  )
  await guide.locator("summary").click()
  await expect(guide).not.toHaveAttribute("open")
  await guide.locator("summary").click()
  await expect(guide).toHaveAttribute("open", "")

  // Лента разделов проекта: короткие подписи, без горизонтального скролла (flex-wrap).
  const sectionNav = page.getByRole("navigation", { name: "Разделы проекта" })
  await expect(sectionNav).toBeVisible()
  await expect(sectionNav.getByRole("link", { name: "Упр. решения" })).toBeVisible()
  await expect(sectionNav.getByRole("link", { name: "Задачи", exact: true })).toBeVisible()
  await expect(sectionNav.getByRole("link", { name: "Управленческие решения" })).toHaveCount(0)
  const strip = page.getByTestId("project-sections")
  await expect(strip.getByRole("link")).toHaveCount(16)

  const navLayout = () =>
    strip.evaluate((el) => {
      const box = el.getBoundingClientRect()
      const links = Array.from(el.querySelectorAll("a"))
      return {
        scrollWidth: el.scrollWidth,
        clientWidth: el.clientWidth,
        flexWrap: getComputedStyle(el).flexWrap,
        overflowX: getComputedStyle(el).overflowX,
        outOfBounds: links.filter((a) => {
          const rect = a.getBoundingClientRect()
          return (
            rect.left < box.left - 0.5 ||
            rect.right > box.right + 0.5 ||
            rect.bottom > box.bottom + 0.5
          )
        }).length,
        rows: new Set(links.map((a) => Math.round(a.getBoundingClientRect().top))).size,
      }
    })

  // Широкий экран — одна строка; узкий — перенос на две строки; скролла нет ни там, ни там.
  for (const width of [1280, 900]) {
    await page.setViewportSize({ width, height: 720 })
    const layout = await navLayout()
    expect(layout.flexWrap).toBe("wrap")
    expect(layout.overflowX).toBe("visible")
    expect(layout.scrollWidth).toBeLessThanOrEqual(layout.clientWidth)
    expect(layout.outOfBounds).toBe(0)
    if (width === 1280) expect(layout.rows).toBe(1)
    if (width === 900) expect(layout.rows).toBeGreaterThanOrEqual(2)
  }
  await page.setViewportSize({ width: 1280, height: 720 })

  const target = page.getByTestId("agent-run-target")
  await expect(target).toBeEnabled()
  await expect(target).toHaveValue("template:builtin:qa")
  await page.getByTestId("agent-run-input").fill('{"query":"Проверь RFI"}')

  // Запуск шаблона: POST graphs (создание графа) + POST runs с Idempotency-Key.
  await page.getByTestId("agent-run-submit").click()
  await expect(page.getByTestId("agent-run-monitor")).toBeVisible()

  // Опрос after_seq: running → paused_human → форма HITL.
  await expect(page.getByTestId("agent-run-status")).toContainText("Ждёт решения человека")
  await expect(page.getByTestId("agent-hitl-form")).toBeVisible()
  await expect(page.getByTestId("agent-hitl-message")).toContainText("Подтвердите ответ агента")
  await expect(page.getByTestId("agent-hitl-data-preview")).toContainText("Черновик ответа")

  const graphPost = writes.find((item) => item.path === `${BASE}/graphs`)
  const runPost = writes.find((item) => item.path === `${BASE}/runs`)
  expect(graphPost).toBeTruthy()
  expect(runPost?.idempotencyKey).toMatch(/^gip-run-[0-9a-f]+$/)
  // К7: graph/version — целые числа (строка "9" даёт 422 invalid_field в СОД).
  const runBody = runPost ? (runPost.body as { graph?: unknown; version?: unknown }) : undefined
  expect(runBody).toEqual({ graph: 9, version: 1, input: { query: "Проверь RFI" } })
  expect(typeof runBody?.graph).toBe("number")
  expect(typeof runBody?.version).toBe("number")
  expect(writes.filter((item) => item.path === `${BASE}/graphs`)).toHaveLength(1)

  // Одобрение с комментарием.
  await expect(page.getByTestId("agent-hitl-decision-approve")).toBeChecked()
  await page.getByTestId("agent-hitl-comment").fill("Согласовано")
  await page.getByTestId("agent-hitl-submit").click()

  await expect(page.getByTestId("agent-run-status")).toContainText("Успешно завершён", { timeout: 20_000 })
  await expect(page.getByTestId("agent-hitl-form")).toHaveCount(0)
  await expect(page.getByTestId("agent-run-final-status")).toContainText("Успешно завершён")
  await expect(page.getByTestId("agent-run-output")).toContainText("Готово")
  await expect(page.getByTestId("agent-run-tokens")).toContainText("вход 12")

  const resume = writes.filter((item) => item.path === `${BASE}/runs/42/resume`)
  expect(resume).toHaveLength(1)
  expect(resume[0]?.body).toEqual({ decision: "approve", data: null, comment: "Согласовано" })
  expect(eventCalls).toContain(0)
  expect(eventCalls).toContain(2)
  expect(eventCalls).toContain(3)

  // Трасса и replay: только GET, шаги переключаются локально.
  await expect(page.getByTestId("agent-trace-spans")).toBeVisible()
  await expect(page.getByTestId("agent-trace-spans")).toContainText("LLM-шаг")
  await expect(page.getByTestId("agent-trace-spans")).toContainText("[masked]")
  await expect(page.getByTestId("agent-replay-position")).toContainText("Шаг 1 из 5")
  await page.getByTestId("agent-replay-next").click()
  await expect(page.getByTestId("agent-replay-position")).toContainText("Шаг 2 из 5")
  await page.getByTestId("agent-replay-step-3").click()
  await expect(page.getByTestId("agent-replay-current")).toHaveAttribute("data-step-seq", "4")
  await expect(page.getByTestId("agent-replay-current")).toContainText("Решение человека принято")

  // После завершения запуска и во время replay — никаких новых POST/cancel.
  await page.waitForTimeout(1800)
  await page.getByTestId("agent-trace-refresh").click()
  // Перечитывание трассы не сбрасывает выбранный шаг (шаг 4 из 5).
  await expect(page.getByTestId("agent-replay-position")).toContainText("Шаг 4 из 5")
  await page.waitForTimeout(500)
  expect(writes.filter((item) => item.method === "POST").map((item) => item.path)).toEqual([
    `${BASE}/graphs`,
    `${BASE}/runs`,
    `${BASE}/runs/42/resume`,
  ])
  expect(writes.some((item) => item.path.includes("/cancel"))).toBe(false)
  expect(writes.filter((item) => item.path === `${BASE}/runs` && item.method === "POST")).toHaveLength(1)
  expect(pageErrors).toEqual([])
})

test("вкладка «Агенты»: 27 шаблонов К7 (3 builtin + 24 institute), создание графа из institute-шаблона", async ({
  page,
}: { page: Page }) => {
  const instituteGraph = {
    ...GRAPH_JSON,
    name: "Агент должности: Инженер железнодорожных путей",
  }
  const builtins = [1, 2, 3].map((index) => ({
    id: `builtin:template-${index}`,
    name: `Встроенный шаблон ${index}`,
    description: `Описание встроенного ${index}`,
    mode: "workflow",
    builtin: true,
    graph_json: GRAPH_JSON,
  }))
  const institutes = Array.from({ length: 24 }, (_, index) => {
    const isTarget = index === 0
    return {
      id: isTarget ? "institute:rail-engineer" : `institute:position-${index}`,
      name: isTarget
        ? "Агент должности: Инженер железнодорожных путей"
        : `Агент должности: Должность ${index}`,
      description: isTarget
        ? "Шаблон графа должности «Инженер железнодорожных путей» (код rail-engineer)"
        : `Шаблон должности ${index}`,
      mode: "workflow",
      builtin: true,
      graph_json: isTarget ? instituteGraph : { ...GRAPH_JSON, name: `Агент должности: Должность ${index}` },
      metadata: {
        position_code: isTarget ? "rail-engineer" : `position-${index}`,
        title: isTarget ? "Инженер железнодорожных путей" : `Должность ${index}`,
        origin: "matrix-v2",
        functions: ["Разработка"],
        disciplines: ["ПЖ"],
        stages: ["ПД"],
        catalog_url: `/institute/agents/${isTarget ? "rail-engineer" : `position-${index}`}/`,
      },
    }
  })
  const writes: { method: string; path: string; body?: unknown }[] = []
  let createdGraph: Record<string, unknown> | null = null
  const pageErrors: string[] = []
  page.on("pageerror", (error) => pageErrors.push(String(error)))

  await page.route(/\/api\/(?:auth|projects|agent-builder)\//, async (route) => {
    const request = route.request()
    const method = request.method()
    const path = new URL(request.url()).pathname
    if (method === "POST" && path === "/api/auth/refresh") {
      await json(route, 200, { access_token: "e2e-access-token", token_type: "bearer", user: USER })
      return
    }
    if (method !== "GET") {
      writes.push({ method, path, body: request.postDataJSON() })
    }
    if (method === "GET" && path === `/api/projects/${PROJECT}`) {
      await json(route, 200, PROJECT_ROW)
      return
    }
    if (method === "GET" && path === "/api/agent-builder/meta") {
      await json(route, 200, { enabled: true, schema_version: "1" })
      return
    }
    if (method === "GET" && path === `${BASE}/graphs`) {
      await json(route, 200, {
        schema_version: "1",
        graphs: createdGraph ? [createdGraph] : [],
        count: createdGraph ? 1 : 0,
      })
      return
    }
    if (method === "GET" && path === `${BASE}/templates`) {
      await json(route, 200, {
        schema_version: "agent-builder-v1",
        templates: [...builtins, ...institutes],
        count: 27,
      })
      return
    }
    if (method === "POST" && path === `${BASE}/graphs`) {
      const body = request.postDataJSON() as { name: string; mode?: string; graph: unknown }
      createdGraph = {
        id: 11,
        name: body.name,
        description: "",
        mode: body.mode ?? "workflow",
        current_version: 1,
      }
      await json(route, 201, {
        schema_version: "1",
        graph: { ...createdGraph, graph_json: body.graph },
        version: 1,
      })
      return
    }
    if (method === "GET" && path === `${BASE}/graphs/11`) {
      await json(route, 200, {
        schema_version: "1",
        graph: { ...createdGraph, graph_json: instituteGraph },
        version: 1,
      })
      return
    }
    await route.fulfill({ status: 404, contentType: "application/json", body: JSON.stringify({ detail: "not mocked" }) })
  })

  await page.goto(`/projects/${PROJECT}/agents`)
  await expect(page.getByTestId("agent-template-count")).toHaveText("27")
  await expect(page.getByTestId("agent-template-group-builtin").getByTestId(/^agent-template-builtin:/)).toHaveCount(3)
  await expect(page.getByTestId("agent-template-group-institute").getByTestId(/^agent-template-institute:/)).toHaveCount(24)
  const card = page.getByTestId("agent-template-institute:rail-engineer")
  await expect(card).toBeVisible()
  await expect(card.getByTestId("agent-template-source-institute:rail-engineer")).toHaveText("Институт")
  await expect(page.getByTestId("agent-template-group-builtin").getByTestId(/^agent-template-source-/).first()).toHaveText("СОД")

  await card.getByRole("button", { name: "Создать граф" }).click()
  await page.waitForURL(/\/projects\/p1\/agents\?graph=11/)
  const graphPost = writes.find((item) => item.method === "POST" && item.path === `${BASE}/graphs`)
  expect(graphPost).toBeTruthy()
  const body = graphPost?.body as { name: string; mode: string; graph: unknown; id?: unknown }
  expect(body.name).toBe("Агент должности: Инженер железнодорожных путей")
  expect(body.mode).toBe("workflow")
  expect(body.graph).toEqual(instituteGraph)
  expect(body.id).toBeUndefined()
  expect(writes.filter((item) => item.method === "POST" && item.path === `${BASE}/graphs`)).toHaveLength(1)
  expect(pageErrors).toEqual([])
})
