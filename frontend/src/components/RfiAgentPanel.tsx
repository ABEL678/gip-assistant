import { useState, type ReactNode } from "react"
import {
  Bot,
  CircleCheck,
  CircleDashed,
  CircleX,
  Loader2,
  MessageSquare,
  Play,
  Send,
  TriangleAlert,
} from "lucide-react"
import { Button } from "@/components/ui/button"
import { Textarea } from "@/components/ui/textarea"
import { ConfirmDialog } from "@/components/ConfirmDialog"
import { ErrorState } from "@/components/ErrorState"
import { StatusBadge } from "@/components/StatusBadge"
import { useToast } from "@/components/ToastHost"
import { AgentLogRow, DecisionJournalRow } from "@/components/RfiAgentJournal"
import {
  ActiveEscalationProposals,
  DecidedEscalationProposals,
  DecisionResultCard,
  EscalationItems,
  EscalationPreviewCard,
  RowsSkeleton,
} from "@/components/RfiEscalationProposals"
import {
  RFI_AGENT_ALLOWED_ACTIONS,
  RFI_AGENT_DECISION_RULE,
  type RfiAgentRunResult,
  type RfiEscalationProposal,
  type RfiOverdueProjection,
} from "@/api/rfiAgentApi"
import { RFI_STATE_LABELS, formatIsoDate, type RfiState } from "@/api/rfiApi"
import {
  useConfirmRfiEscalation,
  useRejectRfiEscalation,
  useRfiAgentLog,
  useRfiAgentOverdue,
  useRfiEscalationJournal,
  useRfiEscalationProposals,
  useRunRfiAgent,
} from "@/hooks/useRfiAgent"
import { toApiError } from "@/lib/apiError"
import { RFI_STATE_TONE } from "@/lib/statusTones"

const MAX_REASON_LENGTH = 2000

interface RfiAgentPanelProps {
  projectId: string
  /** Ролевой гейт запуска анализа: не OBSERVER (ТЗ §6.6, §8.6). */
  canRun?: boolean
  /** Подтверждение/отклонение эскалации: только ГИП или ADMIN (D-04). */
  canDecide?: boolean
}

const RFI_STATE_ICONS: Record<RfiState, ReactNode> = {
  open: <CircleDashed />,
  sent: <Send />,
  answered: <MessageSquare />,
  registered: <CircleCheck />,
  closed: <CircleX />,
  escalated: <TriangleAlert />,
}

function errorDetail(error: unknown): string | undefined {
  const apiErr = toApiError(error)
  return (
    [apiErr.status ? `Код ${apiErr.status}` : null, apiErr.detail]
      .filter(Boolean)
      .join(": ") || undefined
  )
}

function errorMessage(error: unknown): string {
  const apiErr = toApiError(error)
  return apiErr.detail ?? "Повторите попытку позже"
}

function proposalFromPreview(
  preview: RfiAgentRunResult,
): RfiEscalationProposal | null {
  if (preview.status !== "proposed" || !preview.proposal_id) return null
  return {
    id: preview.proposal_id,
    project_id: preview.project_id,
    status: "proposed",
    items: preview.items,
    created_by: null,
    created_at: null,
    updated_at: null,
    decided_by: null,
    decided_at: null,
    reason: null,
    outcome: null,
  }
}

function OverdueRow({ rfi }: { rfi: RfiOverdueProjection }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-line px-3 py-2">
      <span className="text-sm font-medium">{rfi.title}</span>
      <span className="flex flex-wrap items-center gap-2 text-caption text-muted-foreground">
        <span className="inline-flex items-center gap-1 font-medium text-status-attention-on">
          <TriangleAlert
            aria-hidden="true"
            className="size-3.5 text-status-attention"
          />
          Срок: {formatIsoDate(rfi.rfi_due_date)} — просрочен
        </span>
        {rfi.rfi_state ? (
          <StatusBadge
            tone={RFI_STATE_TONE[rfi.rfi_state] ?? "wait"}
            icon={RFI_STATE_ICONS[rfi.rfi_state] ?? <CircleDashed />}
            label={RFI_STATE_LABELS[rfi.rfi_state] ?? rfi.rfi_state}
          />
        ) : null}
      </span>
    </div>
  )
}

function ReasonField({
  id,
  value,
  onChange,
  disabled,
  label,
}: {
  id: string
  value: string
  onChange: (next: string) => void
  disabled: boolean
  label: string
}) {
  return (
    <div className="space-y-1.5">
      <label htmlFor={id} className="text-caption font-medium text-foreground">
        {label}
      </label>
      <Textarea
        id={id}
        value={value}
        onChange={(event) => {
          onChange(event.target.value)
        }}
        maxLength={MAX_REASON_LENGTH}
        rows={2}
        disabled={disabled}
        placeholder="Необязательно: основание решения"
        aria-describedby={`${id}-hint`}
      />
      <p id={`${id}-hint`} className="text-caption text-muted-foreground">
        До {MAX_REASON_LENGTH} символов. Причина, роль и автор попадут в журнал
        решений.
      </p>
    </div>
  )
}

export function RfiAgentPanel({
  projectId,
  canRun = true,
  canDecide = false,
}: RfiAgentPanelProps) {
  const {
    data: overdue,
    isPending: overduePending,
    isError: overdueError,
    error: overdueErrorObj,
    refetch: refetchOverdue,
  } = useRfiAgentOverdue(projectId)
  const {
    data: logEntries,
    isPending: logPending,
    isError: logError,
    error: logErrorObj,
    refetch: refetchLog,
  } = useRfiAgentLog(projectId)
  const {
    data: proposals,
    isPending: proposalsPending,
    isError: proposalsError,
    error: proposalsErrorObj,
    refetch: refetchProposals,
    isFetching: proposalsFetching,
  } = useRfiEscalationProposals(projectId)
  const {
    data: journalEntries,
    isPending: journalPending,
    isError: journalError,
    error: journalErrorObj,
    refetch: refetchJournal,
  } = useRfiEscalationJournal(projectId)

  const runMutation = useRunRfiAgent(projectId)
  const confirmMutation = useConfirmRfiEscalation(projectId)
  const rejectMutation = useRejectRfiEscalation(projectId)
  const toast = useToast()

  const [preview, setPreview] = useState<RfiAgentRunResult | null>(null)
  const [decisionResult, setDecisionResult] =
    useState<RfiEscalationProposal | null>(null)
  const [confirmTarget, setConfirmTarget] =
    useState<RfiEscalationProposal | null>(null)
  const [rejectTarget, setRejectTarget] =
    useState<RfiEscalationProposal | null>(null)
  const [confirmReason, setConfirmReason] = useState("")
  const [rejectReason, setRejectReason] = useState("")
  const [actionError, setActionError] = useState<{
    message: string
    conflict: boolean
  } | null>(null)

  const allowed = Object.values(RFI_AGENT_ALLOWED_ACTIONS)
  const previewProposal = preview ? proposalFromPreview(preview) : null
  const activeProposals = (proposals ?? []).filter(
    (proposal) => proposal.status === "proposed",
  )
  const decidedProposals = (proposals ?? []).filter(
    (proposal) => proposal.status !== "proposed",
  )
  // Предпросмотр последнего запуска уже показывает своё предложение с
  // кнопками — в общем списке активных не дублируем его.
  const listedActive = activeProposals.filter(
    (proposal) => proposal.id !== previewProposal?.id,
  )
  const anyPending =
    confirmMutation.isPending ||
    rejectMutation.isPending ||
    runMutation.isPending

  const refreshAfterConflict = () => {
    void refetchProposals()
    void refetchJournal()
    void refetchOverdue()
    void refetchLog()
  }

  const handleRun = async () => {
    if (anyPending) return
    setActionError(null)
    setDecisionResult(null)
    try {
      const result = await runMutation.mutateAsync()
      setPreview(result)
      if (result.status === "empty") {
        toast.success(
          "Анализ выполнен",
          `Проверено просроченных: ${result.checked}. Эскалировать нечего — предложение не сформировано, статусы RFI не изменены.`,
        )
      } else {
        toast.success(
          "Предпросмотр эскалации сформирован",
          `Проверено просроченных: ${result.checked}, предложено к эскалации: ${result.items.length}. Статусы RFI не изменены — нужно подтверждение уполномоченного пользователя.`,
        )
      }
    } catch (err) {
      toast.error("Не удалось запустить анализ", errorMessage(err))
    }
  }

  const openConfirm = (proposal: RfiEscalationProposal) => {
    if (!canDecide || anyPending) return
    setConfirmReason("")
    setConfirmTarget(proposal)
  }

  const openReject = (proposal: RfiEscalationProposal) => {
    if (!canDecide || anyPending) return
    setRejectReason("")
    setRejectTarget(proposal)
  }

  const handleConfirm = async () => {
    const target = confirmTarget
    if (!target || confirmMutation.isPending) return
    setActionError(null)
    const reason = confirmReason.trim()
    try {
      const result = await confirmMutation.mutateAsync({
        proposal_id: target.id,
        reason: reason ? reason : null,
      })
      const count = result.outcome?.escalated_count ?? 0
      toast.success(
        "Эскалация подтверждена",
        `RFI эскалировано: ${count}. Эскалация применена, запись добавлена в журнал.`,
      )
      setDecisionResult(result)
      setPreview(null)
      setConfirmTarget(null)
      setConfirmReason("")
    } catch (err) {
      const apiErr = toApiError(err)
      const message = errorMessage(err)
      const conflict = apiErr.status === 409
      setConfirmTarget(null)
      setConfirmReason("")
      setActionError({ message, conflict })
      if (conflict) setPreview(null)
      toast.error("Эскалация не подтверждена", message)
      if (conflict) refreshAfterConflict()
    }
  }

  const handleReject = async () => {
    const target = rejectTarget
    if (!target || rejectMutation.isPending) return
    setActionError(null)
    const reason = rejectReason.trim()
    try {
      const result = await rejectMutation.mutateAsync({
        proposal_id: target.id,
        reason: reason ? reason : null,
      })
      toast.success(
        "Предложение отклонено",
        "Статусы RFI не изменены; отказ и причина сохранены на сервере в журнале решений.",
      )
      setDecisionResult(result)
      setPreview(null)
      setRejectTarget(null)
      setRejectReason("")
    } catch (err) {
      const apiErr = toApiError(err)
      const message = errorMessage(err)
      const conflict = apiErr.status === 409
      setRejectTarget(null)
      setRejectReason("")
      setActionError({ message, conflict })
      if (conflict) setPreview(null)
      toast.error("Предложение не отклонено", message)
      if (conflict) refreshAfterConflict()
    }
  }

  return (
    <section
      aria-label="Агент RFI"
      className="space-y-4 rounded-lg border border-line bg-card p-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="flex items-center gap-2 text-heading">
            <Bot aria-hidden="true" className="size-5" /> Агент RFI
          </h2>
          <p className="text-caption text-muted-foreground">
            Что делает агент: {allowed.join(", ")}. Решение:{" "}
            {RFI_AGENT_DECISION_RULE}. Запуск статусы RFI не меняет.
            {canRun
              ? " Запуск — только вручную (планировщика нет)."
              : " Запуск доступен ГИП, руководителю группы, руководителю организации и администратору."}
          </p>
        </div>
        {canRun ? (
          <Button
            onClick={() => {
              void handleRun()
            }}
            disabled={anyPending || !projectId}
          >
            {runMutation.isPending ? (
              <Loader2 aria-hidden="true" className="animate-spin" />
            ) : (
              <Play aria-hidden="true" />
            )}
            {runMutation.isPending ? "Анализ…" : "Запустить агент"}
          </Button>
        ) : null}
      </div>

      {actionError ? (
        <div
          role="alert"
          className="space-y-2 rounded-md border border-status-attention bg-status-attention-subtle px-3 py-2 text-sm text-status-attention-on"
        >
          <p className="flex items-start gap-1.5">
            <TriangleAlert
              aria-hidden="true"
              className="mt-0.5 size-4 shrink-0"
            />
            <span>
              {actionError.conflict
                ? `Конфликт состояния: ${actionError.message}`
                : actionError.message}
            </span>
          </p>
          <div className="flex flex-wrap gap-2">
            {canRun ? (
              <Button
                variant="outline"
                size="sm"
                disabled={runMutation.isPending}
                onClick={() => {
                  void handleRun()
                }}
              >
                <Play aria-hidden="true" />
                {runMutation.isPending
                  ? "Анализ…"
                  : "Запустить анализ заново"}
              </Button>
            ) : null}
            <Button
              variant="outline"
              size="sm"
              disabled={proposalsFetching}
              onClick={() => {
                setActionError(null)
                refreshAfterConflict()
              }}
            >
              Обновить список
            </Button>
          </div>
        </div>
      ) : null}

      {preview ? (
        <EscalationPreviewCard
          preview={preview}
          proposal={previewProposal}
          canDecide={canDecide}
          anyPending={anyPending}
          confirming={confirmMutation.isPending}
          rejecting={rejectMutation.isPending}
          onConfirm={openConfirm}
          onReject={openReject}
        />
      ) : null}

      {decisionResult ? (
        <DecisionResultCard
          result={decisionResult}
          onDismiss={() => {
            setDecisionResult(null)
          }}
        />
      ) : null}

      <ActiveEscalationProposals
        proposals={listedActive}
        isPending={proposalsPending}
        isError={proposalsError}
        errorDetail={errorDetail(proposalsErrorObj)}
        onRetry={() => {
          void refetchProposals()
        }}
        canDecide={canDecide}
        anyPending={anyPending}
        confirmingId={confirmMutation.isPending ? (confirmTarget?.id ?? null) : null}
        rejectingId={rejectMutation.isPending ? (rejectTarget?.id ?? null) : null}
        onConfirm={openConfirm}
        onReject={openReject}
      />

      <DecidedEscalationProposals proposals={decidedProposals} />

      <div className="space-y-2">
        <h3 className="text-sm font-semibold">
          Просроченные RFI{" "}
          <span className="text-muted-foreground">
            ({overdue?.length ?? 0})
          </span>
        </h3>
        {overduePending ? (
          <RowsSkeleton />
        ) : overdueError ? (
          <ErrorState
            message="Не удалось загрузить просроченные RFI"
            detail={errorDetail(overdueErrorObj)}
            onRetry={() => {
              void refetchOverdue()
            }}
          />
        ) : !overdue || overdue.length === 0 ? (
          <p className="text-sm text-muted-foreground">Просрочки нет</p>
        ) : (
          <div className="space-y-2">
            {overdue.map((rfi) => (
              <OverdueRow key={rfi.id} rfi={rfi} />
            ))}
          </div>
        )}
      </div>

      <div className="space-y-2">
        <h3 className="text-sm font-semibold">Журнал агента</h3>
        {logPending ? (
          <RowsSkeleton />
        ) : logError ? (
          <ErrorState
            message="Не удалось загрузить журнал агента"
            detail={errorDetail(logErrorObj)}
            onRetry={() => {
              void refetchLog()
            }}
          />
        ) : !logEntries || logEntries.length === 0 ? (
          <p className="text-sm text-muted-foreground">Записей нет</p>
        ) : (
          <div className="space-y-2">
            {logEntries.map((entry) => (
              <AgentLogRow key={entry.id} entry={entry} />
            ))}
          </div>
        )}
      </div>

      <div className="space-y-2">
        <h3 className="text-sm font-semibold">Журнал решений по эскалации</h3>
        <p className="text-caption text-muted-foreground">
          Серверный журнал: действие, предложение/RFI, основание, результат, кто
          (роль и идентификатор пользователя) и когда подтвердил или отклонил.
        </p>
        {journalPending ? (
          <RowsSkeleton rows={2} />
        ) : journalError ? (
          <ErrorState
            message="Не удалось загрузить журнал решений"
            detail={errorDetail(journalErrorObj)}
            onRetry={() => {
              void refetchJournal()
            }}
          />
        ) : !journalEntries || journalEntries.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            Решений по эскалации пока нет
          </p>
        ) : (
          <div className="space-y-2">
            {journalEntries.map((entry) => (
              <DecisionJournalRow key={entry.id} entry={entry} />
            ))}
          </div>
        )}
      </div>

      {/* Диалог подтверждения: перечень RFI + последствия + необратимость */}
      <ConfirmDialog
        open={confirmTarget !== null}
        title={
          confirmTarget
            ? `Подтвердить эскалацию RFI (${confirmTarget.items.length})?`
            : "Подтвердить эскалацию RFI?"
        }
        description="После подтверждения перечисленные RFI будут переведены в состояние «Эскалирован». Действие необратимо: откат через интерфейс не предусмотрен. Без подтверждения статусы RFI не меняются."
        confirmLabel={
          confirmMutation.isPending ? "Подтверждаю…" : "Подтвердить эскалацию"
        }
        cancelLabel="Отмена"
        pending={confirmMutation.isPending}
        onConfirm={() => {
          void handleConfirm()
        }}
        onCancel={() => {
          if (confirmMutation.isPending) return
          setConfirmTarget(null)
          setConfirmReason("")
        }}
      >
        {confirmTarget ? (
          <div className="max-h-[45vh] space-y-3 overflow-y-auto pr-1">
            <p className="flex items-start gap-1.5 rounded-md border border-status-attention bg-status-attention-subtle px-3 py-2 text-caption text-status-attention-on">
              <TriangleAlert
                aria-hidden="true"
                className="mt-0.5 size-4 shrink-0"
              />
              <span>
                Будут эскалированы все пункты списка. Если хотя бы один RFI уже
                не требует эскалации, подтверждение будет отклонено целиком
                (конфликт 409), статусы не изменятся.
              </span>
            </p>
            <EscalationItems items={confirmTarget.items} />
            <ReasonField
              id="confirm-escalation-reason"
              value={confirmReason}
              onChange={setConfirmReason}
              disabled={confirmMutation.isPending}
              label="Основание подтверждения (необязательно)"
            />
          </div>
        ) : null}
      </ConfirmDialog>

      {/* Диалог отклонения: отказ сохраняется, RFI не меняются */}
      <ConfirmDialog
        open={rejectTarget !== null}
        title="Отклонить предложение эскалации?"
        description="Статусы RFI не изменятся. Отказ будет сохранён на сервере в журнале решений; подтвердить это же предложение позже будет нельзя — потребуется новый запуск анализа."
        confirmLabel={
          rejectMutation.isPending ? "Отклоняю…" : "Отклонить предложение"
        }
        cancelLabel="Отмена"
        pending={rejectMutation.isPending}
        onConfirm={() => {
          void handleReject()
        }}
        onCancel={() => {
          if (rejectMutation.isPending) return
          setRejectTarget(null)
          setRejectReason("")
        }}
      >
        <ReasonField
          id="reject-escalation-reason"
          value={rejectReason}
          onChange={setRejectReason}
          disabled={rejectMutation.isPending}
          label="Причина отклонения (необязательно)"
        />
      </ConfirmDialog>
    </section>
  )
}
