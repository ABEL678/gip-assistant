import { apiClient } from "./client"

/**
 * CDE-tracker API — `/api/cde/*` (change cde-tracker, этап 4).
 *
 * Тонкий типизированный слой над `apiClient` GIP: JWT, refresh и baseURL `/api`
 * живут в `client.ts`. Проект проверяется backend'ом (`project_id` пути,
 * AUTH_GUARDED + ROLE_GUARD), роли — матрицей прав.
 */

export const CDE_CATEGORIES = [
  "Принято/корректное",
  "Формальное/нет влияния на СМР",
  "Доп.требование/отсутствует в ТЗ",
  "Не принято/нарушение ТНПА",
] as const

export type CdeCategory = (typeof CDE_CATEGORIES)[number]

export interface CdeMeta {
  enabled: boolean
  source: string
  ready: boolean
  sync_enabled: boolean
}

export interface CdeFilterOption {
  code: string
  label: string
}

export interface CdeFilterOptions {
  disciplines: CdeFilterOption[]
  sections: string[]
  complexes: string[]
  locations: string[]
  marks: string[]
  remark_statuses: string[]
  sheet_groups: string[]
  categories: string[]
}

export interface CdeComment {
  id: number
  doc_id: number
  comment: string | null
  status: string | null
  doc_status: string
  sheet_group: string
  author: string | null
  discipline: string | null
  section: string | null
  complex: string | null
  location: string
  marka: string
  sheet: string
  sheet_raw: string | null
  sheet_number: string | null
  sheet_name: string | null
  created: string | null
  fix_date: string | null
  category: string | null
  category_date: string | null
  category_user: string | null
  category_version: number
  holder: string
  our_status: string | null
  our_bucket: string | null
  customer_bucket: string | null
  category_flag: string
  due_date: string | null
  days_overdue_work: number
  days_waiting_customer: number
  vitro_guid: string | null
  vitro_version: number | null
}

export interface CdeCommentsPage {
  items: CdeComment[]
  total: number
  page: number
  page_size: number
}

export interface CdeFilters {
  discipline?: string[]
  section?: string[]
  location?: string[]
  complex?: string[]
  marka?: string
  status?: string[]
  sheet_group?: string[]
  category?: string[]
  q?: string
}

export interface CdeCommentsQuery extends CdeFilters {
  page?: number
  page_size?: number
  sort?: string
  order?: "asc" | "desc"
}

export interface CdeSummary {
  scale: {
    total_all: number
    closed: number
    completed: number
    annulled: number
    no_status: number
  }
  sheets: { total: number; by_group: Record<string, number> }
  ours: {
    total: number
    new: number
    in_work: number
    rejected: number
    discussion: number
    in_time: number
    overdue: number
  }
  customer: {
    total: number
    in_time: number
    overdue: number
    by_bucket: Record<string, number>
    customer_a: number
    annulled: number
  }
  categories: {
    total: number
    by_category: Record<string, number>
    none: number
  }
}

export interface CdeDynamicsMonth {
  month: string
  created: number
  answers: number
  closed: number
}

export interface CdeAuthorsResponse {
  total_authors: number
  items: { author: string; total: number; ours: number; customer: number }[]
}

export interface CdeDeadlines {
  sheet_groups: Record<string, number>
  our_buckets: Record<string, number>
  customer_buckets: Record<string, number>
  our_overdue: number
  customer_overdue: number
}

export interface CdeSyncLogEntry {
  id?: number
  started_at: string | null
  finished_at: string | null
  source: string
  mode: string
  status: string
  created: number
  updated: number
  errors: number
  changed: boolean
  insecure_tls: boolean
  message: string | null
}

export interface CdeCategoryUpdateResult {
  comment_id: number
  category: string
  category_version: number
  category_user: string
}

// ---------- План выдачи комплектов (этап 7) ----------

export interface CdePlanTotals {
  kits_total: number
  kits_loaded: number
  kits_passed: number
  kits_plan: number
  sheets_total: number
  sheets_vitro: number
  sheets_plan: number
  sheets_excess: number
  sheets_remaining: number
  sheets_done: number
}

export interface CdePlanItem {
  kind: "group" | "kit" | "total"
  code: string
  name: string
  discipline: string
  section: string
  status: string
  sheets_vitro: number
  sheets_plan: number
  due_date: string | null
  in_vitro: boolean
  updated_at: string
  updated_by: string
}

export interface CdePlanFilterOptions {
  disciplines: string[]
  sections: string[]
  locations: string[]
  complexes: { code: string; name: string }[]
  markas: string[]
}

export interface CdePlanOverview {
  items: CdePlanItem[]
  totals: CdePlanTotals
  period_label: string
  filter_options: CdePlanFilterOptions
  kit_status_options: string[]
  has_plan_data: boolean
}

export interface CdePlanQuery {
  discipline?: string[]
  section?: string[]
  location?: string[]
  complex?: string[]
  marka?: string
  kit_status?: string[]
  only_dated?: boolean
  date_from?: string
  date_to?: string
}

export interface CdePlanSheetsResult {
  items: Record<string, string>[]
  total: number
  shown: number
  period_label: string
}

export interface CdePlanUploadResult {
  saved: number
  removed?: number
  kits?: number
  skipped_new_kits?: number
  warnings: string[]
}

export interface CdePlanUploadLogEntry {
  id?: number
  uploaded_at: string
  uploaded_by: string | null
  filename: string | null
  kind: string | null
  rows: number | null
  status: string
  message: string | null
}

function planFiltersToParams(query: CdePlanQuery): Record<string, unknown> {
  return compactParams({
    discipline: query.discipline,
    section: query.section,
    location: query.location,
    complex: query.complex,
    marka: query.marka,
    kit_status: query.kit_status,
    only_dated: query.only_dated ? true : undefined,
    date_from: query.date_from,
    date_to: query.date_to,
  })
}

function compactParams(params: Record<string, unknown>): Record<string, unknown> {
  const out: Record<string, unknown> = {}
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "") continue
    if (Array.isArray(value) && value.length === 0) continue
    out[key] = value
  }
  return out
}

function filtersToParams(filters: CdeFilters): Record<string, unknown> {
  return compactParams({
    discipline: filters.discipline,
    section: filters.section,
    location: filters.location,
    complex: filters.complex,
    marka: filters.marka,
    status: filters.status,
    sheet_group: filters.sheet_group,
    category: filters.category,
    q: filters.q,
  })
}

export const cdeApi = {
  async getMeta(): Promise<CdeMeta> {
    const { data } = await apiClient.get<CdeMeta>("/cde/meta")
    return data
  },

  async getFilters(projectId: string): Promise<CdeFilterOptions> {
    const { data } = await apiClient.get<CdeFilterOptions>(
      `/cde/projects/${projectId}/filters`,
    )
    return data
  },

  async getComments(
    projectId: string,
    query: CdeCommentsQuery = {},
  ): Promise<CdeCommentsPage> {
    const { page, page_size, sort, order, ...filters } = query
    const { data } = await apiClient.get<CdeCommentsPage>(
      `/cde/projects/${projectId}/comments`,
      {
        params: compactParams({
          ...filtersToParams(filters),
          page,
          page_size,
          sort,
          order,
        }),
      },
    )
    return data
  },

  async getSummary(projectId: string, filters: CdeFilters = {}): Promise<CdeSummary> {
    const { data } = await apiClient.get<CdeSummary>(
      `/cde/projects/${projectId}/analytics/summary`,
      { params: filtersToParams(filters) },
    )
    return data
  },

  async getDynamics(
    projectId: string,
    filters: CdeFilters = {},
    dateFrom?: string,
    dateTo?: string,
  ): Promise<{ months: CdeDynamicsMonth[] }> {
    const { data } = await apiClient.get<{ months: CdeDynamicsMonth[] }>(
      `/cde/projects/${projectId}/analytics/dynamics`,
      {
        params: compactParams({
          ...filtersToParams(filters),
          date_from: dateFrom,
          date_to: dateTo,
        }),
      },
    )
    return data
  },

  async getAuthors(
    projectId: string,
    filters: CdeFilters = {},
    limit = 30,
  ): Promise<CdeAuthorsResponse> {
    const { data } = await apiClient.get<CdeAuthorsResponse>(
      `/cde/projects/${projectId}/analytics/authors`,
      { params: compactParams({ ...filtersToParams(filters), limit }) },
    )
    return data
  },

  async getDeadlines(
    projectId: string,
    filters: CdeFilters = {},
  ): Promise<CdeDeadlines> {
    const { data } = await apiClient.get<CdeDeadlines>(
      `/cde/projects/${projectId}/analytics/deadlines`,
      { params: filtersToParams(filters) },
    )
    return data
  },

  async getSyncLog(
    projectId: string,
    limit = 50,
  ): Promise<{ items: CdeSyncLogEntry[] }> {
    const { data } = await apiClient.get<{ items: CdeSyncLogEntry[] }>(
      `/cde/projects/${projectId}/sync/log`,
      { params: { limit } },
    )
    return data
  },

  async runSync(
    projectId: string,
    mode: "incremental" | "full" = "incremental",
  ): Promise<CdeSyncLogEntry> {
    const { data } = await apiClient.post<CdeSyncLogEntry>(
      `/cde/projects/${projectId}/sync`,
      undefined,
      { params: { mode } },
    )
    return data
  },

  async updateCategory(
    projectId: string,
    commentId: number,
    category: CdeCategory,
    version: number,
  ): Promise<CdeCategoryUpdateResult> {
    const { data } = await apiClient.patch<CdeCategoryUpdateResult>(
      `/cde/projects/${projectId}/comments/${commentId}/category`,
      { category, version },
    )
    return data
  },

  async getPlanOverview(
    projectId: string,
    query: CdePlanQuery = {},
  ): Promise<CdePlanOverview> {
    const { data } = await apiClient.get<CdePlanOverview>(
      `/cde/projects/${projectId}/plan/overview`,
      { params: planFiltersToParams(query) },
    )
    return data
  },

  async getPlanSheets(
    projectId: string,
    query: CdePlanQuery = {},
  ): Promise<CdePlanSheetsResult> {
    const { data } = await apiClient.get<CdePlanSheetsResult>(
      `/cde/projects/${projectId}/plan/sheets`,
      { params: planFiltersToParams(query) },
    )
    return data
  },

  async exportPlanSheets(
    projectId: string,
    query: CdePlanQuery = {},
  ): Promise<{ blob: Blob; filename: string | null }> {
    const resp = await apiClient.get(
      `/cde/projects/${projectId}/plan/export`,
      { params: planFiltersToParams(query), responseType: "blob" },
    )
    return {
      blob: resp.data as Blob,
      filename: (resp.headers["content-disposition"] as string | undefined) ?? null,
    }
  },

  async downloadPlanTemplate(
    projectId: string,
    kind: "kits" | "drawings",
  ): Promise<{ blob: Blob; filename: string | null }> {
    const resp = await apiClient.get(
      `/cde/projects/${projectId}/plan/template`,
      { params: { kind }, responseType: "blob" },
    )
    return {
      blob: resp.data as Blob,
      filename: (resp.headers["content-disposition"] as string | undefined) ?? null,
    }
  },

  async uploadPlanKits(
    projectId: string,
    files: File[],
    replace: boolean,
  ): Promise<CdePlanUploadResult> {
    const fd = new FormData()
    for (const file of files) fd.append("files", file)
    fd.append("replace", replace ? "true" : "false")
    const { data } = await apiClient.post<CdePlanUploadResult>(
      `/cde/projects/${projectId}/plan/upload/kits`,
      fd,
    )
    return data
  },

  async uploadPlanDrawings(
    projectId: string,
    files: File[],
    defaultKit = "",
  ): Promise<CdePlanUploadResult> {
    const fd = new FormData()
    for (const file of files) fd.append("files", file)
    if (defaultKit) fd.append("default_kit", defaultKit)
    const { data } = await apiClient.post<CdePlanUploadResult>(
      `/cde/projects/${projectId}/plan/upload/drawings`,
      fd,
    )
    return data
  },

  async updatePlanDueDates(
    projectId: string,
    changes: Record<string, string | null>,
  ): Promise<{ updated: number }> {
    const { data } = await apiClient.patch<{ updated: number }>(
      `/cde/projects/${projectId}/plan/due-dates`,
      { changes },
    )
    return data
  },

  async clearPlan(projectId: string): Promise<{ cleared: boolean }> {
    const { data } = await apiClient.delete<{ cleared: boolean }>(
      `/cde/projects/${projectId}/plan`,
    )
    return data
  },

  async getPlanUploadLog(
    projectId: string,
    limit = 30,
  ): Promise<{ items: CdePlanUploadLogEntry[] }> {
    const { data } = await apiClient.get<{ items: CdePlanUploadLogEntry[] }>(
      `/cde/projects/${projectId}/plan/upload-log`,
      { params: { limit } },
    )
    return data
  },

  async updatePlanStatuses(
    projectId: string,
    file: File,
  ): Promise<{ blob: Blob; filename: string | null }> {
    const fd = new FormData()
    fd.append("file", file)
    const resp = await apiClient.post(
      `/cde/projects/${projectId}/plan/update-statuses`,
      fd,
      { responseType: "blob" },
    )
    return {
      blob: resp.data as Blob,
      filename: (resp.headers["content-disposition"] as string | undefined) ?? null,
    }
  },

  // ---------- Экспорт отчётов (этап 8) ----------

  async exportComments(
    projectId: string,
    filters: CdeFilters,
    fmt: "xlsx" | "pdf" = "xlsx",
  ): Promise<{ blob: Blob; filename: string | null }> {
    const resp = await apiClient.get(
      `/cde/projects/${projectId}/export/comments`,
      {
        params: compactParams({ ...filtersToParams(filters), fmt }),
        responseType: "blob",
      },
    )
    return {
      blob: resp.data as Blob,
      filename: (resp.headers["content-disposition"] as string | undefined) ?? null,
    }
  },

  async exportSummary(
    projectId: string,
    filters: CdeFilters,
    kind: "discipline" | "complex" = "discipline",
    fmt: "xlsx" | "pdf" = "xlsx",
  ): Promise<{ blob: Blob; filename: string | null }> {
    const resp = await apiClient.get(
      `/cde/projects/${projectId}/export/summary`,
      {
        params: compactParams({ ...filtersToParams(filters), kind, fmt }),
        responseType: "blob",
      },
    )
    return {
      blob: resp.data as Blob,
      filename: (resp.headers["content-disposition"] as string | undefined) ?? null,
    }
  },

  async exportAnalytics(
    projectId: string,
    filters: CdeFilters,
    kind: "authors" | "dynamics" | "lagging" = "authors",
    fmt: "xlsx" | "pdf" = "xlsx",
  ): Promise<{ blob: Blob; filename: string | null }> {
    const resp = await apiClient.get(
      `/cde/projects/${projectId}/export/analytics`,
      {
        params: compactParams({ ...filtersToParams(filters), kind, fmt }),
        responseType: "blob",
      },
    )
    return {
      blob: resp.data as Blob,
      filename: (resp.headers["content-disposition"] as string | undefined) ?? null,
    }
  },

  async exportReport(
    projectId: string,
    kind: "discipline" | "all" = "all",
    discipline?: string,
  ): Promise<{ blob: Blob; filename: string | null }> {
    const resp = await apiClient.get(
      `/cde/projects/${projectId}/export/report`,
      {
        params: compactParams({ kind, discipline }),
        responseType: "blob",
      },
    )
    return {
      blob: resp.data as Blob,
      filename: (resp.headers["content-disposition"] as string | undefined) ?? null,
    }
  },
}
