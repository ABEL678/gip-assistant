import { useEffect, useState } from "react"
import { useParams, Link, useLocation } from "react-router-dom"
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
import { ConfirmDialog } from "@/components/ConfirmDialog"
import { ProposalApprovalDialog } from "@/components/ProposalApprovalDialog"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { EmptyState } from "@/components/EmptyState"
import { RegistryError } from "@/components/RegistryError"
import { useToast } from "@/components/ToastHost"
import { useAuth } from "@/auth/AuthContext"
import {
  useRfis,
  useRfiProposals,
  useCreateRfi,
  useUpdateRfi,
  useDeleteRfi,
  useEscalateRfi,
  useCreateRfiFromProposal,
  useRejectRfiProposal,
} from "@/hooks/useRfis"
import { useDecisions } from "@/hooks/useDecisions"
import { useGoals } from "@/hooks/useGoals"
import { usePremises } from "@/hooks/usePremises"
import { RfiCard } from "@/components/RfiCard"
import { RfiForm, type RfiFormField } from "@/components/RfiForm"
import { RfiProposalList } from "@/components/RfiProposalList"
import { RfiAgentPanel } from "@/components/RfiAgentPanel"
import { RejectProposalDialog } from "@/components/RejectProposalDialog"
import {
  type Rfi,
  type RfiProposal,
  type RfiProposalApprove,
  type RfiUpdate,
  proposalKey,
} from "@/api/rfiApi"
import { API_ERROR_MESSAGES, toApiError } from "@/lib/apiError"
import { proposalScreenVisibility } from "@/lib/proposalPolicy"
import {
  formatActionFailure,
  proposalRuleLabel,
  type KeyValueLine,
} from "@/lib/managementActions"

const RFI_FORM_FIELDS: RfiFormField[] = [
  "title",
  "rfi_cause_decision_id",
  "rfi_cause_goal_id",
  "rfi_due_date",
  "rfi_state",
]

/**
 * G-F04: подтверждаемое действие по предложению RFI.
 * `rfi` — утверждение (создание RFI), `rfi_escalation` — ручная эскалация
 * существующего RFI (только ГИП/ADMIN, `gates.manualEscalateRfi`).
 */
type RfiActionTarget =
  | {
      kind: "rfi"
      payload: RfiProposalApprove
      label: string
      edited: boolean
      key: string
      basis: KeyValueLine[]
    }
  | {
      kind: "rfi_escalation"
      rfiId: string
      label: string
      key: string
      basis: KeyValueLine[]
    }

export function RfiPage() {
  const { id: projectId } = useParams<{ id: string }>()
  const toast = useToast()
  const { user } = useAuth()
  // G-F08/P2-05: видимость действий — по матрице backend для экрана RFI.
  // Запись, from-proposal, запуск агента — роли записи (OBSERVER не видит).
  // Ручная эскалация RFI и решение по эскалации агента — только ГИП/ADMIN (D-04).
  const gates = proposalScreenVisibility("rfi", user?.role)
  const allowWrite = gates.createEntity

  const [showForm, setShowForm] = useState(false)
  const [editingId, setEditingId] = useState<string | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<Rfi | null>(null)
  const [editingProposal, setEditingProposal] = useState<RfiProposal | null>(null)
  const [formError, setFormError] = useState<string | null>(null)
  const [fieldErrors, setFieldErrors] = useState<
    Partial<Record<RfiFormField, string>>
  >({})
  const [saving, setSaving] = useState(false)
  const [handledProposals, setHandledProposals] = useState<Set<string>>(new Set())
  const [rejectTarget, setRejectTarget] = useState<RfiProposal | null>(null)
  const [actionTarget, setActionTarget] = useState<RfiActionTarget | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)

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
  const rejectMutation = useRejectRfiProposal(projectId!)

  const rows = rfis ?? []
  const count = rows.length
  const location = useLocation()

  // G-F09: переход с дашборда «Что горит» по якорю `#rfi-<id>` к карточке RFI.
  // Список приходит асинхронно, поэтому браузерного перехода по hash мало —
  // прокручиваем к карточке, когда реестр загружен.
  useEffect(() => {
    if (!location.hash || !rfis) return
    // Идентификаторы RFI — UUID, экранирование не требуется; сырой hash
    // безопаснее decodeURIComponent (битый `%` не должен ронять страницу).
    const anchorId = location.hash.slice(1)
    document.getElementById(anchorId)?.scrollIntoView({ block: "center" })
  }, [location.hash, rfis])

  const decisionLabels = new Map((decisions ?? []).map((d) => [d.id, d.formulation]))
  const goalLabels = new Map((goals ?? []).map((g) => [g.id, g.formulation]))
  const premiseNames = new Map((premises ?? []).map((p) => [p.id, p.name]))

  const buildRfiCreateBasis = (
    proposal: RfiProposal | null,
    payload: RfiProposalApprove,
  ): KeyValueLine[] => {
    const cause = payload.rfi_cause_decision_id
      ? `Решение: ${
          decisionLabels.get(payload.rfi_cause_decision_id) ??
          payload.rfi_cause_decision_id
        }`
      : payload.rfi_cause_goal_id
        ? `Цель: ${
            goalLabels.get(payload.rfi_cause_goal_id) ??
            payload.rfi_cause_goal_id
          }`
        : "не указана"
    return [
      {
        label: "Правило",
        value: proposal ? proposalRuleLabel("rfi", proposal.rule) : "—",
      },
      { label: "Заголовок", value: payload.formulation },
      { label: "Срок", value: payload.rfi_due_date },
      { label: "Причина", value: cause },
      { label: "Обоснование", value: payload.rationale || "не указано" },
    ]
  }

  const buildRfiEscalationBasis = (proposal: RfiProposal): KeyValueLine[] => [
    {
      label: "Правило",
      value: proposalRuleLabel("rfi_escalation", proposal.rule),
    },
    {
      label: "Существующий RFI",
      value: proposal.existing_rfi_id ?? "не указан",
    },
    { label: "Обоснование", value: proposal.rationale || "не указано" },
  ]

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
        // G-F04: мутация не отправляется из формы — сначала ConfirmDialog.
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
          // След «утверждено из предложения» (G-B06).
          proposal_id: proposal.id,
        }
        const target: RfiActionTarget = {
          kind: "rfi",
          payload: approvePayload,
          label: approvePayload.formulation,
          edited: true,
          key: proposalKey(proposal),
          basis: buildRfiCreateBasis(proposal, approvePayload),
        }
        closeForm()
        setActionError(null)
        setActionTarget(target)
        return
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

  // Удаление — через Dialog с именем объекта (ТЗ §7.4, Спека §4.6).
  const confirmDelete = async () => {
    const target = deleteTarget
    if (!target || deleteMutation.isPending) return
    try {
      await deleteMutation.mutateAsync(target.id)
      toast.success("RFI удалён", `«${target.title}»`)
      if (editingId === target.id) closeForm()
    } catch (err) {
      toast.error("RFI не удалён", errorMessage(err))
    } finally {
      setDeleteTarget(null)
    }
  }

  // G-F04: «Утвердить» у предложения создания RFI — только открывает
  // ConfirmDialog; мутация уходит из confirmAction после подтверждения.
  const openCreateFromProposal = (proposal: RfiProposal) => {
    if (!gates.approveProposal || createFromProposalMutation.isPending) return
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
      // След «утверждено из предложения» (G-B06).
      proposal_id: proposal.id,
    }
    setActionError(null)
    setActionTarget({
      kind: "rfi",
      payload,
      label: payload.formulation,
      edited: false,
      key: proposalKey(proposal),
      basis: buildRfiCreateBasis(proposal, payload),
    })
  }

  // G-F04: «Эскалировать» у предложения — подтверждение с последствиями и
  // необратимостью; доступно только ГИП/ADMIN (gates.manualEscalateRfi).
  const openEscalate = (proposal: RfiProposal) => {
    if (
      !gates.manualEscalateRfi ||
      !proposal.existing_rfi_id ||
      escalateMutation.isPending
    ) {
      return
    }
    setActionError(null)
    setActionTarget({
      kind: "rfi_escalation",
      rfiId: proposal.existing_rfi_id,
      label: proposal.formulation,
      key: proposalKey(proposal),
      basis: buildRfiEscalationBasis(proposal),
    })
  }

  const confirmAction = async () => {
    const target = actionTarget
    if (!target || createFromProposalMutation.isPending || escalateMutation.isPending) {
      return
    }
    setActionError(null)
    try {
      if (target.kind === "rfi") {
        const created = await createFromProposalMutation.mutateAsync(target.payload)
        toast.success(
          target.edited ? "RFI утверждён из предложения" : "RFI утверждён",
          `«${created.title}» добавлен в реестр`,
        )
      } else {
        await escalateMutation.mutateAsync(target.rfiId)
        toast.success("RFI эскалирован")
      }
      setHandledProposals((prev) => new Set(prev).add(target.key))
      setActionTarget(null)
    } catch (err) {
      const apiErr = toApiError(err)
      const title =
        target.kind === "rfi"
          ? "Предложение не утверждено"
          : "Не удалось эскалировать RFI"
      const failure = formatActionFailure(
        apiErr.status,
        apiErr.detail,
        target.kind === "rfi"
          ? "RFI не создан — повторите попытку"
          : "RFI не эскалирован — повторите попытку",
      )
      setActionTarget(null)
      setActionError(failure.message)
      toast.error(title, failure.message)
      // 409/404 — предложение устарело или основание отпало: перечитываем.
      void refetchProposals()
    }
  }

  // Отклонение сохраняется на сервере (G-B06): POST .../rfis/proposals/reject.
  // После успеха список перечитывается: отклонённое приходит со
  // status="rejected" и следом (кто/когда/причина). RFI не создаётся.
  const handleReject = async (proposal: RfiProposal, reason: string | null) => {
    if (rejectMutation.isPending) return
    if (!proposal.id) {
      toast.error(
        "Предложение не отклонено",
        "У предложения нет идентификатора — обновите список предложений",
      )
      void refetchProposals()
      return
    }
    try {
      await rejectMutation.mutateAsync({
        proposal_id: proposal.id,
        reason,
      })
      toast.success(
        "Предложение отклонено",
        "RFI не создан; отклонение сохранено на сервере и в журнале решений",
      )
      setRejectTarget(null)
    } catch (err) {
      toast.error("Предложение не отклонено", errorMessage(err))
      // 404 — предложение уже неактивно: список в кэше устарел.
      void refetchProposals()
    }
  }

  const handleRefreshProposals = () => {
    setHandledProposals(new Set())
    void refetchProposals()
  }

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
        {allowWrite ? (
          <Button onClick={openCreate}>
            <Plus aria-hidden="true" /> Создать RFI
          </Button>
        ) : null}
      </div>

      <div className="space-y-6">
        {actionError ? (
          <Alert variant="destructive">
            <AlertDescription>{actionError}</AlertDescription>
          </Alert>
        ) : null}
        {/* Утверждённые RFI — реестр карточками */}
        {rfisPending ? (
          <CardSkeleton count={6} />
        ) : rfisError ? (
          <RegistryError
            error={rfisErrorObj}
            fallbackTitle="Не удалось загрузить RFI"
            onRetry={() => {
              void refetchRfis()
            }}
          />
        ) : count === 0 ? (
          <EmptyState
            icon={<MessageSquare />}
            title="RFI пока нет"
            hint="Создайте запрос информации — укажите причину (решение или цель) и срок, либо утвердите предложение системы в блоке ниже."
            action={
              allowWrite ? (
                <Button onClick={openCreate}>Создать RFI</Button>
              ) : undefined
            }
          />
        ) : (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
            {rows.map((rfi) => (
              <div key={rfi.id} id={`rfi-${rfi.id}`}>
                <RfiCard
                  rfi={rfi}
                  causeLabel={getCauseLabel(rfi)}
                  causeHref={getCauseHref(rfi)}
                  premiseLabels={getPremiseLabels(rfi)}
                  canWrite={allowWrite}
                  onEdit={openEditRfi}
                  onDelete={() => {
                    setDeleteTarget(rfi)
                  }}
                  deleting={
                    deleteMutation.isPending &&
                    deleteMutation.variables === rfi.id
                  }
                />
              </div>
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
          <RfiProposalList
            projectId={projectId!}
            proposals={visibleProposals}
            decisionLabels={decisionLabels}
            goalLabels={goalLabels}
            dataSecurityLevel={
              project ? (project.data_security_level ?? null) : undefined
            }
            gates={gates}
            onCreateFromProposal={(proposal) => {
              openCreateFromProposal(proposal)
            }}
            onEscalate={(proposal) => {
              openEscalate(proposal)
            }}
            onRefresh={handleRefreshProposals}
            onReject={(proposal) => {
              if (!rejectMutation.isPending) setRejectTarget(proposal)
            }}
            onEdit={openEditProposal}
            approving={approving}
            rejecting={rejectMutation.isPending}
            refreshing={proposalsFetching}
          />
        )}

        {/* Агент RFI (6.12e): ручной запуск, просрочка, журнал */}
        {projectId && (
          <RfiAgentPanel
            projectId={projectId}
            canRun={gates.runRfiAgent}
            canDecide={gates.confirmRfiEscalation}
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

      <RejectProposalDialog
        open={rejectTarget !== null}
        title={
          rejectTarget
            ? `Отклонить предложение RFI „${rejectTarget.formulation}“?`
            : "Отклонить предложение RFI?"
        }
        description={
          rejectTarget?.action === "escalate"
            ? "Эскалация RFI по предложению не применится. Отклонение сохраняется на сервере: предложение вернётся с пометкой «отклонено», а утвердить его после отклонения будет нельзя."
            : "RFI не будет создан. Отклонение сохраняется на сервере: предложение вернётся с пометкой «отклонено», а утвердить его после отклонения будет нельзя."
        }
        pending={rejectMutation.isPending}
        onConfirm={(reason) => {
          if (rejectTarget) void handleReject(rejectTarget, reason)
        }}
        onCancel={() => {
          if (!rejectMutation.isPending) setRejectTarget(null)
        }}
      />

      <ConfirmDialog
        open={deleteTarget !== null}
        title={
          deleteTarget
            ? `Удалить RFI „${deleteTarget.title}“?`
            : "Удалить RFI?"
        }
        description="RFI исчезнет из реестра. Действие необратимо."
        pending={deleteMutation.isPending}
        onConfirm={() => {
          void confirmDelete()
        }}
        onCancel={() => {
          if (!deleteMutation.isPending) setDeleteTarget(null)
        }}
      />

      <ProposalApprovalDialog
        kind={actionTarget?.kind ?? "rfi"}
        label={actionTarget?.label ?? ""}
        edited={actionTarget?.kind === "rfi" ? actionTarget.edited : false}
        basis={actionTarget?.basis}
        open={actionTarget !== null}
        pending={
          createFromProposalMutation.isPending || escalateMutation.isPending
        }
        onConfirm={() => {
          void confirmAction()
        }}
        onCancel={() => {
          if (
            !createFromProposalMutation.isPending &&
            !escalateMutation.isPending
          ) {
            setActionTarget(null)
          }
        }}
      />
    </div>
  )
}
