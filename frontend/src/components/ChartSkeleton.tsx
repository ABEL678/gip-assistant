import { Skeleton } from "@/components/ui/skeleton"
import { cn } from "@/lib/utils"

export interface ChartSkeletonProps {
  className?: string
}

const barClasses = ["h-1/2", "h-3/4", "h-2/5", "h-4/5", "h-3/5", "h-full"]

/** Скелетон графика в габаритах Recharts (Спека §4.7). */
export function ChartSkeleton({ className }: ChartSkeletonProps) {
  return (
    <div
      data-slot="chart-skeleton"
      role="status"
      aria-busy="true"
      aria-label="Загрузка графика"
      className={cn("rounded-xl bg-card p-4 shadow-1 ring-1 ring-foreground/10", className)}
    >
      <span className="sr-only">Загрузка графика…</span>
      <div aria-hidden="true" className="flex h-60 flex-col gap-3">
        <Skeleton className="h-4 w-1/4" />
        <div className="flex flex-1 items-end gap-2">
          {barClasses.map((barClass) => (
            <Skeleton key={barClass} className={cn("flex-1", barClass)} />
          ))}
        </div>
        <Skeleton className="h-3 w-full" />
      </div>
    </div>
  )
}
