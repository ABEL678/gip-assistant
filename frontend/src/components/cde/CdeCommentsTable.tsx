import { useEffect, useMemo, useRef, useState } from "react"
import { createColumnHelper, tableFeatures, useTable } from "@tanstack/react-table"
import { ArrowDown, ArrowUp, ArrowUpDown } from "lucide-react"
import {
  CDE_CATEGORIES,
  type CdeCategory,
  type CdeComment,
} from "@/api/cdeApi"
import {
  CDE_ROW_HEIGHT,
  CDE_SORTABLE,
  CDE_VIEWPORT_HEIGHT,
  virtualWindow,
  type CdeSortOrder,
} from "@/lib/cdeTable"
import { Button } from "@/components/ui/button"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import {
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
 * Серверная пагинация и сортировка (manual — `page`, `page_size`, `sort`,
 * `order` уходят в API), виртуализация строк в прокручиваемом контейнере
 * фиксированной высоты (`lib/cdeTable.ts`), категория меняется селектом при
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
  sort: string
  order: CdeSortOrder
  allowWrite: boolean
  onSortChange: (columnId: string) => void
  onCategoryChange: (comment: CdeComment, category: CdeCategory) => void
  onPageChange: (page: number) => void
}

export function CdeCommentsTable({
  items,
  total,
  page,
  pageSize,
  sort,
  order,
  allowWrite,
  onSortChange,
  onCategoryChange,
  onPageChange,
}: CdeCommentsTableProps) {
  const scrollRef = useRef<HTMLDivElement | null>(null)
  const [scrollTop, setScrollTop] = useState(0)

  // Смена страницы/сортировки — показываем начало списка.
  useEffect(() => {
    setScrollTop(0)
    if (scrollRef.current) scrollRef.current.scrollTop = 0
  }, [page, sort, order])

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
              <span
                title={text}
                className="line-clamp-2 block max-w-[420px] whitespace-normal"
              >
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
  const rows = table.getRowModel().rows
  const window = virtualWindow(
    rows.length,
    scrollTop,
    CDE_VIEWPORT_HEIGHT,
    CDE_ROW_HEIGHT,
  )
  const visibleRows = rows.slice(window.start, window.end)
  const columnCount = columns.length
  const totalPages = Math.max(1, Math.ceil(total / pageSize))

  return (
    <div className="flex flex-col gap-2">
      <div
        ref={scrollRef}
        data-testid="cde-comments-scroll"
        className="overflow-auto rounded-lg bg-card ring-1 ring-foreground/10"
        style={{ maxHeight: CDE_VIEWPORT_HEIGHT }}
        onScroll={(e) => setScrollTop(e.currentTarget.scrollTop)}
      >
        <table className="w-full caption-bottom text-sm">
          <TableCaption className="sr-only">Реестр замечаний CDE-tracker</TableCaption>
          <TableHeader className="sticky top-0 z-10 bg-surface-sunken">
            {table.getHeaderGroups().map((headerGroup) => (
              <TableRow
                key={headerGroup.id}
                className="bg-surface-sunken hover:bg-surface-sunken"
              >
                {headerGroup.headers.map((header) => {
                  const columnId = header.column.id
                  const label =
                    typeof header.column.columnDef.header === "string"
                      ? header.column.columnDef.header
                      : columnId
                  const sortable = CDE_SORTABLE[columnId] != null
                  const active = sortable && sort === CDE_SORTABLE[columnId]
                  return (
                    <TableHead
                      key={header.id}
                      scope="col"
                      aria-sort={
                        active ? (order === "asc" ? "ascending" : "descending") : undefined
                      }
                    >
                      {header.isPlaceholder ? null : sortable ? (
                        <button
                          type="button"
                          className="inline-flex items-center gap-1 hover:text-foreground"
                          title={`Сортировать: ${label}`}
                          onClick={() => onSortChange(columnId)}
                        >
                          {label}
                          {active ? (
                            order === "asc" ? (
                              <ArrowUp aria-hidden="true" className="size-3.5" />
                            ) : (
                              <ArrowDown aria-hidden="true" className="size-3.5" />
                            )
                          ) : (
                            <ArrowUpDown
                              aria-hidden="true"
                              className="size-3.5 opacity-40"
                            />
                          )}
                        </button>
                      ) : (
                        label
                      )}
                    </TableHead>
                  )
                })}
              </TableRow>
            ))}
          </TableHeader>
          <TableBody>
            {window.top > 0 && (
              <tr aria-hidden="true" data-testid="cde-spacer-top" style={{ height: window.top }}>
                <td colSpan={columnCount} className="p-0" />
              </tr>
            )}
            {visibleRows.map((row) => (
              <TableRow
                key={row.id}
                className="relative hover:bg-row-hover"
                style={{ height: CDE_ROW_HEIGHT }}
              >
                {row.getAllCells().map((cell) => (
                  <TableCell key={cell.id} className="overflow-hidden">
                    <table.FlexRender cell={cell} />
                  </TableCell>
                ))}
              </TableRow>
            ))}
            {window.bottom > 0 && (
              <tr aria-hidden="true" data-testid="cde-spacer-bottom" style={{ height: window.bottom }}>
                <td colSpan={columnCount} className="p-0" />
              </tr>
            )}
          </TableBody>
        </table>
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
