import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import {
  cdeApi,
  type CdeCategory,
  type CdeCommentsQuery,
  type CdeFilters,
} from "@/api/cdeApi"

/** CDE-tracker: хуки TanStack Query (change cde-tracker, этап 4). */

export function useCdeMeta() {
  return useQuery({
    queryKey: ["cde", "meta"],
    queryFn: () => cdeApi.getMeta(),
    staleTime: 5 * 60 * 1000,
  })
}

export function useCdeFilters(projectId: string) {
  return useQuery({
    queryKey: ["cde", "filters", projectId],
    queryFn: () => cdeApi.getFilters(projectId),
    enabled: !!projectId,
    staleTime: 60 * 1000,
  })
}

export function useCdeComments(projectId: string, query: CdeCommentsQuery) {
  return useQuery({
    queryKey: ["cde", "comments", projectId, query],
    queryFn: () => cdeApi.getComments(projectId, query),
    enabled: !!projectId,
    placeholderData: (prev) => prev,
  })
}

export function useCdeSummary(projectId: string, filters: CdeFilters) {
  return useQuery({
    queryKey: ["cde", "summary", projectId, filters],
    queryFn: () => cdeApi.getSummary(projectId, filters),
    enabled: !!projectId,
  })
}

export function useCdeDynamics(
  projectId: string,
  filters: CdeFilters,
  dateFrom?: string,
  dateTo?: string,
) {
  return useQuery({
    queryKey: ["cde", "dynamics", projectId, filters, dateFrom, dateTo],
    queryFn: () => cdeApi.getDynamics(projectId, filters, dateFrom, dateTo),
    enabled: !!projectId,
  })
}

export function useCdeAuthors(projectId: string, filters: CdeFilters, limit = 30) {
  return useQuery({
    queryKey: ["cde", "authors", projectId, filters, limit],
    queryFn: () => cdeApi.getAuthors(projectId, filters, limit),
    enabled: !!projectId,
  })
}

export function useCdeDeadlines(projectId: string, filters: CdeFilters) {
  return useQuery({
    queryKey: ["cde", "deadlines", projectId, filters],
    queryFn: () => cdeApi.getDeadlines(projectId, filters),
    enabled: !!projectId,
  })
}

export function useCdeSyncLog(projectId: string, limit = 50) {
  return useQuery({
    queryKey: ["cde", "sync-log", projectId, limit],
    queryFn: () => cdeApi.getSyncLog(projectId, limit),
    enabled: !!projectId,
  })
}

export function useCdeSync(projectId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (mode: "incremental" | "full") => cdeApi.runSync(projectId, mode),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["cde", "sync-log", projectId] })
      queryClient.invalidateQueries({ queryKey: ["cde", "comments", projectId] })
      queryClient.invalidateQueries({ queryKey: ["cde", "summary", projectId] })
      queryClient.invalidateQueries({ queryKey: ["cde", "filters", projectId] })
    },
  })
}

export function useCdeUpdateCategory(projectId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({
      commentId,
      category,
      version,
    }: {
      commentId: number
      category: CdeCategory
      version: number
    }) => cdeApi.updateCategory(projectId, commentId, category, version),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["cde", "comments", projectId] })
      queryClient.invalidateQueries({ queryKey: ["cde", "summary", projectId] })
    },
  })
}
