import { useState } from "react"
import { useParams, Link } from "react-router-dom"
import { ArrowLeft, MessageSquare, Plus } from "lucide-react"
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
import { EmptyState } from "@/components/EmptyState"
import { ErrorState } from "@/components/ErrorState"
import { useToast } from "@/components/ToastHost"
import {
  useRfis,
  useRfiProposals,
  useCreateRfi,
  useUpdateRfi,
  useDeleteRfi,
  useEscalateRfi,
  useCreateRfiFromProposal,
} from "@/hooks/useRfis"
import { useDecisions } from "@/hooks/useDecisions"
import { useGoals } from "@/hooks/useGoals"
import { usePremises } from "@/hooks/usePremises"
import { RfiCard } from "@/components/RfiCard"
import { RfiForm, type RfiFormField } from "@/components/RfiForm"
import { RfiProposalList } from "@/components/RfiProposalList"
import { RfiAgentPanel } from "@/components/RfiAgentPanel"
import {
  type Rfi,
  type RfiProposal,
  type RfiProposalApprove,
  type RfiUpdate,
  proposalKey,
} from "@/api/rfiApi"
import { API_ERROR_MESSAGES, toApiError } from "@/lib/apiError"

const RFI_FORM_FIELDS: RfiFormField[] = [
  "title",
  "rfi_cause_decision_id",
  "rfi_cause_goal_id",
  "rfi_due_date",
  "rfi_state",
]

export function RfiPage() {
  const { id: projectId } = useParams<{ id: string }>()
  const toast = useToast()

  const [showForm, setShowForm] = useState(false)
  const [editingId, setEditingId] = useState<string | null>(null)
  const [editingProposal, setEditingProposal] = useState<RfiProposal | null>(null)
  const [formError, setFormError] = useState<string | null>(null)
  const [fieldErrors, setFieldErrors] = useState<
    Partial<Record<RfiFormField, string>>
  >({})
  const [saving, setSaving] = useState(false)
  const [handledProposals, setHandledProposals] = useState<Set<string>>(new Set())
  const [rejectedKeys, setRejectedKeys] = useState<string[]>([])

  const {
    data: rfis,
    isPending: rfisPending,
    isError: rfisError,
    error: rfisErrorObj,
    refetch: refetchRfis,
  } = useRfis(projectId!)
  const {
    data: proposals,
    isPending: proposalsPending,
    isError: proposalsError,
    error: proposalsErrorObj,
    refetch: refetchProposals,
    isFetching: proposalsFetching,
  } = useRfiProposals(projectId!)
  const { data: decisions } = useDecisions(projectId!)
  const { data: goals } = useGoals(projectId!)
  const { data: premises } = usePremises(projectId!)
  const { data: project } = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => projectsApi.getById(projectId!),
    enabled: !!projectId,
  })

  const createMutation = useCreateRfi(projectId!)
  const updateMutation = useUpdateRfi(projectId!)
  const deleteMutation = useDeleteRfi(projectId!)
  const escalateMutation = useEscalateRfi(projectId!)
  const createFromProposalMutation = useCreateRfiFromProposal(projectId!)

  const rows = rfis ?? []
  const count = rows.length

  const decisionLabels = new Map((decisions ?? []).map((d) => [d.id, d.formulation]))
  const goalLabels = new Map((goals ?? []).map((g) => [g.id, g.formulation]))
  const premiseNames = new Map((premises ?? []).map((p) => [p.id, p.name]))

  const getCauseLabel = (rfi: Rfi): string | null => {
    if (rfi.rfi_cause_decision_id) {
      return decisionLabels.get(rfi.rfi_cause_decision_id) ?? null
    }
    if (rfi.rfi_cause_goal_id) {
      return goalLabels.get(rfi.rfi_cause_goal_id) ?? null
    }
    return null
  }

  const getCauseHref = (rfi: Rfi): string | null => {
    if (rfi.rfi_cause_goal_id) {
      return `/projects/${projectId}/goals?goal=${rfi.rfi_cause_goal_id}`
    }
    if (rfi.rfi_cause_decision_id) {
      return `/projects/${projectId}/decisions`
    }
    return null
  }

  const getPremiseLabels = (rfi: Rfi): string[] =>
    rfi.premise_ids.map((premiseId) => premiseNames.get(premiseId) ?? "—")

  const causeOptions = {
    decisions: (decisions ?? []).map((d) => ({ id: d.id, label: d.formulation })),
    goals: (goals ?? []).map((g) => ({ id: g.id, label: g.formulation })),
  }

  const visibleProposals = (proposals ?? []).filter(
    (proposal) => !handledProposals.has(proposalKey(proposal)),
  )

  const approving =
    createFromProposalMutation.isPending ||
    escalateMutation.isPending ||
    saving

  const editingRfi = editingId
    ? (rfis?.find((rfi) => rfi.id === editingId) ?? null)
    : null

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

  const openEditRfi = (rfi: Rfi) => {
    setEditingId(rfi.id)
    setEditingProposal(null)
    resetFormState()
    setShowForm(true)
  }

  const openEditProposal = (proposal: RfiProposal) => {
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
      const next: Partial<Record<RfiFormField, string>> = {}
      const unknown: string[] = []
      for (const issue of apiErr.fields) {
        if (RFI_FORM_FIELDS.includes(issue.field as RfiFormField)) {
          next[issue.field as RfiFormField] =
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

  const handleSubmit = async (payload: RfiUpdate) => {
    if (saving) return
    setSaving(true)
    setFormError(null)
    setFieldErrors({})

    try {
      if (editingProposal) {
        // «Править» у предложения: правки утверждаются как RFI from-proposal.
        const proposal = editingProposal
        const dueDate = payload.rfi_due_date ?? proposal.rfi_due_date
        const hasDecision = Boolean(payload.rfi_cause_decision_id)
        const hasGoal = Boolean(payload.rfi_cause_goal_id)
        if (!dueDate || hasDecision === hasGoal) {
          setFormError("Укажите ровно одну причину (решение или цель) и срок RFI")
          return
        }
        const approvePayload: RfiProposalApprove = {
          formulation: payload.title?.trim() || proposal.formulation,
          rationale: proposal.rationale,
          rfi_cause_decision_id: hasDecision
            ? payload.rfi_cause_decision_id
            : null,
          rfi_cause_goal_id: hasGoal ? payload.rfi_cause_goal_id : null,
          rfi_due_date: dueDate,
          rfi_state: payload.rfi_state ?? "open",
        }
        const created = await createFromProposalMutation.mutateAsync(approvePayload)
        toast.success(
          "RFI утверждён из предложения",
          `«${created.title}» добавлен в реестр`,
        )
        setHandledProposals((prev) =>
          new Set(prev).add(proposalKey(proposal)),
        )
      } else if (editingId) {
        const updated = await updateMutation.mutateAsync({
          rfiId: editingId,
          payload,
        })
        toast.success("RFI обновлён", `«${updated.title}»`)
      } else {
        const { title, ...rest } = payload
        if (!title) return
        const created = await createMutation.mutateAsync({ title, ...rest })
        toast.success("RFI создан", `«${created.title}»`)
      }
      closeForm()
    } catch (err) {
      if (editingProposal) {
        // 409 = основание отпало либо по причине уже есть открытый RFI:
        // сервер RFI не создал, а список предложений в кэше уже неактуален.
        void refetchProposals()
        applyFormError(err, "Предложение не утверждено")
      } else {
        applyFormError(err, "RFI не сохранён")
      }
    } finally {
      setSaving(false)
    }
  }

  const handleDelete = async (rfiId: string) => {
    if (deleteMutation.isPending) return
    if (!window.confirm("Удалить этот RFI?")) return
    try {
      await deleteMutation.mutateAsync(rfiId)
      toast.success("RFI удалён")
      if (editingId === rfiId) closeForm()
    } catch (err) {
      toast.error("RFI не удалён", errorMessage(err))
    }
  }

  const handleCreateFromProposal = async (proposal: RfiProposal) => {
    if (createFromProposalMutation.isPending) return
    // Причина ровно одна: решение или цель («когда данных нет» — цель)
    const hasDecision = Boolean(proposal.reason_decision_id)
    const hasGoal = Boolean(proposal.reason_goal_id)
    if (hasDecision === hasGoal || !proposal.rfi_due_date) return
    const payload: RfiProposalApprove = {
      formulation: proposal.formulation,
      rationale: proposal.rationale,
      rfi_cause_decision_id: proposal.reason_decision_id,
      rfi_cause_goal_id: proposal.reason_goal_id,
      rfi_due_date: proposal.rfi_due_date,
      rfi_state: "open",
    }
    try {
      const created = await createFromProposalMutation.mutateAsync(payload)
      toast.success(
        "RFI утверждён",
        `«${created.title}» добавлен в реестр`,
      )
      setHandledProposals((prev) =>
        new Set(prev).add(proposalKey(proposal)),
      )
    } catch (err) {
      toast.error("Предложение не утверждено", errorMessage(err))
      void refetchProposals()
    }
  }

  const handleEscalate = async (proposal: RfiProposal) => {
    if (escalateMutation.isPending) return
    if (!proposal.existing_rfi_id) return
    try {
      await escalateMutation.mutateAsync(proposal.existing_rfi_id)
      toast.success("RFI эскалирован")
      setHandledProposals((prev) =>
        new Set(prev).add(proposalKey(proposal)),
      )
    } catch (err) {
      toast.error("Не удалось эскалировать RFI", errorMessage(err))
    }
  }

  // Отклонение не удаляет запись: предложение остаётся в списке приглушённым.
  // Сервер отклонение не хранит — отметка живёт до обновления данных страницы.
  const handleReject = (proposal: RfiProposal) => {
    const key = proposalKey(proposal)
    setRejectedKeys((prev) => (prev.includes(key) ? prev : [...prev, key]))
    toast.success(
      "Предложение отклонено",
      "RFI не создан; запись осталась в списке до обновления данных",
    )
  }

  const handleRefreshProposals = () => {
    setHandledProposals(new Set())
    setRejectedKeys([])
    void refetchProposals()
  }

  const rfisApiErr = rfisError ? toApiError(rfisErrorObj) : null
  const rfisErrorDetail = rfisApiErr
    ? [rfisApiErr.status ? `Код ${rfisApiErr.status}` : null, rfisApiErr.detail]
        .filter(Boolean)
        .join(": ")
    : undefined

  const proposalsApiErr = proposalsError ? toApiError(proposalsErrorObj) : null
  const proposalsErrorDetail = proposalsApiErr
    ? [
        proposalsApiErr.status ? `Код ${proposalsApiErr.status}` : null,
        proposalsApiErr.detail,
      ]
        .filter(Boolean)
        .join(": ")
    : undefined

  const dialogTitle = editingProposal
    ? "Править предложение RFI"
    : editingId
      ? "Редактировать RFI"
      : "Создать RFI"

  const dialogDescription = editingProposal
    ? "Поля подставлены из предложения системы. Сохранение утвердит предложение как RFI."
    : editingId
      ? "Измените поля RFI и сохраните."
      : "Заполните поля RFI. Обязательны заголовок, причина (решение или цель)."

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
              RFI{project ? ` — ${project.name}` : ""}
            </h1>
            {!rfisPending && !rfisError ? (
              <span
                className="text-body tabular-nums text-muted-foreground"
                aria-label={`Всего RFI: ${count}`}
              >
                {count}
              </span>
            ) : null}
          </div>
        </div>
        <Button onClick={openCreate}>
          <Plus aria-hidden="true" /> Создать RFI
        </Button>
      </div>

      <div className="space-y-6">
        {/* Утверждённые RFI — реестр карточками */}
        {rfisPending ? (
          <CardSkeleton count={6} />
        ) : rfisError ? (
          <ErrorState
            message="Не удалось загрузить RFI"
            detail={rfisErrorDetail}
            onRetry={() => {
              void refetchRfis()
            }}
          />
        ) : count === 0 ? (
          <EmptyState
            icon={<MessageSquare />}
            title="RFI пока нет"
            hint="Создайте запрос информации — укажите причину (решение или цель) и срок, либо утвердите предложение системы в блоке ниже."
            action={<Button onClick={openCreate}>Создать RFI</Button>}
          />
        ) : (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
            {rows.map((rfi) => (
              <RfiCard
                key={rfi.id}
                rfi={rfi}
                causeLabel={getCauseLabel(rfi)}
                causeHref={getCauseHref(rfi)}
                premiseLabels={getPremiseLabels(rfi)}
                onEdit={openEditRfi}
                onDelete={(id) => {
                  void handleDelete(id)
                }}
                deleting={
                  deleteMutation.isPending &&
                  deleteMutation.variables === rfi.id
                }
              />
            ))}
          </div>
        )}

        {/* Предложено системой — отдельный блок, не смешивается с утверждёнными */}
        {proposalsError ? (
          <ErrorState
            message="Не удалось загрузить предложения системы"
            detail={proposalsErrorDetail}
            onRetry={() => {
              void refetchProposals()
            }}
          />
        ) : proposalsPending ? (
          <CardSkeleton count={2} />
        ) : (
          <RfiProposalList
            projectId={projectId!}
            proposals={visibleProposals}
            decisionLabels={decisionLabels}
            goalLabels={goalLabels}
            onCreateFromProposal={(proposal) => {
              void handleCreateFromProposal(proposal)
            }}
            onEscalate={(proposal) => {
              void handleEscalate(proposal)
            }}
            onRefresh={handleRefreshProposals}
            onReject={handleReject}
            onEdit={openEditProposal}
            approving={approving}
            refreshing={proposalsFetching}
            rejectedKeys={rejectedKeys}
          />
        )}

        {/* Агент RFI (6.12e): ручной запуск, просрочка, журнал */}
        {projectId && <RfiAgentPanel projectId={projectId} />}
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
          <RfiForm
            key={
              editingProposal
                ? `proposal-${proposalKey(editingProposal)}`
                : editingId ?? "new"
            }
            initialData={editingRfi}
            initialProposal={editingProposal}
            causeOptions={causeOptions}
            onSubmit={handleSubmit}
            onCancel={closeForm}
            submitting={saving}
            serverError={formError}
            fieldErrors={fieldErrors}
            submitLabel={editingProposal ? "Утвердить RFI" : undefined}
          />
        </DialogContent>
      </Dialog>
    </div>
  )
}
