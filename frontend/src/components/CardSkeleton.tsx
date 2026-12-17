import { Skeleton } from "@/components/ui/skeleton"
import { cn } from "@/lib/utils"

export interface CardSkeletonProps {
  /** Сколько карточек-заглушек показать (сетка 1/2/3 колонки). */
  count?: number
  className?: string
}

/** Скелетон карточки/сетки карточек (Спека §4.7). */
export function CardSkeleton({ count = 1, className }: CardSkeletonProps) {
  const indexes = Array.from({ length: count }, (_, index) => index)

  return (
    <div
      data-slot="card-skeleton"
      role="status"
      aria-busy="true"
      aria-label="Загрузка карточки"
      className={cn("grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3", className)}
    >
      <span className="sr-only">Загрузка данных…</span>
      {indexes.map((index) => (
        <div
          key={index}
          aria-hidden="true"
          className="flex flex-col gap-3 rounded-xl bg-card p-4 shadow-1 ring-1 ring-foreground/10"
        >
          <Skeleton className="h-5 w-2/3" />
          <Skeleton className="h-4 w-1/3" />
          <Skeleton className="h-4 w-full" />
          <Skeleton className="h-4 w-4/5" />
        </div>
      ))}
    </div>
  )
}
