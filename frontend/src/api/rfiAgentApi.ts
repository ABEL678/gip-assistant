import { apiClient } from "./client"
import { type RfiState } from "./rfiApi"

// ====== Типы (проекция агента, DOMAIN.md §9.2.1) ======

export interface RfiOverdueProjection {
  id: string
  project_id: string
  title: string
  rfi_due_date: string
  rfi_state: RfiState | null
}

export interface RfiAgentEscalated {
  id: string
  title: string
  rfi_state: RfiState | null
}

export interface RfiAgentRunResult {
  project_id: string
  agent_name: string
  checked: number
  escalated: RfiAgentEscalated[]
  failed: string[]
  log_id: string | null
}

export interface AgentLogEntry {
  id: string
  agent_name: string
  actor_user_id: string | null
  project_id: string | null
  action: string
  entity_type: string | null
  entity_id: string | null
  result: string
  error: string | null
  evidence: Record<string, unknown> | null
  created_at: string
}

// ====== Подписи (словарь комплекса) ======

export const AGENT_NAME_LABELS: Record<string, string> = {
  rfi_agent: "Агент RFI",
}

export const AGENT_ACTION_LABELS: Record<string, string> = {
  run: "Запуск агента",
  list_overdue: "Проверка просрочки",
  escalate_rfi: "Эскалация RFI",
}

export const AGENT_RESULT_LABELS: Record<string, string> = {
  success: "Успешно",
  partial: "Частично",
  failed: "Ошибка",
  skipped: "Нечего делать",
}

// Разрешённые действия агента — границы автономии (RfiAgentService.ALLOWED_ACTIONS).
export const RFI_AGENT_ALLOWED_ACTIONS: Record<string, string> = {
  list_overdue: "поиск просроченных RFI",
  escalate_rfi: "эскалация RFI (единственная мутация)",
}

/** ISO-datetime → локальные дата и время `DD.MM.YYYY, HH:MM`. */
export function formatLogTimestamp(value: string | null): string {
  if (!value) return "—"
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) return value
  return parsed.toLocaleString("ru-RU", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  })
}

// ====== API-клиент ======

export const rfiAgentApi = {
  async fetchOverdue(projectId: string): Promise<RfiOverdueProjection[]> {
    const { data } = await apiClient.get<RfiOverdueProjection[]>(
      "/agents/rfi/overdue",
      { params: { project_id: projectId } },
    )
    return data
  },

  async fetchLog(
    projectId: string,
    limit = 20,
  ): Promise<AgentLogEntry[]> {
    const { data } = await apiClient.get<AgentLogEntry[]>(
      "/agents/rfi/log",
      { params: { project_id: projectId, limit } },
    )
    return data
  },

  async run(projectId: string): Promise<RfiAgentRunResult> {
    const { data } = await apiClient.post<RfiAgentRunResult>(
      "/agents/rfi/run",
      null,
      { params: { project_id: projectId } },
    )
    return data
  },
}
