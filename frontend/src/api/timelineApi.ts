import { apiClient } from "./client"
import { type TimelineResponse } from "@/lib/timelineLayout"

export type { TimelineResponse }

/** Фильтры выборки строк графика. */
export interface TimelineFilters {
  /** Начало окна (ISO-дата, включительно). */
  dateFrom?: string
  /** Конец окна (ISO-дата, включительно). */
  dateTo?: string
  limit?: number
}

export const timelineApi = {
  /**
   * Строки плана-графика проекта.
   *
   * Один плоский список задач с датами, статусом и признаком просрочки; окно
   * дат сужает выборку на сервере, поэтому тяжёлый ответ «весь проект» не
   * запрашивается. Критический путь приходит с `available: false` + `reason`,
   * пока в модели нет зависимостей между задачами.
   */
  async get(projectId: string, filters?: TimelineFilters): Promise<TimelineResponse> {
    const { data } = await apiClient.get<TimelineResponse>(
      `/projects/${projectId}/timeline`,
      {
        params: {
          date_from: filters?.dateFrom || undefined,
          date_to: filters?.dateTo || undefined,
          limit: filters?.limit,
        },
      },
    )
    return data
  },
}
