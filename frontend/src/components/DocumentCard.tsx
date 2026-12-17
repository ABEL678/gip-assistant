import type { ReactNode } from "react"
import { Link } from "react-router-dom"
import { type Document } from "@/api/documentsApi"
import { type DocumentType } from "@/api/documentTypesApi"
import { type LifecycleStatus } from "@/api/documentEnums"
import { Card, CardHeader, CardContent, CardFooter, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { StatusBadge } from "@/components/StatusBadge"
import { DOCUMENT_LIFECYCLE_TONE } from "@/lib/statusTones"
import {
  Archive,
  CircleCheck,
  CircleDashed,
  CircleX,
  ClipboardCheck,
  ExternalLink,
  Eye,
  Repeat,
  Trash2,
} from "lucide-react"

const STATUS_LABELS: Record<LifecycleStatus, string> = {
  DRAFT: "Черновик",
  IN_REVIEW: "На рассмотрении",
  NORMOCONTROL: "Нормоконтроль",
  APPROVED: "Согласован",
  ARCHIVED: "Архив",
  ANNULLED: "Аннулирован",
  REPLACED: "Заменён",
}

const STATUS_ICONS: Record<LifecycleStatus, ReactNode> = {
  DRAFT: <CircleDashed />,
  IN_REVIEW: <Eye />,
  NORMOCONTROL: <ClipboardCheck />,
  APPROVED: <CircleCheck />,
  ARCHIVED: <Archive />,
  ANNULLED: <CircleX />,
  REPLACED: <Repeat />,
}

interface DocumentCardProps {
  document: Document
  documentType?: DocumentType
  onDelete?: (id: string) => void
}

export function DocumentCard({ document, documentType, onDelete }: DocumentCardProps) {
  const {
    id,
    document_name,
    cipher,
    document_kind,
    lifecycle_status,
    section_code,
    mark,
  } = document

  const projectId = document.project_id

  return (
    <Card className="transition-shadow hover:shadow-2 focus-within:shadow-ring">
      <CardHeader className="pb-3">
        <CardTitle className="text-base leading-tight">{document_name}</CardTitle>
      </CardHeader>

      <CardContent className="space-y-3">
        {/* Cipher */}
        {cipher && (
          <div className="flex items-center gap-2">
            <span className="text-caption text-muted-foreground">Шифр:</span>
            <code className="rounded bg-muted px-1.5 py-0.5 font-mono text-caption">
              {cipher}
            </code>
          </div>
        )}

        {/* Badges row */}
        <div className="flex flex-wrap items-center gap-1.5">
          <StatusBadge
            tone={DOCUMENT_LIFECYCLE_TONE[lifecycle_status]}
            icon={STATUS_ICONS[lifecycle_status]}
            label={STATUS_LABELS[lifecycle_status]}
            title={STATUS_LABELS[lifecycle_status]}
          />

          <Badge variant="secondary">
            {document_kind === "ПД" ? "ПД" : "РД"}
          </Badge>

          {documentType && (
            <Badge variant="secondary">{documentType.name}</Badge>
          )}
        </div>

        {/* Section / Mark */}
        {(section_code || mark) && (
          <div className="flex flex-wrap gap-2 text-body text-muted-foreground">
            {section_code && (
              <span>
                Секция: <strong>{section_code}</strong>
              </span>
            )}
            {mark && (
              <span>
                Марка: <strong>{mark}</strong>
              </span>
            )}
          </div>
        )}
      </CardContent>

      <CardFooter className="gap-2 pt-2">
        <Button asChild variant="outline" size="sm">
          <Link
            to={`/projects/${projectId}/documents/${id}/edit`}
            onClick={(e) => e.stopPropagation()}
          >
            <ExternalLink aria-hidden="true" />
            Открыть
          </Link>
        </Button>
        {onDelete && (
          <Button
            variant="destructive"
            size="sm"
            onClick={(e) => {
              e.stopPropagation()
              onDelete(id)
            }}
          >
            <Trash2 aria-hidden="true" className="size-4" />
            Удалить
          </Button>
        )}
      </CardFooter>
    </Card>
  )
}
