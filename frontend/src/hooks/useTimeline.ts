import { useQuery } from "@tanstack/react-query"
import { timelineApi, type TimelineFilters } from "@/api/timelineApi"

/**
 * Строки плана-графика проекта (server state — только TanStack Query).
 *
 * Ключ включает окно дат **и** `limit`: каждый диапазон и каждый размер
 * выдачи кэшируются отдельно, повторный возврат к тому же окну не бьёт по
 * API, а смена лимита запрашивает данные заново (MINOR-6 аудита 15.12.2026).
 */
export function useTimeline(projectId: string | undefined, filters: TimelineFilters) {
  return useQuery({
    queryKey: [
      "timeline",
      projectId,
      filters.dateFrom ?? "",
      filters.dateTo ?? "",
      filters.limit ?? "",
    ],
    queryFn: () => timelineApi.get(projectId!, filters),
    enabled: !!projectId,
  })
}
