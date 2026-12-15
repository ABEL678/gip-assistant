import { useQuery } from "@tanstack/react-query"
import { projectsApi } from "@/api/projectsApi"

export function useProjects() {
  return useQuery({
    queryKey: ["projects"],
    queryFn: projectsApi.getAll,
  })
}

/** Участники проекта — источник выбора субъекта RACI-роли. */
export function useProjectMembers(projectId: string) {
  return useQuery({
    queryKey: ["project-members", projectId],
    queryFn: () => projectsApi.getMembers(projectId),
    enabled: !!projectId,
  })
}
