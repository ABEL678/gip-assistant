import { type Norm, NORM_TYPE_LABELS } from "@/api/normApi"
import { Card, CardHeader, CardContent, CardFooter, CardTitle } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import { ExternalLink, Pencil, Trash2 } from "lucide-react"

interface NormCardProps {
  norm: Norm
  onEdit: (norm: Norm) => void
  onDelete: (id: string) => void
  /** Ролевой гейт: OBSERVER не видит действий записи (ТЗ §5.4, §6.6, §8.6). */
  canWrite?: boolean
  /** Идёт удаление этой нормы. */
  deleting?: boolean
}

export function NormCard({
  norm,
  onEdit,
  onDelete,
  canWrite = true,
  deleting = false,
}: NormCardProps) {
  const { id, code, title, norm_type, source_url, issued_at } = norm

  return (
    <Card className="transition-shadow hover:shadow-2 focus-within:shadow-ring">
      <CardHeader className="flex flex-row items-start justify-between gap-3">
        <div className="min-w-0 flex-1 space-y-1">
          <CardTitle className="text-base">{code}</CardTitle>
          <p className="text-body">{title}</p>
        </div>
        {/* Тип нормы — не статус: нейтральный бейдж на токенах (Спека §4.5). */}
        <Badge variant="secondary">{NORM_TYPE_LABELS[norm_type]}</Badge>
      </CardHeader>

      <CardContent className="space-y-2 text-sm">
        {source_url ? (
          <a
            href={source_url}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 rounded-sm text-caption text-primary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:shadow-ring"
          >
            <ExternalLink aria-hidden="true" className="size-3" /> Источник
          </a>
        ) : null}
        {issued_at ? (
          <p className="text-caption text-muted-foreground">
            Дата введения: {new Date(issued_at).toLocaleDateString("ru-RU")}
          </p>
        ) : null}
      </CardContent>

      {canWrite ? (
        <CardFooter className="flex-wrap gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={(e) => {
              e.stopPropagation()
              onEdit(norm)
            }}
            disabled={deleting}
          >
            <Pencil aria-hidden="true" /> Изменить
          </Button>
          <Button
            variant="destructive"
            size="sm"
            onClick={(e) => {
              e.stopPropagation()
              onDelete(id)
            }}
            disabled={deleting}
          >
            <Trash2 aria-hidden="true" /> {deleting ? "Удаление…" : "Удалить"}
          </Button>
        </CardFooter>
      ) : null}
    </Card>
  )
}
