import { useCallback, useEffect, useState } from "react"
import { useQuery } from "@tanstack/react-query"
import type { RunEvent } from "@sod/agent-builder-editor"
import { agentBuilderApi } from "@/api/agentBuilderApi"
import {
  isTerminalRunStatus,
  mergeRunEvents,
  nextCursorFromPage,
  normalizeEvents,
  type EventsPageLike,
} from "@/lib/agentRuns"

/**
 * Опрос событий запуска с курсором `after_seq` через TanStack Query
 * (волна 2.5, задача 6.2).
 *
 * - ключ запроса включает курсор: `["agent-builder","run-events",project,run,cursor]`;
 *   после каждой порции курсор сдвигается на `next_after_seq` (не уменьшается),
 *   `has_more` → следующая порция запрашивается сразу;
 * - `refetchInterval` работает, пока статус не терминальный
 *   (`succeeded/failed/cancelled/budget_exceeded/guardrail_blocked`);
 * - при ошибке опрос останавливается (`refetchInterval` → false), ошибка
 *   показывается пользователю; `refetch()` повторяет запрос с тем же курсором,
 *   поэтому уже полученные события не дублируются (склейка по `seq`);
 * - если запуск уже терминальный (статус из списка/ответа создания), опрос
 *   не запускается вовсе.
 */

export const RUN_POLL_INTERVAL_MS = 1500

export interface UseAgentRunEventsOptions {
  pollIntervalMs?: number
  /** Статус из списка/ответа создания: терминальный → опрос не нужен. */
  initialStatus?: string | null
  enabled?: boolean
}

export interface AgentRunEventsState {
  events: RunEvent[]
  status: string | null
  isTerminal: boolean
  lastSeq: number
  error: unknown
  isError: boolean
  isFetching: boolean
  refetch: () => void
}

export function useAgentRunEvents(
  projectId: string,
  runId: number | null,
  options: UseAgentRunEventsOptions = {},
): AgentRunEventsState {
  const pollIntervalMs = options.pollIntervalMs ?? RUN_POLL_INTERVAL_MS
  const initialStatus = options.initialStatus ?? null
  const startedTerminal = isTerminalRunStatus(initialStatus)

  const [cursor, setCursor] = useState(0)
  const [events, setEvents] = useState<RunEvent[]>([])
  const [status, setStatus] = useState<string | null>(initialStatus)
  const [terminal, setTerminal] = useState(startedTerminal)
  // В терминальном статусе опрос остановлен: сдвиг курсора не создаёт новый запрос.
  const enabled = (options.enabled ?? true) && runId !== null && !terminal

  const query = useQuery({
    queryKey: ["agent-builder", "run-events", projectId, runId, cursor],
    queryFn: ({ signal }) => {
      if (runId === null) throw new Error("runId не задан")
      return agentBuilderApi.getRunEvents(projectId, runId, cursor, signal)
    },
    enabled,
    retry: false,
    refetchOnWindowFocus: false,
    refetchInterval: (q) => {
      // Ошибка — опрос остановлен до ручного «Повторить».
      if (q.state.error) return false
      const data = q.state.data
      if (data) {
        const page = data as unknown as EventsPageLike & { is_terminal?: boolean; status?: string }
        if (page.is_terminal || isTerminalRunStatus(page.status)) return false
      }
      return pollIntervalMs
    },
  })

  const data = query.data
  // События и курсор накапливаются по страницам опроса: это синхронизация с
  // внешним источником (ответом query), а не производное состояние рендера.
  useEffect(() => {
    if (!data) return
    const page = data as unknown as EventsPageLike & { is_terminal?: boolean; status?: string | null }
    const incoming = normalizeEvents(page.events)
    // oxlint-disable-next-line react/set-state-in-effect
    setEvents((previous) => mergeRunEvents(previous, incoming))
    // Курсор не уменьшается; если сервер не продвинул next_after_seq при has_more,
    // ключ запроса не меняется и следующий запрос уйдёт по обычному интервалу.
    setCursor((previous) => nextCursorFromPage(previous, { ...page, events: incoming }))
    if (typeof page.status === "string") setStatus(page.status)
    if (page.is_terminal || isTerminalRunStatus(page.status)) setTerminal(true)
  }, [data])

  const refetch = useCallback(() => {
    void query.refetch()
  }, [query])

  return {
    events,
    status,
    isTerminal: terminal || isTerminalRunStatus(status),
    lastSeq: cursor,
    error: query.error,
    isError: query.isError,
    isFetching: query.isFetching,
    refetch,
  }
}
