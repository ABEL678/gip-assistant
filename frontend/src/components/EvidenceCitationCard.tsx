import { Fragment, useId, useState } from "react"
import {
  ChevronDown,
  ExternalLink,
  FileText,
  TriangleAlert,
} from "lucide-react"
import { Badge } from "@/components/ui/badge"
import { StatusBadge } from "@/components/StatusBadge"
import { cn } from "@/lib/utils"
import {
  buildQuotePreview,
  formatConfidence,
  normalizeProposalEvidence,
  type EvidenceCitation,
} from "@/lib/evidenceCitation"

/** Порог, после которого цитата показывается свёрнутой (полный текст — по кнопке). */
export const QUOTE_PREVIEW_LIMIT = 320

interface EvidenceCitationCardProps {
  /**
   * Сырой DTO предложения (цели / решения / RFI). Читаются только реально
   * присутствующие поля `references[]`, `citations[]`, `evidence`.
   */
  source: unknown
  className?: string
}

/**
 * Длинная дословная цитата: короткая видна целиком, длинная сворачивается
 * до превью с кнопкой «Показать цитату полностью» (aria-expanded/controls).
 */
function QuoteBlock({ quote }: { quote: string }) {
  const [expanded, setExpanded] = useState(false)
  const quoteId = useId()
  const { preview, truncated } = buildQuotePreview(quote, QUOTE_PREVIEW_LIMIT)
  const shown = expanded || !truncated ? quote : preview

  return (
    <div className="space-y-1">
      <blockquote
        id={quoteId}
        className="whitespace-pre-wrap break-words border-l-2 border-line pl-2 text-caption text-foreground"
      >
        «{shown}»
      </blockquote>
      {truncated ? (
        <button
          type="button"
          aria-expanded={expanded}
          aria-controls={quoteId}
          onClick={() => setExpanded((value) => !value)}
          className="rounded-sm text-caption font-medium text-primary underline underline-offset-4 hover:no-underline focus-visible:outline-none focus-visible:shadow-ring"
        >
          {expanded ? "Свернуть цитату" : "Показать цитату полностью"}
        </button>
      ) : null}
    </div>
  )
}

function CitationItem({
  citation,
  index,
}: {
  citation: EvidenceCitation
  index: number
}) {
  const locators: Array<[string, string | null]> = [
    ["Пункт", citation.clause],
    ["Редакция", citation.revision],
    ["Страница", citation.page],
    ["Раздел", citation.section],
    ["Хэш фрагмента", citation.hash],
    ["ID документа", citation.documentId],
  ]
  const present = locators.filter(
    (entry): entry is [string, string] => entry[1] !== null,
  )
  const documentTitle = citation.document ?? "Документ не указан"

  return (
    <li className="space-y-1.5 rounded-md border border-line bg-surface px-3 py-2">
      <div className="flex flex-wrap items-center gap-1.5">
        <FileText
          aria-hidden="true"
          className="size-3.5 shrink-0 text-muted-foreground"
        />
        <span className="text-caption font-medium text-foreground">
          {documentTitle}
        </span>
        <span className="sr-only">— источник {index + 1}</span>
        {citation.confidence !== null ? (
          <Badge variant="outline">
            Уверенность источника: {formatConfidence(citation.confidence)}
          </Badge>
        ) : null}
        {citation.ocrQuality !== null ? (
          <Badge variant="outline">OCR: {citation.ocrQuality}</Badge>
        ) : null}
      </div>

      {citation.quote !== null ? (
        <QuoteBlock quote={citation.quote} />
      ) : (
        <p className="text-caption text-foreground">
          Дословная цитата не передана — проверьте источник по реквизитам и
          ссылке.
        </p>
      )}

      {present.length > 0 ? (
        <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-caption text-foreground">
          {present.map(([label, value]) => (
            <Fragment key={label}>
              <dt className="text-muted-foreground">{label}</dt>
              <dd className="break-words">{value}</dd>
            </Fragment>
          ))}
        </dl>
      ) : (
        <p className="text-caption text-foreground">
          Реквизиты (пункт, редакция, страница, раздел) не переданы.
        </p>
      )}

      {citation.limitations.length > 0 ? (
        <p className="break-words text-caption text-foreground">
          <span className="font-medium">Ограничения источника:</span>{" "}
          {citation.limitations.join("; ")}
        </p>
      ) : null}

      <div className="flex flex-wrap items-center gap-1 text-caption">
        {citation.url !== null ? (
          <a
            href={citation.url}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 rounded-sm text-primary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:shadow-ring"
          >
            <ExternalLink aria-hidden="true" className="size-3.5" />
            Открыть источник
          </a>
        ) : citation.linkRejected ? (
          <span className="inline-flex items-center gap-1 text-status-attention-on">
            <TriangleAlert aria-hidden="true" className="size-3.5" />
            Ссылка отклонена: допустимы только https:// и относительные адреса
          </span>
        ) : (
          <span className="text-muted-foreground">
            Ссылка на источник не передана
          </span>
        )}
      </div>
    </li>
  )
}

/**
 * G-F10 — «Evidence/CitationCard» для ИИ-предложений целей/решений/RFI.
 *
 * Раскрываемый блок «Доказательство»: название документа/фрагмента, дословная
 * цитата (длинная сворачивается), пункт/редакция/страница/раздел, ссылка
 * (только https/относительная, target=_blank + rel=noopener noreferrer),
 * уверенность, качество OCR и ограничения — либо честное «нет данных».
 *
 * Без доказательств предложение не помечается подтверждённым: статус
 * «Не подтверждено: источники не переданы» виден сразу, до раскрытия.
 * Текст выводится через React-экранирование, без dangerouslySetInnerHTML.
 */
export function EvidenceCitationCard({
  source,
  className,
}: EvidenceCitationCardProps) {
  const evidence = normalizeProposalEvidence(source)
  const count = evidence.citations.length
  const hasEvidence = evidence.hasEvidence

  return (
    <section
      aria-label="Доказательство предложения"
      className={cn(
        "rounded-md border border-line bg-surface-sunken px-3 py-2 text-caption text-foreground",
        className,
      )}
    >
      <details className="group">
        <summary className="flex cursor-pointer list-none flex-wrap items-center gap-2 rounded-sm py-0.5 focus-visible:outline-none focus-visible:shadow-ring [&::-webkit-details-marker]:hidden">
          <ChevronDown
            aria-hidden="true"
            className="size-3.5 shrink-0 -rotate-90 text-muted-foreground transition-transform group-open:rotate-0"
          />
          <span className="font-medium text-foreground">Доказательство</span>
          {hasEvidence ? (
            <StatusBadge
              tone="review"
              icon={<FileText />}
              label={`Источники переданы: ${count}`}
            />
          ) : (
            <StatusBadge
              tone="attention"
              icon={<TriangleAlert />}
              label="Не подтверждено: источники не переданы"
            />
          )}
        </summary>

        <div className="mt-2 space-y-2 pl-5">
          {hasEvidence ? (
            <>
              <p className="text-foreground">
                Передано ссылок на источники: {count} (поля ответа API:{" "}
                {evidence.origins.map((origin) => `${origin}[]`).join(", ")}).
                Наличие ссылок не подтверждает вывод автоматически — сверьте
                цитату и реквизиты с оригиналом.
              </p>
              <ul className="space-y-2">
                {evidence.citations.map((citation, index) => (
                  <CitationItem
                    key={citation.id}
                    citation={citation}
                    index={index}
                  />
                ))}
              </ul>
            </>
          ) : (
            <p className="text-foreground">
              Источники не переданы или не подтверждены: в ответе API у
              предложения нет полей references[], citations[] или evidence.
              Предложение ИИ — гипотеза, а не доказанный вывод; проверьте
              основание вручную до утверждения.
            </p>
          )}

          <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-caption text-foreground">
            <dt className="font-medium">Уверенность (confidence)</dt>
            <dd>{formatConfidence(evidence.confidence)}</dd>
            <dt className="font-medium">Качество OCR</dt>
            <dd className="break-words">
              {evidence.ocrQuality ?? "нет данных"}
            </dd>
            <dt className="font-medium">Ограничения</dt>
            <dd className="break-words">
              {evidence.limitations.length > 0
                ? evidence.limitations.join("; ")
                : "нет данных"}
            </dd>
          </dl>

          <p className="text-foreground">
            Предложение не является утверждённым решением ГИП; окончательную
            проверку доказательства выполняет человек.
          </p>
        </div>
      </details>
    </section>
  )
}
