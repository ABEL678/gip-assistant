import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import {
  cdeApi,
  type CdeCategory,
  type CdeCommentsQuery,
  type CdeFilters,
  type CdePlanQuery,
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

// ---------- План выдачи комплектов (этап 7) ----------

export function useCdePlanOverview(projectId: string, query: CdePlanQuery) {
  return useQuery({
    queryKey: ["cde", "plan", "overview", projectId, query],
    queryFn: () => cdeApi.getPlanOverview(projectId, query),
    enabled: !!projectId,
    placeholderData: (prev) => prev,
  })
}

export function useCdePlanSheets(projectId: string, query: CdePlanQuery) {
  return useQuery({
    queryKey: ["cde", "plan", "sheets", projectId, query],
    queryFn: () => cdeApi.getPlanSheets(projectId, query),
    enabled: !!projectId,
    placeholderData: (prev) => prev,
  })
}

export function useCdePlanUploadLog(projectId: string, limit = 30) {
  return useQuery({
    queryKey: ["cde", "plan", "upload-log", projectId, limit],
    queryFn: () => cdeApi.getPlanUploadLog(projectId, limit),
    enabled: !!projectId,
  })
}

function invalidatePlan(
  queryClient: ReturnType<typeof useQueryClient>,
  projectId: string,
) {
  queryClient.invalidateQueries({ queryKey: ["cde", "plan", "overview", projectId] })
  queryClient.invalidateQueries({ queryKey: ["cde", "plan", "sheets", projectId] })
  queryClient.invalidateQueries({ queryKey: ["cde", "plan", "upload-log", projectId] })
}

export function useCdePlanUploadKits(projectId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ files, replace }: { files: File[]; replace: boolean }) =>
      cdeApi.uploadPlanKits(projectId, files, replace),
    onSuccess: () => invalidatePlan(queryClient, projectId),
  })
}

export function useCdePlanUploadDrawings(projectId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ files, defaultKit }: { files: File[]; defaultKit: string }) =>
      cdeApi.uploadPlanDrawings(projectId, files, defaultKit),
    onSuccess: () => invalidatePlan(queryClient, projectId),
  })
}

export function useCdePlanDueDates(projectId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (changes: Record<string, string | null>) =>
      cdeApi.updatePlanDueDates(projectId, changes),
    onSuccess: () => invalidatePlan(queryClient, projectId),
  })
}

export function useCdePlanClear(projectId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => cdeApi.clearPlan(projectId),
    onSuccess: () => invalidatePlan(queryClient, projectId),
  })
}
