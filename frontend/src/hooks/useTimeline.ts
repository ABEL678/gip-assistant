import { useQuery } from "@tanstack/react-query"
import { timelineApi, type TimelineFilters } from "@/api/timelineApi"

/**
 * Строки плана-графика проекта (server state — только TanStack Query).
 *
 * Ключ включает окно дат: каждый диапазон кэшируется отдельно, повторный
 * возврат к тому же окну не бьёт по API.
 */
export function useTimeline(projectId: string | undefined, filters: TimelineFilters) {
  return useQuery({
    queryKey: [
      "timeline",
      projectId,
      filters.dateFrom ?? "",
      filters.dateTo ?? "",
    ],
    queryFn: () => timelineApi.get(projectId!, filters),
    enabled: !!projectId,
  })
}
