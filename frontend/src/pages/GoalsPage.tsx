import { useState, useEffect } from "react"
import { useParams, Link, useSearchParams } from "react-router-dom"
import { ArrowLeft, Lightbulb, Plus } from "lucide-react"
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
  useGoals,
  useGoalProposals,
  useCreateGoal,
  useUpdateGoal,
  useDeleteGoal,
  useApproveProposal,
  useRejectGoalProposal,
  useValidateGoal,
} from "@/hooks/useGoals"
import { usePremises } from "@/hooks/usePremises"
import { useDecisions } from "@/hooks/useDecisions"
import { GoalCard } from "@/components/GoalCard"
import { GoalForm, type GoalFormField } from "@/components/GoalForm"
import { GoalProposalList } from "@/components/GoalProposalList"
import { SimilarityMatrixPanel } from "@/components/SimilarityMatrixPanel"
import { ProtocolSummaryPanel } from "@/components/ProtocolSummaryPanel"
import { RejectProposalDialog } from "@/components/RejectProposalDialog"
import {
  type Goal,
  type GoalProposalApprove,
  type GoalProposal,
  type GoalCreate,
  type GoalUpdate,
  type ValidationResult,
  type VerificationStatus,
} from "@/api/goalApi"
import { API_ERROR_MESSAGES, toApiError } from "@/lib/apiError"
import { proposalScreenVisibility } from "@/lib/proposalPolicy"
import {
  formatActionFailure,
  proposalRuleLabel,
  type KeyValueLine,
} from "@/lib/managementActions"

const GOAL_FORM_FIELDS: GoalFormField[] = [
  "formulation",
  "deadline",
  "priority",
  "state",
  "premise_ids",
  "field_schema",
]

type GoalFormInitialData = GoalUpdate & {
  verification_status?: VerificationStatus
}

/** G-F04: подтверждение утверждения предложения цели (в т.ч. после «Править»). */
interface GoalApprovalTarget {
  payload: GoalProposalApprove
  label: string
  edited: boolean
  basis: KeyValueLine[]
}

export function GoalsPage() {
  const { id: projectId } = useParams<{ id: string }>()
  const toast = useToast()
  const { user } = useAuth()
  // G-F08/P2-05: видимость действий — по матрице backend для экрана целей.
  // OBSERVER и неизвестная роль не видят ни записи, ни действий с предложениями.
  const gates = proposalScreenVisibility("goals", user?.role)
  const allowWrite = gates.createEntity
  // Ссылка «Проверить вердикт цели» ведёт прямо к конкретной цели:
  // /projects/:id/goals?goal=<id> — скролл к карточке и подсветка.
  const [searchParams] = useSearchParams()
  const focusedGoalId = searchParams.get("goal")

  const [showForm, setShowForm] = useState(false)
  const [editingId, setEditingId] = useState<string | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<Goal | null>(null)
  const [editingProposal, setEditingProposal] = useState<GoalProposal | null>(null)
  const [formError, setFormError] = useState<string | null>(null)
  const [fieldErrors, setFieldErrors] = useState<
    Partial<Record<GoalFormField, string>>
  >({})
  const [saving, setSaving] = useState(false)
  const [rejectTarget, setRejectTarget] = useState<{
    id: string
    label: string
  } | null>(null)
  const [approveTarget, setApproveTarget] = useState<GoalApprovalTarget | null>(
    null,
  )
  const [actionError, setActionError] = useState<string | null>(null)
  const [validations, setValidations] = useState<Record<string, ValidationResult>>({})

  const {
    data: goals,
    isPending: goalsPending,
    isError: goalsError,
    error: goalsErrorObj,
    refetch: refetchGoals,
  } = useGoals(projectId!)
  const {
    data: proposals,
    isPending: proposalsPending,
    isError: proposalsError,
    error: proposalsErrorObj,
    refetch: refetchProposals,
    isFetching: proposalsFetching,
  } = useGoalProposals(projectId!)
  const { data: allPremises } = usePremises(projectId!)
  // G-F05: решения проекта для обратной связи «цель → решение» (goal_ids[]).
  const { data: allDecisions } = useDecisions(projectId!)
  const { data: project } = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => projectsApi.getById(projectId!),
    enabled: !!projectId,
  })
  const createMutation = useCreateGoal(projectId!)
  const updateMutation = useUpdateGoal(projectId!)
  const deleteMutation = useDeleteGoal(projectId!)
  const approveMutation = useApproveProposal(projectId!)
  const rejectMutation = useRejectGoalProposal(projectId!)
  const validateMutation = useValidateGoal()

  const rows = goals ?? []
  const count = rows.length

  // Скролл к цели, на которую ведёт ссылка из предложения RFI
  useEffect(() => {
    if (!focusedGoalId || !goals?.length) return
    const card = document.getElementById(`goal-${focusedGoalId}`)
    if (card) card.scrollIntoView({ behavior: "smooth", block: "center" })
  }, [focusedGoalId, goals])

  // Build premise name map from all project premises
  const premiseNameMap = new Map<string, string>()
  allPremises?.forEach((premise) => {
    premiseNameMap.set(premise.id, premise.name)
  })

  const buildGoalApprovalBasis = (
    proposal: GoalProposal | undefined,
    payload: GoalProposalApprove,
  ): KeyValueLine[] => [
    {
      label: "Правило",
      value: proposal ? proposalRuleLabel("goal", proposal.rule) : "—",
    },
    { label: "Формулировка", value: payload.formulation },
    { label: "Срок", value: payload.deadline || "не указан" },
    {
      label: "Приоритет",
      value: payload.priority !== null && payload.priority !== undefined
        ? String(payload.priority)
        : "не указан",
    },
    {
      label: "Вводные",
      value:
        payload.premise_ids.length > 0
          ? payload.premise_ids
              .map((pid) => premiseNameMap.get(pid) ?? "Вводная (нет в списке)")
              .join(", ")
          : "нет данных",
    },
  ]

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

  const openEditGoal = (goal: Goal) => {
    setEditingId(goal.id)
    setEditingProposal(null)
    resetFormState()
    setShowForm(true)
  }

  const openEditProposal = (proposal: GoalProposal) => {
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

  const applyFormError = (err: unknown) => {
    const apiErr = toApiError(err)

    if (apiErr.status === 422) {
      const next: Partial<Record<GoalFormField, string>> = {}
      const unknown: string[] = []
      for (const issue of apiErr.fields) {
        if (GOAL_FORM_FIELDS.includes(issue.field as GoalFormField)) {
          next[issue.field as GoalFormField] =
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
      toast.error("Цель не сохранена", message)
      return
    }

    const message = errorMessage(err)
    setFormError(message)
    toast.error("Цель не сохранена", message)
  }

  const handleSubmit = async (data: GoalCreate | GoalUpdate) => {
    if (saving) return
    setSaving(true)
    setFormError(null)
    setFieldErrors({})

    try {
      if (editingProposal) {
        // «Править» у предложения: правки утверждаются как цель from-proposal.
        // G-F04: мутация не отправляется из формы — сначала ConfirmDialog с
        // основанием, последствиями и необратимостью (approveTarget).
        const payload: GoalProposalApprove = {
          formulation: data.formulation?.trim() || editingProposal.formulation,
          deadline: data.deadline ?? null,
          priority: data.priority ?? null,
          premise_ids: data.premise_ids ?? editingProposal.premise_ids,
          // След «утверждено из предложения» (G-B06).
          proposal_id: editingProposal.id,
        }
        const target: GoalApprovalTarget = {
          payload,
          label: payload.formulation,
          edited: true,
          basis: buildGoalApprovalBasis(editingProposal, payload),
        }
        closeForm()
        setActionError(null)
        setApproveTarget(target)
        return
      } else if (editingId) {
        // PATCH цели через хук: он инвалидирует карточку, список реестра
        // и канвас, который зависит от цели.
        const updated = await updateMutation.mutateAsync({
          goalId: editingId,
          payload: data as GoalUpdate,
        })
        toast.success("Цель обновлена", `«${updated.formulation}»`)
      } else {
        const created = await createMutation.mutateAsync(data as GoalCreate)
        toast.success("Цель создана", `«${created.formulation}»`)
      }
      closeForm()
    } catch (err) {
      if (editingProposal) {
        // 409 — предложение уже отклонено или основание отпало: список в кэше
        // устарел (например, предложение отклонено другим пользователем).
        void refetchProposals()
      }
      applyFormError(err)
    } finally {
      setSaving(false)
    }
  }

  // Удаление — через Dialog с именем объекта (ТЗ §7.4, Спека §4.6).
  const confirmDelete = async () => {
    const target = deleteTarget
    if (!target || deleteMutation.isPending) return
    try {
      await deleteMutation.mutateAsync(target.id)
      toast.success("Цель удалена", `«${target.formulation}»`)
      if (editingId === target.id) closeForm()
    } catch (err) {
      toast.error("Цель не удалена", errorMessage(err))
    } finally {
      setDeleteTarget(null)
    }
  }

  // G-F04: подтверждение утверждения предложения. Мутация вызывается только
  // из onConfirm диалога; отмена/закрытие ничего не меняют.
  const confirmApprove = async () => {
    const target = approveTarget
    if (!target || approveMutation.isPending) return
    setActionError(null)
    try {
      const created = await approveMutation.mutateAsync(target.payload)
      toast.success(
        target.edited ? "Цель утверждена из предложения" : "Цель утверждена",
        `«${created.formulation}» добавлена в реестр`,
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
      // 409 — предложение уже отклонено или основание отпало: список устарел.
      void refetchProposals()
    }
  }

  // Отклонение сохраняется на сервере (G-B06): после успеха список
  // предложений перечитывается, отклонённое приходит со status="rejected"
  // и следом (кто/когда/причина). Цель не создаётся.
  const handleReject = async (proposalId: string, reason: string | null) => {
    if (rejectMutation.isPending) return
    try {
      await rejectMutation.mutateAsync({ proposal_id: proposalId, reason })
      toast.success(
        "Предложение отклонено",
        "Цель не создана; отклонение сохранено на сервере и в журнале решений",
      )
      setRejectTarget(null)
    } catch (err) {
      toast.error("Предложение не отклонено", errorMessage(err))
      // 404 — предложение уже неактивно: список в кэше устарел.
      void refetchProposals()
    }
  }

  const handleValidate = async (goalId: string) => {
    if (validateMutation.isPending) return
    try {
      const result = await validateMutation.mutateAsync(goalId)
      setValidations((prev) => ({ ...prev, [goalId]: result }))
      toast.success("Проверка выполнена", "Статус цели обновлён по данным вводных")
    } catch (err) {
      toast.error("Не удалось проверить цель", errorMessage(err))
    }
  }

  const editingGoal = editingId
    ? rows.find((goal) => goal.id === editingId)
    : undefined
  const editingGoalSchema = editingGoal
    ? (editingGoal as Goal & { field_schema?: Record<string, unknown> }).field_schema
    : undefined

  const formInitialData: GoalFormInitialData | undefined = editingProposal
    ? {
        formulation: editingProposal.formulation,
        deadline: editingProposal.deadline,
        priority: editingProposal.priority,
        premise_ids: editingProposal.premise_ids,
      }
    : editingGoal
      ? {
          formulation: editingGoal.formulation,
          deadline: editingGoal.deadline,
          priority: editingGoal.priority,
          state: editingGoal.state,
          premise_ids: editingGoal.premise_ids,
          field_schema: editingGoalSchema,
          verification_status: editingGoal.verification_status,
        }
      : undefined

  const dialogTitle = editingProposal
    ? "Править предложение"
    : editingId
      ? "Редактировать цель"
      : "Создать цель"

  const dialogDescription = editingProposal
    ? "Поля подставлены из предложения системы. Сохранение утвердит предложение как цель."
    : editingId
      ? "Измените поля цели и сохраните."
      : "Заполните поля цели. Обязательна формулировка."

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
              Цели{project ? ` — ${project.name}` : ""}
            </h1>
            {!goalsPending && !goalsError ? (
              <span
                className="text-body tabular-nums text-muted-foreground"
                aria-label={`Всего целей: ${count}`}
              >
                {count}
              </span>
            ) : null}
          </div>
        </div>
        {allowWrite ? (
          <Button onClick={openCreate}>
            <Plus aria-hidden="true" /> Создать цель
          </Button>
        ) : null}
      </div>

      <div className="space-y-6">
        {actionError ? (
          <Alert variant="destructive">
            <AlertDescription>{actionError}</AlertDescription>
          </Alert>
        ) : null}
        {/* Утверждённые цели — реестр карточками */}
        {goalsPending ? (
          <CardSkeleton count={6} />
        ) : goalsError ? (
          <RegistryError
            error={goalsErrorObj}
            fallbackTitle="Не удалось загрузить цели"
            onRetry={() => {
              void refetchGoals()
            }}
          />
        ) : count === 0 ? (
          <EmptyState
            icon={<Lightbulb />}
            title="Целей пока нет"
            hint="Создайте цель вручную или утвердите предложение системы в блоке ниже."
            action={
              allowWrite ? (
                <Button onClick={openCreate}>Создать цель</Button>
              ) : undefined
            }
          />
        ) : (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
            {rows.map((goal) => (
              <GoalCard
                key={goal.id}
                goal={goal}
                premiseNames={
                  goal.premise_ids?.map(
                    (pid) => premiseNameMap.get(pid) ?? "Вводная",
                  ) ?? []
                }
                canWrite={allowWrite}
                onEdit={openEditGoal}
                onDelete={() => {
                  setDeleteTarget(goal)
                }}
                onValidate={(goalId) => {
                  void handleValidate(goalId)
                }}
                highlighted={goal.id === focusedGoalId}
                validation={validations[goal.id] ?? null}
                validating={
                  validateMutation.isPending &&
                  validateMutation.variables === goal.id
                }
                deleting={
                  deleteMutation.isPending &&
                  deleteMutation.variables === goal.id
                }
                decisions={allDecisions}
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
          <GoalProposalList
            proposals={proposals ?? []}
            premiseNames={premiseNameMap}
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
                basis: buildGoalApprovalBasis(proposal, data),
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

        {/* Similarity Matrix */}
        <SimilarityMatrixPanel projectId={projectId!} />

        {/* Protocol 3 runs */}
        <ProtocolSummaryPanel projectId={projectId!} canWrite={allowWrite} />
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
          <GoalForm
            key={editingProposal ? `proposal-${editingProposal.id}` : editingId ?? "new"}
            initialData={formInitialData}
            premiseNames={premiseNameMap}
            onSubmit={handleSubmit}
            onCancel={closeForm}
            submitLabel={editingProposal ? "Утвердить цель" : "Сохранить"}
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
            ? `Отклонить предложение цели „${rejectTarget.label}“?`
            : "Отклонить предложение цели?"
        }
        description="Цель не будет создана. Отклонение сохраняется на сервере: предложение вернётся с пометкой «отклонено», а утвердить его после отклонения будет нельзя."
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
            ? `Удалить цель „${deleteTarget.formulation}“?`
            : "Удалить цель?"
        }
        description="Цель исчезнет из реестра вместе с результатами проверки. Действие необратимо."
        pending={deleteMutation.isPending}
        onConfirm={() => {
          void confirmDelete()
        }}
        onCancel={() => {
          if (!deleteMutation.isPending) setDeleteTarget(null)
        }}
      />

      <ProposalApprovalDialog
        kind="goal"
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
