import assert from "node:assert/strict"
import test from "node:test"

import {
  groupAgentTemplates,
  templateOptionLabel,
  templateOrigin,
  templateSourceLabel,
} from "../src/lib/agentTemplates.ts"

function builtin(id: string, name: string) {
  return { id: `builtin:${id}`, name, mode: "workflow", builtin: true, graph_json: {} }
}

function institute(code: string, title: string) {
  return {
    id: `institute:${code}`,
    name: `Агент должности: ${title}`,
    mode: "workflow",
    builtin: true,
    graph_json: {},
    metadata: { position_code: code, title, origin: "matrix-v2", catalog_url: `/institute/agents/${code}/` },
  }
}

test("источник шаблона определяется по префиксу id, неизвестные id не теряются", () => {
  assert.equal(templateOrigin({ id: "builtin:qa" }), "builtin")
  assert.equal(templateOrigin({ id: "institute:rail-engineer" }), "institute")
  assert.equal(templateOrigin({ id: "company:custom" }), "other")
  assert.equal(templateSourceLabel({ id: "institute:rail-engineer" }), "Институт")
  assert.equal(templateSourceLabel({ id: "builtin:qa" }), "СОД")
  assert.equal(templateSourceLabel({ id: "company:custom" }), "Шаблон")
})

test("новый ответ К7 (3 builtin + 24 institute): группы без потерь и с исходным порядком", () => {
  const templates = [
    builtin("human-approval", "Согласование"),
    builtin("rag-agent", "RAG-агент"),
    builtin("support-bot", "Поддержка"),
    ...Array.from({ length: 24 }, (_, index) => institute(`pos-${index}`, `Должность ${index}`)),
  ]
  const sections = groupAgentTemplates(templates)
  assert.deepEqual(
    sections.map((section) => section.origin),
    ["builtin", "institute"],
  )
  assert.equal(sections[0].templates.length, 3)
  assert.equal(sections[1].templates.length, 24)
  assert.equal(sections[1].templates[0].id, "institute:pos-0")
  assert.equal(sections[1].templates[23].id, "institute:pos-23")
  assert.equal(sections.reduce((sum, section) => sum + section.templates.length, 0), templates.length)
})

test("обратная совместимость: старый ответ из 3 builtin без metadata даёт одну группу", () => {
  const sections = groupAgentTemplates([
    builtin("human-approval", "Согласование"),
    builtin("rag-agent", "RAG-агент"),
    builtin("support-bot", "Поддержка"),
  ])
  assert.equal(sections.length, 1)
  assert.equal(sections[0].origin, "builtin")
  assert.equal(sections[0].templates.length, 3)
  assert.equal("metadata" in sections[0].templates[0], false)
})

test("подпись цели запуска помечает институтский шаблон, builtin — как прежде", () => {
  assert.equal(templateOptionLabel(builtin("qa", "QA-агент")), "Шаблон: QA-агент")
  assert.equal(
    templateOptionLabel(institute("rail-engineer", "Инженер железнодорожных путей")),
    "Шаблон (Институт): Агент должности: Инженер железнодорожных путей",
  )
})
