import { type Entity, type FieldDefinition } from "@/api/entityApi"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { Button } from "@/components/ui/button"
import { EmptyState } from "@/components/EmptyState"
import { Pencil, Trash2 } from "lucide-react"
import { DynamicField } from "./DynamicField"

export interface DynamicTableProps {
  fields: FieldDefinition[]
  entities: Entity[]
  /** Подпись таблицы для скринридера (Спека §7.4). */
  caption?: string
  onEdit?: (entityId: string) => void
  onDelete?: (entityId: string) => void
  /** Идёт операция с записью — блокируем её кнопки, чтобы не сработал дубль. */
  pendingId?: string | null
}

export function DynamicTable({
  fields,
  entities,
  caption = "Записи",
  onEdit,
  onDelete,
  pendingId = null,
}: DynamicTableProps) {
  const hasActions = Boolean(onDelete || onEdit)

  if (entities.length === 0) {
    return (
      <EmptyState
        title="Записей пока нет"
        hint="Добавьте первую запись — она появится в таблице."
      />
    )
  }

  return (
    <div className="rounded-lg bg-card ring-1 ring-foreground/10">
      <Table aria-label={caption}>
        <TableHeader>
          <TableRow>
            {fields.map((f) => (
              <TableHead key={f.key} scope="col">
                {f.label}
              </TableHead>
            ))}
            {hasActions && (
              <TableHead scope="col" className="w-[1%]">
                <span className="sr-only">Действия</span>
              </TableHead>
            )}
          </TableRow>
        </TableHeader>
        <TableBody>
          {entities.map((entity) => {
            const pending = pendingId === entity.id
            return (
              <TableRow key={entity.id}>
                {fields.map((field) => (
                  <TableCell key={field.key}>
                    <DynamicField field={field} value={entity.data[field.key]} />
                  </TableCell>
                ))}
                {hasActions && (
                  <TableCell>
                    <div className="flex justify-end gap-1">
                      {onEdit ? (
                        <Button
                          type="button"
                          variant="ghost"
                          size="icon-sm"
                          onClick={() => onEdit(entity.id)}
                          disabled={pending}
                          aria-label="Изменить запись"
                          title="Изменить"
                        >
                          <Pencil aria-hidden="true" />
                        </Button>
                      ) : null}
                      {onDelete ? (
                        <Button
                          type="button"
                          variant="ghost"
                          size="icon-sm"
                          onClick={() => onDelete(entity.id)}
                          disabled={pending}
                          aria-label="Удалить запись"
                          title="Удалить"
                        >
                          <Trash2
                            aria-hidden="true"
                            className="text-status-attention"
                          />
                        </Button>
                      ) : null}
                    </div>
                  </TableCell>
                )}
              </TableRow>
            )
          })}
        </TableBody>
      </Table>
    </div>
  )
}
