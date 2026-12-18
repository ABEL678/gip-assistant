import { ArrowDownLeft, ArrowUpRight, Trash2 } from "lucide-react"
import { type DocumentLink, type DocumentLinkType } from "@/api/documentLinksApi"
import { type Document } from "@/api/documentsApi"
import { formatIsoDate } from "@/api/rfiApi"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Card,
  CardContent,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"

const LINK_TYPE_LABELS: Record<DocumentLinkType, string> = {
  appendix: "Приложение",
  reference: "Ссылка",
  replaces: "Заменяет",
  version_of: "Версия",
}

/** ISO-дата/время → «ДД.ММ.ГГГГ, ЧЧ:ММ» без TZ-сдвигов (ТЗ §8.5). */
function formatCreatedAt(value: string): string {
  const date = formatIsoDate(value.slice(0, 10))
  const time = value.slice(11, 16)
  return time ? `${date}, ${time}` : date
}

interface LinkCardProps {
  link: DocumentLink
  direction: "outgoing" | "incoming"
  targetDocument?: Document
  sourceDocument?: Document
  onDelete?: (id: string) => void
}

export function LinkCard({
  link,
  direction,
  targetDocument,
  sourceDocument,
  onDelete,
}: LinkCardProps) {
  const { id, link_type, created_at } = link

  const isOutgoing = direction === "outgoing"
  const otherDocument = isOutgoing ? targetDocument : sourceDocument

  return (
    <Card className="transition-shadow hover:shadow-2">
      <CardHeader className="pb-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle className="text-base leading-tight">
            {LINK_TYPE_LABELS[link_type] ?? link_type}
          </CardTitle>
          {/* Направление — не статус, поэтому нейтральный бейдж с иконкой. */}
          <Badge variant="outline">
            {isOutgoing ? (
              <ArrowUpRight aria-hidden="true" />
            ) : (
              <ArrowDownLeft aria-hidden="true" />
            )}
            {isOutgoing ? "Исходящая" : "Входящая"}
          </Badge>
        </div>
      </CardHeader>

      <CardContent className="space-y-2">
        <div className="text-body">
          <span className="text-muted-foreground">
            {isOutgoing ? "Цель: " : "Источник: "}
          </span>
          <strong>
            {otherDocument ? otherDocument.document_name : "нет данных"}
          </strong>
        </div>

        <div className="text-caption text-muted-foreground">
          Создана: {formatCreatedAt(created_at)}
        </div>
      </CardContent>

      <CardFooter className="gap-2 pt-2">
        {onDelete ? (
          <Button
            variant="destructive"
            size="sm"
            onClick={(e) => {
              e.stopPropagation()
              onDelete(id)
            }}
          >
            <Trash2 aria-hidden="true" />
            Удалить
          </Button>
        ) : null}
      </CardFooter>
    </Card>
  )
}
