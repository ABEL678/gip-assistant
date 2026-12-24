import { useEffect, useState } from "react"
import { useParams, Link, useSearchParams } from "react-router-dom"
import { ArrowLeft, Plus, Scale } from "lucide-react"
import { useQuery } from "@tanstack/react-query"
import { projectsApi } from "@/api/projectsApi"
import { Button, buttonVariants } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { CardSkeleton } from "@/components/CardSkeleton"
import { ConfirmDialog } from "@/components/ConfirmDialog"
import { ProposalApprovalDialog } from "@/components/ProposalApprovalDialog"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { EmptyState } from "@/components/EmptyState"
import { RegistryError } from "@/components/RegistryError"
import { useToast } from "@/components/ToastHost"
import { useAuth } from "@/auth/AuthContext"
import {
  useDecisions,
  useDecisionProposals,
  useCreateDecision,
  useUpdateDecision,
  useDeleteDecision,
  useCreateDecisionFromProposal,
  useRejectDecisionProposal,
} from "@/hooks/useDecisions"
import { usePremises } from "@/hooks/usePremises"
import { useGoals } from "@/hooks/useGoals"
import { DecisionCard } from "@/components/DecisionCard"
import {
  DecisionForm,
  type DecisionFormField,
} from "@/components/DecisionForm"
import { DecisionProposalList } from "@/components/DecisionProposalList"
import { RejectProposalDialog } from "@/components/RejectProposalDialog"
import {
  type Decision,
  type DecisionCreate,
  type DecisionProposal,
  type DecisionProposalApprove,
  type DecisionUpdate,
} from "@/api/decisionApi"
import { API_ERROR_MESSAGES, toApiError } from "@/lib/apiError"
import { proposalScreenVisibility } from "@/lib/proposalPolicy"
import {
  formatActionFailure,
  proposalRuleLabel,
  type KeyValueLine,
} from "@/lib/managementActions"

const DECISION_FORM_FIELDS: DecisionFormField[] = [
  "formulation",
  "rationale",
  "context",
  "deadline",
  "state",
]

/** G-F04: подтверждение утверждения предложения решения (в т.ч. после «Править»). */
interface DecisionApprovalTarget {
  payload: DecisionProposalApprove
  label: string
  edited: boolean
  basis: KeyValueLine[]
}

export function DecisionsPage() {
  const { id: projectId } = useParams<{ id: string }>()
  const [searchParams] = useSearchParams()
  // G-F05: переход по ссылке ?decision=<id> — скролл к карточке решения.
  const focusedDecisionId = searchParams.get("decision")
  const toast = useToast()
  const { user } = useAuth()
  // G-F08/P2-05: видимость действий — по матрице backend для экрана решений.
  // OBSERVER и неизвестная роль не видят ни записи, ни действий с предложениями.
  const gates = proposalScreenVisibility("decisions", user?.role)
  const allowWrite = gates.createEntity

  const [showForm, setShowForm] = useState(false)
  const [editingId, setEditingId] = useState<string | null>(null)
  const [editingProposal, setEditingProposal] = useState<DecisionProposal | null>(
    null,
  )
  const [deleteTarget, setDeleteTarget] = useState<Decision | null>(null)
  const [formError, setFormError] = useState<string | null>(null)
  const [fieldErrors, setFieldErrors] = useState<
    Partial<Record<DecisionFormField, string>>
  >({})
  const [saving, setSaving] = useState(false)
  const [rejectTarget, setRejectTarget] = useState<{
    id: string
    label: string
  } | null>(null)
  const [approveTarget, setApproveTarget] =
    useState<DecisionApprovalTarget | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)

  const {
    data: decisions,
    isPending: decisionsPending,
    isError: decisionsError,
    error: decisionsErrorObj,
    refetch: refetchDecisions,
  } = useDecisions(projectId!)
  const {
    data: proposals,
    isPending: proposalsPending,
    isError: proposalsError,
    error: proposalsErrorObj,
    refetch: refetchProposals,
    isFetching: proposalsFetching,
  } = useDecisionProposals(projectId!)
  // Имена вводных и целей — доказательство предложения (ТЗ §5.6, §7.7).
  const { data: allPremises } = usePremises(projectId!)
  const { data: allGoals } = useGoals(projectId!)
  const { data: project } = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => projectsApi.getById(projectId!),
    enabled: !!projectId,
  })
  const createMutation = useCreateDecision(projectId!)
  const updateMutation = useUpdateDecision()
  const deleteMutation = useDeleteDecision(projectId!)
  const approveMutation = useCreateDecisionFromProposal(projectId!)
  const rejectMutation = useRejectDecisionProposal(projectId!)

  const rows = decisions ?? []
  const count = rows.length

  useEffect(() => {
    if (!focusedDecisionId || !decisions?.length) return
    const card = document.getElementById(`decision-${focusedDecisionId}`)
    card?.scrollIntoView({ behavior: "smooth", block: "center" })
  }, [focusedDecisionId, decisions])

  const premiseNameMap = new Map<string, string>()
  allPremises?.forEach((premise) => {
    premiseNameMap.set(premise.id, premise.name)
  })
  const goalNameMap = new Map<string, string>()
  allGoals?.forEach((goal) => {
    goalNameMap.set(goal.id, goal.formulation)
  })

  const buildDecisionApprovalBasis = (
    proposal: DecisionProposal | undefined,
    payload: DecisionProposalApprove,
  ): KeyValueLine[] => {
    const premiseIds = payload.premise_ids ?? proposal?.premise_ids ?? []
    const goalIds = payload.goal_ids ?? proposal?.goal_ids ?? []
    return [
      {
        label: "Правило",
        value: proposal ? proposalRuleLabel("decision", proposal.rule) : "—",
      },
      { label: "Формулировка", value: payload.formulation },
      { label: "Обоснование", value: payload.rationale || "не указано" },
      {
        label: "Вводные",
        value:
          premiseIds.length > 0
            ? premiseIds
                .map(
                  (pid) => premiseNameMap.get(pid) ?? "Вводная (нет в списке)",
                )
                .join(", ")
            : "нет данных",
      },
      {
        label: "Цели",
        value:
          goalIds.length > 0
            ? goalIds
                .map((gid) => goalNameMap.get(gid) ?? "Цель (нет в списке)")
                .join(", ")
            : "нет данных",
      },
    ]
  }

  const resetFormState = () => {
    setFormError(null)
    setFieldErrors({})
  }

  const openCreate = () => {
    setEditingId(null)
    setEditingProposal(null)
    resetFormState()
    setShowForm(true)
  }

  const openEditDecision = (decision: Decision) => {
    setEditingId(decision.id)
    setEditingProposal(null)
    resetFormState()
    setShowForm(true)
  }

  const openEditProposal = (proposal: DecisionProposal) => {
    setEditingProposal(proposal)
    setEditingId(null)
    resetFormState()
    setShowForm(true)
  }

  const closeForm = () => {
    setShowForm(false)
    setEditingId(null)
    setEditingProposal(null)
    resetFormState()
  }

  const errorMessage = (err: unknown): string => {
    const apiErr = toApiError(err)
    if (apiErr.detail) return apiErr.detail
    if (apiErr.status === 403) return API_ERROR_MESSAGES.forbidden
    if (apiErr.status === 404) return API_ERROR_MESSAGES.notFound
    return API_ERROR_MESSAGES.unknown
  }

  const applyFormError = (err: unknown, title: string) => {
    const apiErr = toApiError(err)

    if (apiErr.status === 422) {
      const next: Partial<Record<DecisionFormField, string>> = {}
      const unknown: string[] = []
      for (const issue of apiErr.fields) {
        if (DECISION_FORM_FIELDS.includes(issue.field as DecisionFormField)) {
          next[issue.field as DecisionFormField] =
            issue.message || "Проверьте значение поля"
        } else if (issue.message) {
          unknown.push(issue.message)
        }
      }
      setFieldErrors(next)
      const message = API_ERROR_MESSAGES.validation
      setFormError(
        unknown.length > 0 ? `${message}: ${unknown.join("; ")}` : message,
      )
      toast.error(title, message)
      return
    }

    const message = errorMessage(err)
    setFormError(message)
    toast.error(title, message)
  }

  const handleSubmit = async (data: DecisionCreate | DecisionUpdate) => {
    if (saving) return
    setSaving(true)
    setFormError(null)
    setFieldErrors({})

    try {
      if (editingProposal) {
        // «Править» у предложения: правки утверждаются как решение from-proposal.
        // G-F04: сначала ConfirmDialog с основанием и последствиями.
        const payload: DecisionProposalApprove = {
          formulation: data.formulation?.trim() || editingProposal.formulation,
          rationale: data.rationale ?? null,
          premise_ids: editingProposal.premise_ids,
          goal_ids: editingProposal.goal_ids,
          // След «утверждено из предложения» (G-B06).
          proposal_id: editingProposal.id,
        }
        const target: DecisionApprovalTarget = {
          payload,
          label: payload.formulation,
          edited: true,
          basis: buildDecisionApprovalBasis(editingProposal, payload),
        }
        closeForm()
        setActionError(null)
        setApproveTarget(target)
        return
      } else if (editingId) {
        const updated = await updateMutation.mutateAsync({
          decisionId: editingId,
          payload: data as DecisionUpdate,
        })
        // Хук инвалидирует карточку решения; реестр обновляем явно.
        void refetchDecisions()
        toast.success("Решение обновлено", `«${updated.formulation}»`)
      } else {
        const created = await createMutation.mutateAsync(data as DecisionCreate)
        toast.success("Решение создано", `«${created.formulation}»`)
      }
      closeForm()
    } catch (err) {
      if (editingProposal) {
        // 409 — предложение уже отклонено или основание отпало: список в кэше
        // устарел (например, предложение отклонено другим пользователем).
        void refetchProposals()
      }
      applyFormError(err, "Решение не сохранено")
    } finally {
      setSaving(false)
    }
  }

  // G-F04: мутация только из onConfirm диалога; отмена ничего не меняет.
  const confirmApprove = async () => {
    const target = approveTarget
    if (!target || approveMutation.isPending) return
    setActionError(null)
    try {
      const created = await approveMutation.mutateAsync(target.payload)
      toast.success(
        target.edited
          ? "Решение утверждено из предложения"
          : "Решение утверждено",
        `«${created.formulation}» добавлено в реестр`,
      )
      setApproveTarget(null)
    } catch (err) {
      const apiErr = toApiError(err)
      const failure = formatActionFailure(
        apiErr.status,
        apiErr.detail,
        "Предложение не утверждено — повторите попытку",
      )
      setApproveTarget(null)
      setActionError(failure.message)
      toast.error("Предложение не утверждено", failure.message)
      // 409 — предложение уже отклонено/основание отпало: список устарел.
      void refetchProposals()
    }
  }

  // Отклонение сохраняется на сервере (G-B06): после успеха список
  // предложений перечитывается, отклонённое приходит со status="rejected"
  // и следом (кто/когда/причина). Решение не создаётся.
  const handleReject = async (proposalId: string, reason: string | null) => {
    if (rejectMutation.isPending) return
    try {
      await rejectMutation.mutateAsync({ proposal_id: proposalId, reason })
      toast.success(
        "Предложение отклонено",
        "Решение не создано; отклонение сохранено на сервере и в журнале решений",
      )
      setRejectTarget(null)
    } catch (err) {
      toast.error("Предложение не отклонено", errorMessage(err))
      // 404 — предложение уже неактивно: список в кэше устарел.
      void refetchProposals()
    }
  }

  // Удаление — через Dialog с именем объекта (ТЗ §7.4, Спека §4.6).
  const confirmDelete = async () => {
    const target = deleteTarget
    if (!target || deleteMutation.isPending) return
    try {
      await deleteMutation.mutateAsync(target.id)
      toast.success("Решение удалено", `«${target.formulation}»`)
      if (editingId === target.id) closeForm()
    } catch (err) {
      toast.error("Решение не удалено", errorMessage(err))
    } finally {
      setDeleteTarget(null)
    }
  }

  const editingDecision = editingId
    ? rows.find((decision) => decision.id === editingId)
    : undefined

  const formInitialData: DecisionCreate | DecisionUpdate | undefined =
    editingProposal
      ? {
          formulation: editingProposal.formulation,
          rationale: editingProposal.rationale,
          premise_ids: editingProposal.premise_ids,
          goal_ids: editingProposal.goal_ids,
        }
      : editingDecision
        ? {
            formulation: editingDecision.formulation,
            rationale: editingDecision.rationale,
            context: editingDecision.context,
            deadline: editingDecision.deadline,
            state: editingDecision.state,
            premise_ids: editingDecision.premise_ids,
            goal_ids: editingDecision.goal_ids,
          }
        : undefined

  const dialogTitle = editingProposal
    ? "Править предложение"
    : editingId
      ? "Редактировать решение"
      : "Добавить решение"

  const dialogDescription = editingProposal
    ? "Поля подставлены из предложения системы. Сохранение утвердит предложение как решение; контекст, дедлайн и состояние можно задать после утверждения."
    : editingId
      ? "Измените поля решения и сохраните."
      : "Заполните поля решения. Обязательна формулировка."

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <Link
            to={`/projects/${projectId}`}
            aria-label="Назад к проекту"
            className={buttonVariants({ variant: "ghost", size: "icon" })}
          >
            <ArrowLeft aria-hidden="true" />
          </Link>
          <div className="flex items-baseline gap-2">
            <h1 className="text-display">
              Решения{project ? ` — ${project.name}` : ""}
            </h1>
            {!decisionsPending && !decisionsError ? (
              <span
                className="text-body tabular-nums text-muted-foreground"
                aria-label={`Всего решений: ${count}`}
              >
                {count}
              </span>
            ) : null}
          </div>
        </div>
        {allowWrite ? (
          <Button onClick={openCreate}>
            <Plus aria-hidden="true" /> Добавить решение
          </Button>
        ) : null}
      </div>

      <div className="space-y-6">
        {actionError ? (
          <Alert variant="destructive">
            <AlertDescription>{actionError}</AlertDescription>
          </Alert>
        ) : null}
        {/* Утверждённые решения — реестр карточками */}
        {decisionsPending ? (
          <CardSkeleton count={6} />
        ) : decisionsError ? (
          <RegistryError
            error={decisionsErrorObj}
            fallbackTitle="Не удалось загрузить решения"
            onRetry={() => {
              void refetchDecisions()
            }}
          />
        ) : count === 0 ? (
          <EmptyState
            icon={<Scale />}
            title="Решений пока нет"
            hint="Добавьте решение вручную или утвердите предложение системы в блоке ниже."
            action={
              allowWrite ? (
                <Button onClick={openCreate}>Добавить решение</Button>
              ) : undefined
            }
          />
        ) : (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
            {rows.map((decision) => (
              <DecisionCard
                key={decision.id}
                decision={decision}
                canWrite={allowWrite}
                onEdit={openEditDecision}
                onDelete={() => {
                  setDeleteTarget(decision)
                }}
                deleting={
                  deleteMutation.isPending &&
                  deleteMutation.variables === decision.id
                }
                goals={allGoals}
                highlighted={decision.id === focusedDecisionId}
              />
            ))}
          </div>
        )}

        {/* Предложено системой — отдельный блок, не смешивается с утверждёнными */}
        {proposalsError ? (
          <RegistryError
            error={proposalsErrorObj}
            fallbackTitle="Не удалось загрузить предложения системы"
            onRetry={() => {
              void refetchProposals()
            }}
          />
        ) : proposalsPending ? (
          <CardSkeleton count={2} />
        ) : (
          <DecisionProposalList
            proposals={proposals ?? []}
            premiseNames={premiseNameMap}
            goalNames={goalNameMap}
            dataSecurityLevel={
              project ? (project.data_security_level ?? null) : undefined
            }
            gates={gates}
            onApprove={(data) => {
              const proposal = proposals?.find(
                (p) => data.proposal_id != null && p.id === data.proposal_id,
              )
              setActionError(null)
              setApproveTarget({
                payload: data,
                label: data.formulation,
                edited: false,
                basis: buildDecisionApprovalBasis(proposal, data),
              })
            }}
            onReject={(proposalId) => {
              const proposal = proposals?.find((p) => p.id === proposalId)
              setRejectTarget({
                id: proposalId,
                label: proposal?.formulation ?? proposalId,
              })
            }}
            onEdit={openEditProposal}
            onRefresh={() => {
              void refetchProposals()
            }}
            approving={approveMutation.isPending}
            rejecting={rejectMutation.isPending}
            refreshing={proposalsFetching}
          />
        )}
      </div>

      <Dialog
        open={showForm}
        onOpenChange={(open) => {
          if (open) return
          if (saving) return
          closeForm()
        }}
      >
        <DialogContent className="max-h-[85vh] overflow-y-auto sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>{dialogTitle}</DialogTitle>
            <DialogDescription>{dialogDescription}</DialogDescription>
          </DialogHeader>
          <DecisionForm
            projectId={projectId!}
            initialData={formInitialData}
            proposalMode={editingProposal !== null}
            onSubmit={handleSubmit}
            onCancel={closeForm}
            submitLabel={editingProposal ? "Утвердить решение" : "Сохранить"}
            submitting={saving}
            serverError={formError}
            fieldErrors={fieldErrors}
          />
        </DialogContent>
      </Dialog>

      <RejectProposalDialog
        open={rejectTarget !== null}
        title={
          rejectTarget
            ? `Отклонить предложение решения „${rejectTarget.label}“?`
            : "Отклонить предложение решения?"
        }
        description="Решение не будет создано. Отклонение сохраняется на сервере: предложение вернётся с пометкой «отклонено», а утвердить его после отклонения будет нельзя."
        pending={rejectMutation.isPending}
        onConfirm={(reason) => {
          if (rejectTarget) void handleReject(rejectTarget.id, reason)
        }}
        onCancel={() => {
          if (!rejectMutation.isPending) setRejectTarget(null)
        }}
      />

      <ConfirmDialog
        open={deleteTarget !== null}
        title={
          deleteTarget
            ? `Удалить решение „${deleteTarget.formulation}“?`
            : "Удалить решение?"
        }
        description="Решение и его связи исчезнут из реестра; вернуть их будет нельзя."
        pending={deleteMutation.isPending}
        onConfirm={() => {
          void confirmDelete()
        }}
        onCancel={() => {
          if (!deleteMutation.isPending) setDeleteTarget(null)
        }}
      />

      <ProposalApprovalDialog
        kind="decision"
        label={approveTarget?.label ?? ""}
        edited={approveTarget?.edited ?? false}
        basis={approveTarget?.basis}
        open={approveTarget !== null}
        pending={approveMutation.isPending}
        onConfirm={() => {
          void confirmApprove()
        }}
        onCancel={() => {
          if (!approveMutation.isPending) setApproveTarget(null)
        }}
      />
    </div>
  )
}
