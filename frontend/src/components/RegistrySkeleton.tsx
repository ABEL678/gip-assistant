import { Skeleton } from "@/components/ui/skeleton"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { cn } from "@/lib/utils"

export interface RegistrySkeletonProps {
  rows?: number
  cols?: number
  className?: string
}

/**
 * Скелетон таблицы-реестра (Спека §4.4, §4.7).
 *
 * Контейнер — `aria-busy` + текстовая подпись для скринридера; сами
 * skeleton-блоки скрыты от вспомогательных технологий.
 */
export function RegistrySkeleton({
  rows = 5,
  cols = 4,
  className,
}: RegistrySkeletonProps) {
  const columnIndexes = Array.from({ length: cols }, (_, index) => index)
  const rowIndexes = Array.from({ length: rows }, (_, index) => index)

  return (
    <div
      data-slot="registry-skeleton"
      role="status"
      aria-busy="true"
      aria-label="Загрузка списка"
      className={cn("rounded-lg bg-card ring-1 ring-foreground/10", className)}
    >
      <span className="sr-only">Загрузка данных…</span>
      <Table>
        <TableHeader>
          <TableRow className="bg-surface-sunken hover:bg-surface-sunken">
            {columnIndexes.map((column) => (
              <TableHead key={column}>
                <Skeleton className="h-3 w-24" />
              </TableHead>
            ))}
          </TableRow>
        </TableHeader>
        <TableBody>
          {rowIndexes.map((row) => (
            <TableRow key={row} className="hover:bg-transparent">
              {columnIndexes.map((column) => (
                <TableCell key={column}>
                  <Skeleton
                    className={cn("h-4", column === 0 ? "w-48" : "w-24")}
                  />
                </TableCell>
              ))}
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  )
}
