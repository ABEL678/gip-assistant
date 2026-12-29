import { useMemo } from "react"
import { createColumnHelper, tableFeatures, useTable } from "@tanstack/react-table"
import {
  CDE_CATEGORIES,
  type CdeCategory,
  type CdeComment,
} from "@/api/cdeApi"
import { Button } from "@/components/ui/button"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import {
  Table,
  TableBody,
  TableCaption,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"

/**
 * CDE-tracker: реестр замечаний на `@tanstack/react-table` (v9 API проекта).
 *
 * Серверная пагинация (manual — `page`, `page_size` уходят в API), строки
 * рендерятся страницей (`CdeTrackerPage`), категория меняется селектом при
 * праве записи (optimistic locking: `version` уходит в PATCH; 409 — тост с
 * предложением перезагрузить).
 */

const cdeTableFeatures = tableFeatures({})
const columnHelper = createColumnHelper<typeof cdeTableFeatures, CdeComment>()

const NONE_CATEGORY = "__none__"

export interface CdeCommentsTableProps {
  items: CdeComment[]
  total: number
  page: number
  pageSize: number
  allowWrite: boolean
  onCategoryChange: (comment: CdeComment, category: CdeCategory) => void
  onPageChange: (page: number) => void
}

export function CdeCommentsTable({
  items,
  total,
  page,
  pageSize,
  allowWrite,
  onCategoryChange,
  onPageChange,
}: CdeCommentsTableProps) {
  const columns = useMemo(
    () =>
      columnHelper.columns([
        columnHelper.accessor("id", {
          header: "№",
          cell: (info) => <span className="tabular-nums">{info.getValue()}</span>,
        }),
        columnHelper.accessor("complex", {
          header: "Комплект / лист",
          cell: (info) => {
            const row = info.row.original
            const sheetLabel = [row.sheet_number, row.sheet_name]
              .filter(Boolean)
              .join(" · ")
            return (
              <div className="flex flex-col">
                <span className="font-medium">{info.getValue() || "—"}</span>
                {sheetLabel && (
                  <span className="text-caption text-muted-foreground">
                    {sheetLabel}
                  </span>
                )}
              </div>
            )
          },
        }),
        columnHelper.accessor("comment", {
          header: "Замечание",
          cell: (info) => {
            const text = info.getValue() ?? ""
            const short = text.length > 120 ? `${text.slice(0, 120)}…` : text
            return (
              <span title={text} className="block max-w-[420px] whitespace-pre-wrap">
                {short || "—"}
              </span>
            )
          },
        }),
        columnHelper.accessor("author", {
          header: "Автор",
          cell: (info) => info.getValue() || "—",
        }),
        columnHelper.accessor("status", {
          header: "Статус",
          cell: (info) => info.getValue() || "—",
        }),
        columnHelper.accessor("sheet_group", {
          header: "Статус листа",
          cell: (info) => info.getValue(),
        }),
        columnHelper.accessor("created", {
          header: "Создано",
          cell: (info) => (info.getValue() ?? "").slice(0, 10) || "—",
        }),
        columnHelper.accessor("category", {
          header: "Категория",
          cell: (info) => {
            const row = info.row.original
            const value = info.getValue() ?? ""
            if (!allowWrite) {
              return (
                <span className="text-caption">
                  {value || "—"}
                </span>
              )
            }
            return (
              <Select
                value={value || NONE_CATEGORY}
                onValueChange={(next) => {
                  if (next !== NONE_CATEGORY && next !== value) {
                    onCategoryChange(row, next as CdeCategory)
                  }
                }}
              >
                <SelectTrigger
                  className="min-w-[200px]"
                  aria-label={`Категория замечания ${row.id}`}
                >
                  <SelectValue placeholder="Не назначена" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={NONE_CATEGORY} disabled>
                    Не назначена
                  </SelectItem>
                  {CDE_CATEGORIES.map((c) => (
                    <SelectItem key={c} value={c}>
                      {c}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            )
          },
        }),
      ]),
    [allowWrite, onCategoryChange],
  )

  const table = useTable({ features: cdeTableFeatures, columns, data: items })
  const totalPages = Math.max(1, Math.ceil(total / pageSize))

  return (
    <div className="flex flex-col gap-2">
      <div className="overflow-x-auto rounded-lg bg-card ring-1 ring-foreground/10">
        <Table>
          <TableCaption className="sr-only">Реестр замечаний CDE-tracker</TableCaption>
          <TableHeader>
            {table.getHeaderGroups().map((headerGroup) => (
              <TableRow
                key={headerGroup.id}
                className="bg-surface-sunken hover:bg-surface-sunken"
              >
                {headerGroup.headers.map((header) => {
                  const label =
                    typeof header.column.columnDef.header === "string"
                      ? header.column.columnDef.header
                      : header.column.id
                  return (
                    <TableHead key={header.id} scope="col">
                      {header.isPlaceholder ? null : label}
                    </TableHead>
                  )
                })}
              </TableRow>
            ))}
          </TableHeader>
          <TableBody>
            {table.getRowModel().rows.map((row) => (
              <TableRow key={row.id} className="relative hover:bg-row-hover">
                {row.getAllCells().map((cell) => (
                  <TableCell key={cell.id}>
                    <table.FlexRender cell={cell} />
                  </TableCell>
                ))}
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
      <div className="flex items-center justify-between gap-2">
        <span className="text-caption text-muted-foreground" data-testid="cde-total">
          Всего: {total}
        </span>
        <div className="flex items-center gap-2">
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={page <= 1}
            onClick={() => onPageChange(page - 1)}
          >
            Назад
          </Button>
          <span className="text-caption tabular-nums">
            Стр. {page} из {totalPages}
          </span>
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={page >= totalPages}
            onClick={() => onPageChange(page + 1)}
          >
            Вперёд
          </Button>
        </div>
      </div>
    </div>
  )
}
