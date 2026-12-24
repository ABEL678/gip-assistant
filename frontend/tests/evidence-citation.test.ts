import assert from "node:assert/strict"
import test from "node:test"

import {
  buildQuotePreview,
  formatConfidence,
  normalizeConfidence,
  normalizeProposalEvidence,
  normalizeSafeHref,
  normalizeTextList,
} from "../src/lib/evidenceCitation.ts"

// G-F10: фактические DTO предложений (backend/src/application/dto/*.py)
// не объявляют references[]/citations[]/evidence. Нормализатор не должен
// выдумывать доказательства из rationale/rule/status/confidence.
test("фактический DTO цели без references[] → источников нет, confidence из DTO", () => {
  const goalProposalDto = {
    id: "0b6f3f0e-8a0e-4a1f-9d2a-1f2e3d4c5b6a",
    formulation: "Сдать раздел АР к 2027-01-31",
    deadline: "2027-01-31",
    priority: null,
    premise_ids: ["11111111-1111-1111-1111-111111111111"],
    verification_status: "requires_check",
    rule: "договор_срок",
    confidence: 1.0,
    status: "active",
    rejected_by: null,
    rejected_at: null,
    rejection_reason: null,
  }

  const result = normalizeProposalEvidence(goalProposalDto)
  assert.equal(result.hasEvidence, false)
  assert.deepEqual(result.citations, [])
  assert.deepEqual(result.origins, [])
  assert.equal(result.confidence, 1)
  assert.equal(result.ocrQuality, null)
  assert.deepEqual(result.limitations, [])
})

test("фактические DTO решения и RFI без evidence → «нет данных», не подтверждено", () => {
  const decisionProposalDto = {
    id: "d-1",
    formulation: "Принять решение о переносе срока",
    rationale: "Длинное обоснование правила — это не цитата норматива.",
    state: "plan",
    premise_ids: ["p-1"],
    goal_ids: ["g-1"],
    rule: "срок_из_вводных",
    status: "active",
    rejected_by: null,
    rejected_at: null,
    rejection_reason: null,
  }
  const rfiProposalDto = {
    id: "r-1",
    action: "create",
    rule: "decision_без_ид",
    formulation: "Запросить исходные данные по разделу ОВ",
    rationale: "Исходные данные не переданы заказчиком.",
    reason_decision_id: null,
    reason_goal_id: "g-1",
    existing_rfi_id: null,
    rfi_due_date: "2027-02-10",
    status: "active",
    rejected_by: null,
    rejected_at: null,
    rejection_reason: null,
  }

  for (const dto of [decisionProposalDto, rfiProposalDto]) {
    const result = normalizeProposalEvidence(dto)
    assert.equal(result.hasEvidence, false)
    assert.deepEqual(result.citations, [])
    assert.equal(result.confidence, null)
    assert.equal(formatConfidence(result.confidence), "нет данных")
  }
})

test("null/undefined/примитивы/пустой объект → пустое доказательство", () => {
  for (const raw of [null, undefined, "строка", 42, [], {}, { references: [] }]) {
    const result = normalizeProposalEvidence(raw)
    assert.equal(result.hasEvidence, false)
    assert.deepEqual(result.citations, [])
    assert.equal(result.confidence, null)
    assert.equal(result.ocrQuality, null)
    assert.deepEqual(result.limitations, [])
  }
})

test("references[]: документ, дословная цитата, пункт, редакция, страница, раздел, ссылка, OCR, ограничения, хэш", () => {
  const raw = {
    id: "rfi-1",
    confidence: 0.83,
    ocr_quality: 0.94,
    limitations: ["скан без текстового слоя"],
    references: [
      {
        document: "СП 48.13330.2019",
        quote: "  4.1. Входной контроль проектной документации\nпроводится до начала работ.  ",
        clause: "4.1",
        revision: "ред. 2",
        page_number: 12,
        section: "Раздел 4",
        url: "https://example.org/sp48?page=12#p-4-1",
        document_id: "doc-7",
        confidence: 0.9,
        ocr_quality: 0.94,
        limitations: ["распознан скан", "распознан скан", "  ", "ручная сверка"],
        fragment_hash: "sha256:abc123",
      },
    ],
  }

  const result = normalizeProposalEvidence(raw)
  assert.equal(result.hasEvidence, true)
  assert.deepEqual(result.origins, ["references"])
  assert.equal(result.citations.length, 1)
  assert.equal(result.confidence, 0.83)
  assert.equal(result.ocrQuality, "0.94")
  assert.deepEqual(result.limitations, ["скан без текстового слоя"])

  const citation = result.citations[0]
  assert.equal(citation.id, "references-0")
  assert.equal(citation.document, "СП 48.13330.2019")
  // Внешние пробелы обрезаны, внутренний текст и перевод строки сохранены дословно.
  assert.equal(
    citation.quote,
    "4.1. Входной контроль проектной документации\nпроводится до начала работ.",
  )
  assert.equal(citation.clause, "4.1")
  assert.equal(citation.revision, "ред. 2")
  assert.equal(citation.page, "12")
  assert.equal(citation.section, "Раздел 4")
  assert.equal(citation.url, "https://example.org/sp48?page=12#p-4-1")
  assert.equal(citation.linkRejected, false)
  assert.equal(citation.documentId, "doc-7")
  assert.equal(citation.confidence, 0.9)
  assert.equal(citation.ocrQuality, "0.94")
  assert.deepEqual(citation.limitations, ["распознан скан", "ручная сверка"])
  assert.equal(citation.hash, "sha256:abc123")
})

test("citations[] и evidence[] читаются, алиасы полей распознаются", () => {
  const raw = {
    citations: [
      {
        title: "ГОСТ Р 21.101-2020",
        text: "Текст цитаты из citations",
        point: "5.2",
        edition: "ред. 1",
        page: 7,
        chapter: "Раздел 3",
        link: "/documents/d-1?page=7",
        score: 0.7,
        ocr_score: 0.91,
        constraints: "копия низкого разрешения",
        content_hash: "h-1",
      },
    ],
    evidence: [
      {
        source_name: "Протокол совещания №5",
        excerpt: "Текст цитаты из evidence",
        item: "вопрос 3",
        version: "от 12.01.2027",
        url: "https://example.org/protocol/5",
      },
    ],
  }

  const result = normalizeProposalEvidence(raw)
  assert.equal(result.hasEvidence, true)
  assert.deepEqual(result.origins, ["citations", "evidence"])
  assert.deepEqual(
    result.citations.map((c) => c.id),
    ["citations-0", "evidence-0"],
  )

  const [first, second] = result.citations
  assert.equal(first.document, "ГОСТ Р 21.101-2020")
  assert.equal(first.quote, "Текст цитаты из citations")
  assert.equal(first.clause, "5.2")
  assert.equal(first.revision, "ред. 1")
  assert.equal(first.page, "7")
  assert.equal(first.section, "Раздел 3")
  assert.equal(first.url, "/documents/d-1?page=7")
  assert.equal(first.confidence, 0.7)
  assert.equal(first.ocrQuality, "0.91")
  assert.deepEqual(first.limitations, ["копия низкого разрешения"])
  assert.equal(first.hash, "h-1")

  assert.equal(second.document, "Протокол совещания №5")
  assert.equal(second.quote, "Текст цитаты из evidence")
  assert.equal(second.clause, "вопрос 3")
  assert.equal(second.revision, "от 12.01.2027")
  assert.equal(second.url, "https://example.org/protocol/5")
})

test("references[] + citations[] вместе: уникальные ключи и порядок origins", () => {
  const result = normalizeProposalEvidence({
    citations: [{ title: "B", quote: "b" }],
    references: [{ title: "A", quote: "a" }],
    evidence: [{ title: "C", quote: "c" }],
  })
  assert.deepEqual(result.origins, ["references", "citations", "evidence"])
  assert.deepEqual(
    result.citations.map((c) => c.id),
    ["references-0", "citations-0", "evidence-0"],
  )
})

test("обёртка evidence: {references:[...]} читается, пустые и чужие объекты игнорируются", () => {
  const wrapped = normalizeProposalEvidence({
    evidence: { references: [{ document: "Документ", quote: "Цитата" }] },
  })
  assert.equal(wrapped.hasEvidence, true)
  assert.equal(wrapped.citations[0].document, "Документ")
  assert.equal(wrapped.citations[0].id, "evidence-0")

  // Поля вводных/валидации (field/value/owner) — НЕ доказательства и не цитаты.
  const premiseLike = normalizeProposalEvidence({
    evidence: {
      deadline: { value: "31.01.2027", owner: "Иванов" },
      content: { value: "Требование заказчика", owner: null },
    },
  })
  assert.equal(premiseLike.hasEvidence, false)

  const validationLike = normalizeProposalEvidence({
    evidence: [
      { premise_id: "p-1", field: "deadline", value: "31.01.2027", owner: "Иванов" },
    ],
  })
  assert.equal(validationLike.hasEvidence, false)

  const emptyItems = normalizeProposalEvidence({
    references: [null, "строка", 12, {}, { unknown: "поле" }],
  })
  assert.equal(emptyItems.hasEvidence, false)
})

test("небезопасные ссылки отклоняются: javascript/data/vbscript/http/protocol-relative/обратный слэш/пробелы", () => {
  const rejected = [
    "javascript:alert(1)",
    "JaVaScRiPt:alert(1)",
    "  javascript:alert(1)  ",
    "java\tscript:alert(1)",
    "java\nscript:alert(1)",
    "data:text/html,<script>alert(1)</script>",
    "vbscript:msgbox(1)",
    "http://example.org/doc",
    "//evil.example/doc",
    "/\\evil.example/doc",
    "/doc\\path",
    "https://example.org/doc with space",
    "/doc with space",
    "https://",
    "relative/path",
    "ftp://example.org/file",
    "",
    "   ",
    null,
    undefined,
    42,
  ]
  for (const raw of rejected) {
    assert.equal(normalizeSafeHref(raw), null, `должна быть отклонена: ${String(raw)}`)
  }
})

test("безопасные ссылки: https и корневой относительный путь", () => {
  assert.equal(
    normalizeSafeHref("https://example.org/doc?a=1#p2"),
    "https://example.org/doc?a=1#p2",
  )
  assert.equal(
    normalizeSafeHref("  HTTPS://EXAMPLE.ORG/a  "),
    "HTTPS://EXAMPLE.ORG/a",
  )
  assert.equal(
    normalizeSafeHref("/projects/p1/documents/d2?page=3"),
    "/projects/p1/documents/d2?page=3",
  )
})

test("цитата с небезопасной ссылкой сохраняет данные, но url=null и linkRejected=true", () => {
  const result = normalizeProposalEvidence({
    references: [
      {
        document: "Договор",
        quote: "Срок сдачи — 31.01.2027",
        url: "javascript:alert(document.cookie)",
      },
      { document: "ТЗ", quote: "Требование", url: "data:text/html,x" },
      { document: "Без ссылки", quote: "Текст" },
    ],
  })
  assert.equal(result.citations.length, 3)
  assert.equal(result.citations[0].url, null)
  assert.equal(result.citations[0].linkRejected, true)
  assert.equal(result.citations[0].document, "Договор")
  assert.equal(result.citations[1].url, null)
  assert.equal(result.citations[1].linkRejected, true)
  assert.equal(result.citations[2].url, null)
  assert.equal(result.citations[2].linkRejected, false)
})

test("confidence: только конечное число 0..1, остальное — null", () => {
  assert.equal(normalizeConfidence(0), 0)
  assert.equal(normalizeConfidence(1), 1)
  assert.equal(normalizeConfidence(0.85), 0.85)
  assert.equal(normalizeConfidence("0.5"), 0.5)
  for (const bad of [-0.01, 1.01, 2, Number.NaN, Number.POSITIVE_INFINITY, "abc", "", " ", null, undefined, true, {}, []]) {
    assert.equal(normalizeConfidence(bad), null, `должно быть null: ${String(bad)}`)
  }

  // Уверенность вне диапазона не подменяется «0» или «100%».
  const outOfRange = normalizeProposalEvidence({ confidence: 7, references: [] })
  assert.equal(outOfRange.confidence, null)

  assert.equal(formatConfidence(null), "нет данных")
  assert.equal(formatConfidence(0.85), "0.85 (85%)")
  assert.equal(formatConfidence(1), "1.00 (100%)")
  assert.equal(formatConfidence(0), "0.00 (0%)")
})

test("ограничения: строка или массив → уникальные непустые строки", () => {
  assert.deepEqual(normalizeTextList(undefined), [])
  assert.deepEqual(normalizeTextList(null), [])
  assert.deepEqual(normalizeTextList(""), [])
  assert.deepEqual(normalizeTextList("  скан  "), ["скан"])
  assert.deepEqual(normalizeTextList([" a ", "b", "a", "", null, "b"]), ["a", "b"])
  assert.deepEqual(normalizeTextList([1, 2]), ["1", "2"])
  assert.deepEqual(normalizeTextList({}), [])
})

test("длинная цитата сворачивается по границе слова, короткая — целиком", () => {
  const short = buildQuotePreview("Короткая цитата.")
  assert.deepEqual(short, { preview: "Короткая цитата.", truncated: false })

  const exact = "a".repeat(320)
  assert.deepEqual(buildQuotePreview(exact), { preview: exact, truncated: false })

  const longQuote = Array.from({ length: 120 }, (_, i) => `слово${i}`).join(" ")
  const preview = buildQuotePreview(longQuote, 320)
  assert.equal(preview.truncated, true)
  assert.ok(preview.preview.endsWith("…"))
  assert.ok(preview.preview.length <= 321)
  assert.ok(longQuote.startsWith(preview.preview.slice(0, -1)))
  assert.ok(preview.preview.length < longQuote.length)

  // Слово без пробелов режется по лимиту.
  const noSpaces = "x".repeat(400)
  const hard = buildQuotePreview(noSpaces, 320)
  assert.equal(hard.truncated, true)
  assert.equal(hard.preview, `${"x".repeat(320)}…`)

  assert.equal(buildQuotePreview("  с пробелами  ").preview, "с пробелами")
})
