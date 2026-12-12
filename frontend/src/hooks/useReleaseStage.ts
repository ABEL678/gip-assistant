import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import {
  releaseStageApi,
  type PullContract,
  type ReleaseStageSyncRequest,
} from "@/api/releaseStageApi"

export function useReleaseStages(projectId: string) {
  return useQuery({
    queryKey: ["release-stages", projectId],
    queryFn: () => releaseStageApi.fetchStages(projectId),
    enabled: !!projectId,
  })
}

export function useReleaseStageOverview(stageId: string) {
  return useQuery({
    queryKey: ["release-stage", stageId],
    queryFn: () => releaseStageApi.fetchOverview(stageId),
    enabled: !!stageId,
  })
}

export function useSpineHealth() {
  return useQuery({
    queryKey: ["spine-health"],
    queryFn: () => releaseStageApi.fetchSpineHealth(),
  })
}

/** К1/К2 вниз: «Синхронизировать (К1/К2)». */
export function useSyncStage(stageId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (payload?: ReleaseStageSyncRequest) =>
      releaseStageApi.syncStage(stageId, payload),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["release-stage", stageId] })
      queryClient.invalidateQueries({ queryKey: ["spine-health"] })
    },
  })
}

/** Pull К3/К4/К5 из СОД: «Обновить из СОД».
 *
 * `projectCode` — код проекта из маршрута страницы: адрес pull-триггера
 * называет проект (`/spine/projects/{code}/pull/k3`), и по нему сервер
 * проверяет членство. `stageId` остаётся ключом этапа в теле запроса.
 */
export function usePullContract(projectCode: string, stageId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (contract: PullContract) =>
      releaseStageApi.pullContract(projectCode, stageId, contract),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["release-stage", stageId] })
      queryClient.invalidateQueries({ queryKey: ["spine-health"] })
    },
  })
}
