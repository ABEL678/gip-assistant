import { type ProjectStandard, type ProjectStandardType } from "@/api/projectStandardApi"
import { Card, CardHeader, CardContent, CardFooter, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Pencil, Trash2 } from "lucide-react"

const TYPE_LABELS: Record<ProjectStandardType, string> = {
  deadline: "Срок",
  composition: "Состав",
  format: "Формат",
}

const TYPE_BADGE: Record<ProjectStandardType, "default" | "secondary" | "outline"> = {
  deadline: "default",
  composition: "secondary",
  format: "outline",
}

interface ProjectStandardCardProps {
  standard: ProjectStandard
  onEdit: (standard: ProjectStandard) => void
  onDelete: (id: string) => void
  /** Ролевой гейт: OBSERVER не видит действий записи (ТЗ §5.4, §6.6, §8.6). */
  canWrite?: boolean
  /** Идёт удаление этого стандарта. */
  deleting?: boolean
}

export function ProjectStandardCard({
  standard,
  onEdit,
  onDelete,
  canWrite = true,
  deleting = false,
}: ProjectStandardCardProps) {
  const { id, type, value, premise_id, created_at } = standard

  const valuePreview = value
    ? JSON.stringify(value).replace(/\n/g, " ").slice(0, 120) + (JSON.stringify(value).length > 120 ? "…" : "")
    : "—"

  return (
    <Card className="transition-shadow hover:shadow-2 focus-within:shadow-ring">
      <CardHeader className="flex flex-row items-start justify-between gap-3">
        <CardTitle className="flex-1 text-base">
          Стандарт: {premise_id.slice(0, 8)}…
        </CardTitle>
        {/* Тип стандарта — не статус: бейдж на токенах (Спека §4.5). */}
        <Badge variant={TYPE_BADGE[type]}>
          {TYPE_LABELS[type]}
        </Badge>
      </CardHeader>

      <CardContent className="space-y-2 text-sm">
        <p className="text-muted-foreground font-mono text-caption break-all">
          {valuePreview}
        </p>
        <p className="text-caption text-muted-foreground">
          Создан: {new Date(created_at).toLocaleDateString("ru-RU")}
        </p>
      </CardContent>

      {canWrite ? (
        <CardFooter className="flex-wrap gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={(e) => {
              e.stopPropagation()
              onEdit(standard)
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
