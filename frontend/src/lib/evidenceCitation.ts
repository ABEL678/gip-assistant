/**
 * G-F10: чистые helpers доказательств ИИ-предложений (цели / решения / RFI).
 *
 * Факт контракта (backend DTO на ветке G-F10): GoalProposal, DecisionProposal,
 * RfiProposal не объявляют полей `references[]`, `citations[]`, `evidence`,
 * `limitations`, `ocr_quality`. Поэтому нормализатор ничего не выдумывает:
 * он читает только реально пришедшие поля, а при их отсутствии возвращает
 * пустой список — UI обязан показать «источники не переданы / не подтверждено».
 *
 * Формат будущих `references[]` (план, контракт K3): документ, пункт, редакция,
 * дословная цитата, страница/раздел, хэш фрагмента, качество OCR, ссылка,
 * уверенность, ограничения. Алиасы полей перечислены ниже и терпимы к
 * английским именам контракта; русские подписи — только в UI.
 *
 * Модуль не зависит от React и алиасов путей: его импортируют node-тесты
 * напрямую (`tests/evidence-citation.test.ts`).
 */

export type EvidenceOrigin = "references" | "citations" | "evidence"

export interface EvidenceCitation {
  /** Стабильный ключ React: `${origin}-${index}`. */
  id: string
  /** Название документа или фрагмента. */
  document: string | null
  /** Дословная цитата (внешние пробелы обрезаны, внутренний текст сохранён). */
  quote: string | null
  /** Пункт норматива/документа. */
  clause: string | null
  /** Редакция/версия документа. */
  revision: string | null
  /** Страница. */
  page: string | null
  /** Раздел. */
  section: string | null
  /** Безопасная ссылка (только https:// или корневой относительный путь). */
  url: string | null
  /** В поле была ссылка, но она отклонена как небезопасная. */
  linkRejected: boolean
  documentId: string | null
  /** Уверенность источника 0..1, если передана. */
  confidence: number | null
  ocrQuality: string | null
  limitations: string[]
  hash: string | null
}

export interface ProposalEvidence {
  citations: EvidenceCitation[]
  /** Какие поля ответа реально дали цитаты. */
  origins: EvidenceOrigin[]
  /** Уверенность самого предложения (например GoalProposal.confidence), 0..1. */
  confidence: number | null
  ocrQuality: string | null
  limitations: string[]
  hasEvidence: boolean
}

const DOCUMENT_KEYS = [
  "document",
  "document_title",
  "doc_title",
  "title",
  "source",
  "source_name",
  "file_name",
  "filename",
  "name",
] as const

const QUOTE_KEYS = [
  "quote",
  "verbatim",
  "excerpt",
  "citation",
  "text",
  "snippet",
  "fragment",
] as const

const CLAUSE_KEYS = [
  "clause",
  "point",
  "item",
  "item_number",
  "paragraph",
  "clause_number",
] as const

const REVISION_KEYS = [
  "revision",
  "edition",
  "version",
  "document_revision",
  "doc_revision",
] as const

const PAGE_KEYS = ["page", "page_number", "page_no", "pages"] as const

const SECTION_KEYS = ["section", "section_title", "chapter", "heading"] as const

const URL_KEYS = [
  "url",
  "link",
  "href",
  "document_url",
  "source_url",
  "page_url",
] as const

const DOCUMENT_ID_KEYS = [
  "document_id",
  "source_document_id",
  "doc_id",
  "file_id",
] as const

const HASH_KEYS = [
  "hash",
  "fragment_hash",
  "quote_hash",
  "content_hash",
  "sha256",
] as const

const CONFIDENCE_KEYS = ["confidence", "score", "certainty"] as const

const OCR_KEYS = ["ocr_quality", "ocr", "ocr_score", "quality_ocr"] as const

const LIMITATION_KEYS = [
  "limitations",
  "limitation",
  "limits",
  "constraints",
  "restrictions",
] as const

const ORIGIN_KEYS = ["references", "citations", "evidence"] as const

/**
 * Символы управления и пробелы (коды <= 0x20 и 0x7f) недопустимы внутри URL:
 * иначе браузер склеивает `java\tscript:` в `javascript:`.
 */
function hasForbiddenUrlChar(value: string): boolean {
  for (let index = 0; index < value.length; index += 1) {
    const code = value.charCodeAt(index)
    if (code <= 0x20 || code === 0x7f) return true
  }
  return false
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value)
}

function firstValue(
  record: Record<string, unknown>,
  keys: readonly string[],
): unknown {
  for (const key of keys) {
    if (!Object.prototype.hasOwnProperty.call(record, key)) continue
    const value = record[key]
    if (value === undefined || value === null || value === "") continue
    return value
  }
  return undefined
}

/** Строка/число/массив строк → обрезанный непустой текст или null. */
function readText(value: unknown): string | null {
  if (typeof value === "string") {
    const text = value.trim()
    return text.length > 0 ? text : null
  }
  if (typeof value === "number" && Number.isFinite(value)) {
    return String(value)
  }
  if (Array.isArray(value)) {
    const parts = value
      .map((entry) => readText(entry))
      .filter((entry): entry is string => entry !== null)
    return parts.length > 0 ? parts.join(", ") : null
  }
  return null
}

/** Уверенность: только конечное число в диапазоне 0..1, иначе null («нет данных»). */
export function normalizeConfidence(value: unknown): number | null {
  let numeric: number
  if (typeof value === "number") {
    numeric = value
  } else if (typeof value === "string" && value.trim() !== "") {
    numeric = Number(value.trim())
  } else {
    return null
  }
  if (!Number.isFinite(numeric)) return null
  if (numeric < 0 || numeric > 1) return null
  return numeric
}

/** Формат уверенности для UI; null → «нет данных» (не 0 и не 100%). */
export function formatConfidence(value: number | null): string {
  if (value === null || !Number.isFinite(value)) return "нет данных"
  const normalized = Math.min(1, Math.max(0, value))
  return `${normalized.toFixed(2)} (${Math.round(normalized * 100)}%)`
}

/** Ограничения: строка или массив строк → уникальный список непустых значений. */
export function normalizeTextList(value: unknown): string[] {
  const raw: unknown[] = Array.isArray(value)
    ? value
    : value === undefined || value === null || value === ""
      ? []
      : [value]
  const result: string[] = []
  for (const entry of raw) {
    const text = readText(entry)
    if (text !== null && !result.includes(text)) result.push(text)
  }
  return result
}

/**
 * Безопасная ссылка для `<a href>`: только абсолютный `https://` с непустым
 * хостом либо корневой относительный путь (`/...`, но не `//...`).
 * Отклоняются: `javascript:`, `data:`, `vbscript:`, `http:`, `//host`,
 * обратные слэши (браузер трактует `/\host` как `//host`), пробелы и
 * управляющие символы (включая `java\tscript:`). Возвращает null при отказе.
 */
export function normalizeSafeHref(raw: unknown): string | null {
  if (typeof raw !== "string") return null
  const value = raw.trim()
  if (value.length === 0) return null
  if (hasForbiddenUrlChar(value)) return null
  if (value.startsWith("/")) {
    if (value.startsWith("//") || value.includes("\\")) return null
    return value
  }
  if (!/^https:\/\//i.test(value)) return null
  try {
    const parsed = new URL(value)
    if (parsed.protocol !== "https:" || !parsed.hostname) return null
    return value
  } catch {
    return null
  }
}

function collectRawCitations(container: unknown): unknown[] {
  if (Array.isArray(container)) return container
  if (isRecord(container)) {
    for (const key of ["references", "citations", "items", "evidence"]) {
      const nested = container[key]
      if (Array.isArray(nested)) return nested
    }
    return [container]
  }
  return []
}

function parseCitation(
  raw: unknown,
  origin: EvidenceOrigin,
  index: number,
): EvidenceCitation | null {
  if (!isRecord(raw)) return null
  const rawUrl = firstValue(raw, URL_KEYS)
  const url = normalizeSafeHref(rawUrl)
  const linkRejected =
    rawUrl !== undefined && rawUrl !== null && rawUrl !== "" && url === null

  const citation: EvidenceCitation = {
    id: `${origin}-${index}`,
    document: readText(firstValue(raw, DOCUMENT_KEYS)),
    quote: readText(firstValue(raw, QUOTE_KEYS)),
    clause: readText(firstValue(raw, CLAUSE_KEYS)),
    revision: readText(firstValue(raw, REVISION_KEYS)),
    page: readText(firstValue(raw, PAGE_KEYS)),
    section: readText(firstValue(raw, SECTION_KEYS)),
    url,
    linkRejected,
    documentId: readText(firstValue(raw, DOCUMENT_ID_KEYS)),
    confidence: normalizeConfidence(firstValue(raw, CONFIDENCE_KEYS)),
    ocrQuality: readText(firstValue(raw, OCR_KEYS)),
    limitations: normalizeTextList(firstValue(raw, LIMITATION_KEYS)),
    hash: readText(firstValue(raw, HASH_KEYS)),
  }

  const meaningful =
    citation.document !== null ||
    citation.quote !== null ||
    citation.clause !== null ||
    citation.revision !== null ||
    citation.page !== null ||
    citation.section !== null ||
    citation.url !== null ||
    citation.linkRejected ||
    citation.documentId !== null ||
    citation.confidence !== null ||
    citation.ocrQuality !== null ||
    citation.limitations.length > 0 ||
    citation.hash !== null

  return meaningful ? citation : null
}

/**
 * Нормализует доказательства из сырого DTO предложения.
 * Читает только `references[]`, `citations[]`, `evidence` (а также
 * `confidence`, `ocr_quality`, `limitations` верхнего уровня).
 * Отсутствие полей → `hasEvidence: false`, пустые списки, `null`-поля.
 */
export function normalizeProposalEvidence(raw: unknown): ProposalEvidence {
  const record = isRecord(raw) ? raw : {}
  const citations: EvidenceCitation[] = []
  const origins: EvidenceOrigin[] = []

  for (const origin of ORIGIN_KEYS) {
    const container = record[origin]
    if (container === undefined || container === null) continue
    const parsed: EvidenceCitation[] = []
    for (const entry of collectRawCitations(container)) {
      const citation = parseCitation(entry, origin, parsed.length)
      if (citation !== null) parsed.push(citation)
    }
    if (parsed.length > 0) {
      origins.push(origin)
      citations.push(...parsed)
    }
  }

  return {
    citations,
    origins,
    confidence: normalizeConfidence(record.confidence),
    ocrQuality: readText(firstValue(record, OCR_KEYS)),
    limitations: normalizeTextList(firstValue(record, LIMITATION_KEYS)),
    hasEvidence: citations.length > 0,
  }
}

export interface QuotePreview {
  preview: string
  truncated: boolean
}

/**
 * Длинная цитата сворачивается до `limit` символов по границе слова;
 * полный текст остаётся доступен по кнопке «Показать цитату полностью».
 */
export function buildQuotePreview(quote: string, limit = 320): QuotePreview {
  const text = quote.trim()
  const safeLimit =
    Number.isFinite(limit) && limit > 0 ? Math.floor(limit) : 320
  if (text.length <= safeLimit) return { preview: text, truncated: false }
  const slice = text.slice(0, safeLimit)
  const lastSpace = slice.lastIndexOf(" ")
  const cut = lastSpace > safeLimit * 0.6 ? slice.slice(0, lastSpace) : slice
  return { preview: `${cut.trimEnd()}…`, truncated: true }
}
