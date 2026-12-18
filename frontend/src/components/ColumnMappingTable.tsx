import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import type { ColumnMappingPayload } from "@/api/importApi"

const FIELD_LABELS: Record<keyof ColumnMappingPayload, string> = {
  task_title: "Название задачи *",
  description: "Описание",
  deadline: "Дедлайн",
  section: "Раздел (от кого)",
  to_section: "Получатель (кому)",
  assignee: "Исполнитель",
}

const SKIP_VALUE = "__skip__"

/** Пример значения из первой строки данных (только для чтения). */
function sampleValue(value: unknown): string {
  if (value === null || value === undefined || value === "") return "—"
  const text = typeof value === "object" ? JSON.stringify(value) : String(value)
  return text.length > 60 ? `${text.slice(0, 60)}…` : text
}

interface ColumnMappingTableProps {
  columns: string[]
  mapping: Partial<ColumnMappingPayload>
  onChange: (mapping: Partial<ColumnMappingPayload>) => void
  /** Первая строка данных из предпросмотра — для колонки «Пример значения». */
  previewRow?: Record<string, unknown>
}

export function ColumnMappingTable({
  columns,
  mapping,
  onChange,
  previewRow,
}: ColumnMappingTableProps) {
  // Обратный маппинг: колонка → поле
  const columnToField: Record<string, keyof ColumnMappingPayload | ""> = {}
  for (const [field, col] of Object.entries(mapping)) {
    if (col) columnToField[col as string] = field as keyof ColumnMappingPayload
  }

  const handleChange = (column: string, fieldName: string) => {
    const next: Partial<ColumnMappingPayload> = { ...mapping }

    // Удаляем старую привязку этой колонки
    for (const key of Object.keys(next) as (keyof ColumnMappingPayload)[]) {
      if (next[key] === column) delete next[key]
    }

    // Удаляем это поле из других колонок
    if (fieldName !== SKIP_VALUE) {
      const field = fieldName as keyof ColumnMappingPayload
      next[field] = column
    }

    onChange(next)
  }

  if (columns.length === 0) {
    return (
      <p className="text-body text-muted-foreground">
        В выбранной строке заголовков не найдено колонок. Выберите другую строку
        заголовков.
      </p>
    )
  }

  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead scope="col" className="w-1/3">
            Колонка Excel
          </TableHead>
          <TableHead scope="col">Поле задачи</TableHead>
          <TableHead scope="col" className="w-1/3">
            Пример значения
          </TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {columns.map((column) => {
          const currentField = columnToField[column] || SKIP_VALUE
          return (
            <TableRow key={column}>
              <TableCell className="font-medium">{column}</TableCell>
              <TableCell>
                <Select
                  value={currentField}
                  onValueChange={(v) => handleChange(column, v)}
                >
                  <SelectTrigger
                    className="w-full"
                    aria-label={`Поле задачи для колонки «${column}»`}
                  >
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value={SKIP_VALUE}>— не импортировать —</SelectItem>
                    {Object.entries(FIELD_LABELS).map(([field, label]) => (
                      <SelectItem key={field} value={field}>
                        {label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </TableCell>
              <TableCell className="text-second text-muted-foreground">
                {previewRow ? sampleValue(previewRow[column]) : "—"}
              </TableCell>
            </TableRow>
          )
        })}
      </TableBody>
    </Table>
  )
}
