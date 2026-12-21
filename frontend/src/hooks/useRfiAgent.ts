import {
  useMutation,
  useQuery,
  useQueryClient,
  type QueryClient,
} from "@tanstack/react-query"
import {
  RFI_ESCALATION_ENTITY_TYPE,
  rfiAgentApi,
  type RfiEscalationProposalStatus,
  type RfiProposalDecisionPayload,
} from "@/api/rfiAgentApi"

const AGENT_LOG_LIMIT = 20
const DECISION_JOURNAL_LIMIT = 50

export function useRfiAgentOverdue(projectId: string) {
  return useQuery({
    queryKey: ["rfi-agent-overdue", projectId],
    queryFn: () => rfiAgentApi.fetchOverdue(projectId),
    enabled: !!projectId,
  })
}

export function useRfiAgentLog(projectId: string) {
  return useQuery({
    queryKey: ["rfi-agent-log", projectId],
    queryFn: () => rfiAgentApi.fetchLog(projectId, AGENT_LOG_LIMIT),
    enabled: !!projectId,
  })
}

/** Предложения эскалации RFI (без фильтра — чтобы видеть и решённые). */
export function useRfiEscalationProposals(
  projectId: string,
  status?: RfiEscalationProposalStatus,
) {
  return useQuery({
    queryKey: ["rfi-escalation-proposals", projectId, status ?? "all"],
    queryFn: () => rfiAgentApi.fetchProposals(projectId, status),
    enabled: !!projectId,
  })
}

/** Журнал решений по предложениям эскалации RFI (кто/когда/основание/итог). */
export function useRfiEscalationJournal(projectId: string) {
  return useQuery({
    queryKey: [
      "decision-journal",
      projectId,
      RFI_ESCALATION_ENTITY_TYPE,
      DECISION_JOURNAL_LIMIT,
    ],
    queryFn: () =>
      rfiAgentApi.fetchDecisionJournal(projectId, {
        entity_type: RFI_ESCALATION_ENTITY_TYPE,
        limit: DECISION_JOURNAL_LIMIT,
      }),
    enabled: !!projectId,
  })
}

/**
 * После решения по эскалации: RFI-реестр, предложения (в т.ч. эфемерные RFI),
 * журнал решений и журнал агента могли измениться — обновляем всё, что
 * показывает последствия. Возвращаем промис, чтобы мутация считалась
 * незавершённой до обновления данных.
 */
function invalidateAfterEscalation(
  queryClient: QueryClient,
  projectId: string,
) {
  return Promise.all([
    queryClient.invalidateQueries({ queryKey: ["rfis", projectId] }),
    queryClient.invalidateQueries({ queryKey: ["rfi-proposals", projectId] }),
    queryClient.invalidateQueries({
      queryKey: ["rfi-escalation-proposals", projectId],
    }),
    queryClient.invalidateQueries({ queryKey: ["decision-journal", projectId] }),
    queryClient.invalidateQueries({ queryKey: ["rfi-agent-log", projectId] }),
    queryClient.invalidateQueries({
      queryKey: ["rfi-agent-overdue", projectId],
    }),
  ])
}

/**
 * Запуск анализа. Только предпросмотр/предложение: статусы RFI не меняются.
 * Обновляем предложения и журналы, чтобы показать созданное предложение.
 */
export function useRunRfiAgent(projectId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => rfiAgentApi.run(projectId),
    onSuccess: () =>
      Promise.all([
        queryClient.invalidateQueries({
          queryKey: ["rfi-escalation-proposals", projectId],
        }),
        queryClient.invalidateQueries({
          queryKey: ["decision-journal", projectId],
        }),
        queryClient.invalidateQueries({ queryKey: ["rfi-agent-log", projectId] }),
      ]),
  })
}

/** Подтверждение эскалации (ГИП/ADMIN): применяет rfi_state="escalated". */
export function useConfirmRfiEscalation(projectId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (payload: RfiProposalDecisionPayload) =>
      rfiAgentApi.confirmProposal(projectId, payload),
    onSuccess: () => invalidateAfterEscalation(queryClient, projectId),
  })
}

/** Отклонение предложения эскалации (ГИП/ADMIN): RFI не меняются, отказ сохраняется. */
export function useRejectRfiEscalation(projectId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (payload: RfiProposalDecisionPayload) =>
      rfiAgentApi.rejectProposal(projectId, payload),
    onSuccess: () => invalidateAfterEscalation(queryClient, projectId),
  })
}
