import { type EntityType } from "@/api/entityApi"
import { Card, CardHeader, CardContent, CardFooter, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Pencil, Trash2 } from "lucide-react"

function pluralize(one: string, few: string, many: string, n: number): string {
  const mod10 = n % 10
  const mod100 = n % 100
  if (mod10 === 1 && mod100 !== 11) return one
  if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return few
  return many
}

interface EntityTypeCardProps {
  entityType: EntityType
  onEdit: (id: string) => void
  onDelete: (id: string) => void
  /** Ролевой гейт: OBSERVER не видит действий записи (ТЗ §5.4, §6.6, §8.6). */
  canWrite?: boolean
  /** Идёт удаление этого типа — блокируем кнопки, чтобы не сработал дубль. */
  deleting?: boolean
}

export function EntityTypeCard({
  entityType,
  onEdit,
  onDelete,
  canWrite = true,
  deleting = false,
}: EntityTypeCardProps) {
  const { id, name, icon, description, schema, is_system } = entityType
  const fieldCount = schema.fields.length

  return (
    <Card className="transition-shadow hover:shadow-2 focus-within:shadow-ring">
      <CardHeader className="flex flex-row items-start gap-3">
        <div className="flex min-w-0 items-center gap-2">
          <span className="text-2xl" aria-hidden="true">
            {icon}
          </span>
          <CardTitle className="text-heading" role="heading" aria-level={2}>
            {name}
          </CardTitle>
        </div>
      </CardHeader>

      <CardContent className="space-y-2">
        <div className="flex flex-wrap items-center gap-1">
          {/* Счётчик полей и системность — не статусы: нейтральные бейджи. */}
          <Badge variant="secondary">
            {fieldCount} {pluralize("поле", "поля", "полей", fieldCount)}
          </Badge>
          {is_system ? <Badge variant="outline">Системный тип</Badge> : null}
        </div>
        {description && (
          <p className="text-body text-muted-foreground line-clamp-2">
            {description}
          </p>
        )}
      </CardContent>

      {canWrite ? (
        <CardFooter className="flex-wrap gap-2">
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={(e) => {
              e.stopPropagation()
              onEdit(id)
            }}
            disabled={deleting}
          >
            <Pencil aria-hidden="true" /> Редактировать
          </Button>
          {!is_system && (
            <Button
              type="button"
              variant="destructive"
              size="sm"
              onClick={(e) => {
                e.stopPropagation()
                onDelete(id)
              }}
              disabled={deleting}
            >
              <Trash2 aria-hidden="true" />
              {deleting ? "Удаление…" : "Удалить"}
            </Button>
          )}
        </CardFooter>
      ) : null}
    </Card>
  )
}
