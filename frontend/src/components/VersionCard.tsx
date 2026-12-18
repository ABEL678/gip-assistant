import { CircleCheck, Trash2 } from "lucide-react"
import { type DocumentVersion } from "@/api/documentVersionsApi"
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
import { StatusBadge } from "@/components/StatusBadge"
import { cn } from "@/lib/utils"

function formatBytes(bytes: number): string {
  if (bytes < 1024) return bytes + " B"
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + " KB"
  return (bytes / (1024 * 1024)).toFixed(1) + " MB"
}

/** ISO-дата/время → «ДД.ММ.ГГГГ, ЧЧ:ММ» без TZ-сдвигов (ТЗ §8.5). */
function formatUploadedAt(value: string): string {
  const date = formatIsoDate(value.slice(0, 10))
  const time = value.slice(11, 16)
  return time ? `${date}, ${time}` : date
}

interface VersionCardProps {
  version: DocumentVersion
  isCurrent: boolean
  onSetCurrent?: (id: string) => void
  onDelete?: (id: string) => void
}

export function VersionCard({
  version,
  isCurrent,
  onSetCurrent,
  onDelete,
}: VersionCardProps) {
  const {
    id,
    version: ver,
    size_bytes,
    format_original,
    file_name,
    hash_sha256,
    uploaded_at,
  } = version

  return (
    <Card
      className={cn(
        "transition-shadow hover:shadow-2",
        isCurrent && "border-2 border-status-done",
      )}
    >
      <CardHeader className="pb-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle className="text-base leading-tight">
            Версия {ver}
          </CardTitle>
          {isCurrent ? (
            <StatusBadge
              tone="done"
              icon={<CircleCheck />}
              label="Текущая"
              title="Текущая версия документа"
            />
          ) : null}
        </div>
      </CardHeader>

      <CardContent className="space-y-3">
        {/* Формат и имя файла */}
        <div className="flex flex-wrap items-center gap-1.5">
          <Badge variant="secondary">{format_original}</Badge>
          {file_name ? (
            <code className="rounded bg-muted px-1.5 py-0.5 font-mono text-caption">
              {file_name}
            </code>
          ) : null}
        </div>

        {/* Размер и дата загрузки */}
        <div className="flex flex-wrap gap-x-4 gap-y-1 text-body text-muted-foreground">
          <span className="tabular-nums">Размер: {formatBytes(size_bytes)}</span>
          <span>Загружена: {formatUploadedAt(uploaded_at)}</span>
        </div>

        {/* Хэш */}
        <div className="flex flex-wrap items-center gap-2 text-body">
          <span className="text-muted-foreground">SHA-256:</span>
          <code className="rounded bg-muted px-1.5 py-0.5 font-mono text-caption">
            {hash_sha256.slice(0, 8)}…
          </code>
        </div>
      </CardContent>

      <CardFooter className="gap-2 pt-2">
        {!isCurrent && onSetCurrent ? (
          <Button
            variant="outline"
            size="sm"
            onClick={(e) => {
              e.stopPropagation()
              onSetCurrent(id)
            }}
          >
            Сделать текущей
          </Button>
        ) : null}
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
