import { type Result } from "@/api/resultApi"
import { Card, CardHeader, CardContent, CardFooter, CardTitle } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Pencil, Trash2 } from "lucide-react"

interface ResultCardProps {
  result: Result
  onEdit: (result: Result) => void
  onDelete: (id: string) => void
  /** Ролевой гейт: OBSERVER не видит действий записи (ТЗ §5.4, §6.6, §8.6). */
  canWrite?: boolean
  /** Идёт удаление этого результата. */
  deleting?: boolean
}

export function ResultCard({
  result,
  onEdit,
  onDelete,
  canWrite = true,
  deleting = false,
}: ResultCardProps) {
  const { id, formulation, source, created_at } = result

  return (
    <Card className="transition-shadow hover:shadow-2 focus-within:shadow-ring">
      <CardHeader className="flex flex-row items-start justify-between gap-3">
        <CardTitle className="flex-1 text-base">{formulation}</CardTitle>
      </CardHeader>

      <CardContent className="space-y-2 text-sm">
        {source ? (
          <p className="text-muted-foreground">Источник: {source}</p>
        ) : null}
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
              onEdit(result)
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
