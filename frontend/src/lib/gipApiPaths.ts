/**
 * G-B08: пути новых маршрутов ManagementDecision / ImplementationPlan.
 *
 * Чистые функции без axios/React — используются API-клиентами и покрываются
 * `node --test`. Пути сверены с backend:
 *  - `backend/src/adapters/api/routes/release_stages.py` (G-B08, `/api`-префикс
 *    добавляет `apiClient` через `baseURL: "/api"`);
 *  - `docs/context/API.md`, раздел «G-B08 (P2): полный API-контур…».
 */

export const gipApiPaths = {
  /** `GET/POST /api/projects/{project_id}/management-decisions` */
  projectDecisions(projectId: string): string {
    return `/projects/${projectId}/management-decisions`
  },

  /** `PATCH /api/projects/{project_id}/management-decisions/{decision_id}` */
  decisionDraft(projectId: string, decisionId: string): string {
    return `/projects/${projectId}/management-decisions/${decisionId}`
  },

  /** `GET/POST /api/projects/{project_id}/management-decisions/{decision_id}/implementation-plans` */
  decisionPlans(projectId: string, decisionId: string): string {
    return `/projects/${projectId}/management-decisions/${decisionId}/implementation-plans`
  },

  /** `GET/PATCH /api/projects/{project_id}/implementation-plans/{plan_id}` */
  plan(projectId: string, planId: string): string {
    return `/projects/${projectId}/implementation-plans/${planId}`
  },

  /** `POST /api/projects/{project_id}/implementation-plans/{plan_id}/ready` */
  planReady(projectId: string, planId: string): string {
    return `/projects/${projectId}/implementation-plans/${planId}/ready`
  },

  /** `POST /api/projects/{project_id}/implementation-plans/{plan_id}/items` */
  planItems(projectId: string, planId: string): string {
    return `/projects/${projectId}/implementation-plans/${planId}/items`
  },

  /** `PATCH/DELETE /api/projects/{project_id}/implementation-plans/{plan_id}/items/{item_id}` */
  planItem(projectId: string, planId: string, itemId: string): string {
    return `/projects/${projectId}/implementation-plans/${planId}/items/${itemId}`
  },
} as const
