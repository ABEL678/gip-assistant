import { useEffect, useState } from "react"
import type { ReactNode } from "react"
import {
  CircleCheck,
  CircleDashed,
  LoaderCircle,
  Send,
  ShieldCheck,
  TriangleAlert,
} from "lucide-react"
import { Button } from "@/components/ui/button"
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { Textarea } from "@/components/ui/textarea"
import { StatusBadge } from "@/components/StatusBadge"
import { ConfirmDialog } from "@/components/ConfirmDialog"
import { DecisionDraftForm } from "@/components/DecisionDraftForm"
import { DecisionTransitionHistory } from "@/components/DecisionTransitionHistory"
import { ImplementationPlanPanel } from "@/components/ImplementationPlanPanel"
import { DecisionPlanTrace } from "@/components/DecisionPlanTrace"
import { cn } from "@/lib/utils"
import {
  sectionScopeRefusal,
  type ManagementDecision,
  type ManagementDecisionStatus,
} from "@/api/releaseStageApi"
import {
  MANAGEMENT_DECISION_STATUS_LABELS,
  MANAGEMENT_DECISION_STATUS_ORDER,
} from "@/api/spineDictionary"
import { MANAGEMENT_DECISION_STATUS_TONE } from "@/lib/statusTones"
import { toApiError } from "@/lib/apiError"
import {
  canEditDecisionDraft,
  canManageDecisionTransitions,
  decisionTransitionSpec,
  describeDecisionTransition,
  formatActionFailure,
  nextDecisionTransition,
  type ActionFailure,
  type ManagementTransitionAction,
} from "@/lib/managementActions"
import {
  buildDecisionDraftCreate,
  buildDecisionDraftPatch,
  decisionDraftInputFrom,
  EMPTY_DECISION_DRAFT_INPUT,
  formatDecisionDraftFailure,
  type DecisionDraftInput,
} from "@/lib/gipDecisionForms"
import {
  useApproveDecision,
  useCreateDecisionDraft,
  useSendDecision,
  useStageDecisions,
  useUpdateDecisionDraft,
  useUpdateDecisionStatus,
} from "@/hooks/useManagementDecision"

interface ManagementDecisionPanelProps {
  /** G-F05: id проекта — для чтения планов реализации и ссылок следа. */
  projectId: string
  stageId: string
  /**
   * Роль пользователя. Переходы решения и план — только ГИП/ADMIN; черновик
   * (создание/правка `proposed`) — роли записи по матрице backend (G-B08).
   */
  role: string | null | undefined
  /** Переход по ссылке ?decision=<id> — подсветка и скролл к карточке. */
  focusedDecisionId?: string | null
  /** Переход по ссылке ?plan=<id> — подсветка и скролл к карточке плана. */
  focusedPlanId?: string | null
  /** Элементы состава работ этапа — имена строк плана в следе. */
  backlogItems?: { id: string; formulation: string }[]
}

const REASON_MAX_LENGTH = 2000

/** Иконки пяти шагов: «иконка + текст» (ТЗ §8.1.2, Спека §4.5). */
const STATUS_ICONS: Record<ManagementDecisionStatus, ReactNode> = {
  proposed: <CircleDashed />,
  approved: <CircleCheck />,
  sent: <Send />,
  implemented: <ShieldCheck />,
  verified: <CircleCheck />,
}

function DecisionStatusBadge({ status }: { status: ManagementDecisionStatus }) {
  return (
    <StatusBadge
      tone={MANAGEMENT_DECISION_STATUS_TONE[status] ?? "wait"}
      icon={STATUS_ICONS[status] ?? <LoaderCircle />}
      label={MANAGEMENT_DECISION_STATUS_LABELS[status] ?? status}
    />
  )
}

interface ConfirmTarget {
  decision: ManagementDecision
  action: ManagementTransitionAction
}

/**
 * Панель «Решения»: пять статусов ManagementDecision и переходы 5.2 (G-B08).
 *
 * G-F04: каждый переход (Утвердить / Передать / Реализовано / Проверено)
 * выполняется только после явного подтверждения в ConfirmDialog: основание
 * из карточки, последствия, необратимость (отката в API нет), необязательное
 * основание перехода. Отмена/закрытие ничего не меняют. Кнопки — только у
 * ГИП/ADMIN (OBSERVER, GROUP_LEAD, ORG_HEAD действий не видят), отказ 403 —
 * понятный inline Alert; сервер остаётся источником правды.
 *
 * В карточке: история переходов из `GET /management-decisions/{id}/transitions`
 * (в т.ч. пустая) и план реализации (G-B08) с подтверждаемым draft→ready.
 */
export function ManagementDecisionPanel({
  projectId,
  stageId,
  role,
  focusedDecisionId = null,
  focusedPlanId = null,
  backlogItems = [],
}: ManagementDecisionPanelProps) {
  const canWrite = canManageDecisionTransitions(role)
  const canEditDraft = canEditDecisionDraft(role)
  const { data: decisions, isLoading, isError } = useStageDecisions(stageId)
  const approve = useApproveDecision(stageId)
  const send = useSendDecision(stageId)
  const updateStatus = useUpdateDecisionStatus(stageId)
  const createDraft = useCreateDecisionDraft(projectId, stageId)
  const updateDraft = useUpdateDecisionDraft(projectId, stageId)

  const [actionError, setActionError] = useState<ActionFailure | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  // Отказ СОД по К2 (второй путь отправки): отдельный канал, не «успех».
  const [refusal, setRefusal] = useState<string | null>(null)
  const [confirm, setConfirm] = useState<ConfirmTarget | null>(null)
  const [reason, setReason] = useState("")
  const [creatingDraft, setCreatingDraft] = useState(false)
  const [editingDraftId, setEditingDraftId] = useState<string | null>(null)

  const pending = approve.isPending || send.isPending || updateStatus.isPending
  const draftPending = createDraft.isPending || updateDraft.isPending
  const busy = pending || draftPending

  // G-F05: переход по ссылке ?decision=<id> — скролл к карточке решения этапа.
  useEffect(() => {
    if (!focusedDecisionId || !decisions?.length) return
    document
      .getElementById(`decision-${focusedDecisionId}`)
      ?.scrollIntoView({ behavior: "smooth", block: "center" })
  }, [focusedDecisionId, decisions])

  // G-F04: переход выполняется только из ConfirmDialog (openConfirm →
  // handleConfirm); handleApprove/handleSend из базы заменены этой парой.
  const openConfirm = (
    decision: ManagementDecision,
    action: ManagementTransitionAction,
  ) => {
    // Кнопка скрыта без прав; защита от программного вызова мутации.
    if (!canWrite || busy) return
    setActionError(null)
    setNotice(null)
    setRefusal(null)
    setCreatingDraft(false)
    setEditingDraftId(null)
    setReason("")
    setConfirm({ decision, action })
  }

  const closeConfirm = () => {
    if (pending) return
    setConfirm(null)
    setReason("")
  }

  const handleConfirm = async () => {
    const target = confirm
    if (!target || !canWrite || pending) return
    const { decision, action } = target
    const trimmedReason = reason.trim()
    const reasonPayload = trimmedReason ? trimmedReason : null
    setActionError(null)
    setNotice(null)
    setRefusal(null)
    try {
      if (action === "approve") {
        await approve.mutateAsync({ decisionId: decision.id, reason: reasonPayload })
        setNotice("Решение утверждено")
      } else if (action === "send") {
        const result = await send.mutateAsync({
          decisionId: decision.id,
          reason: reasonPayload,
        })
        // `failed` при пустой очереди — не «передано»: событие не ушло и
        // повторять его из очереди нечего (аудит Г9, M2). Если К1 при этом
        // успешен, решение уже «Передано» (бэкенд ставит sent после K1) —
        // не называем его непереданным, список перечитан onSettled.
        if (result.status === "failed") {
          const diagnostics =
            result.diagnostics.length > 0
              ? `диагностика: ${result.diagnostics.join("; ")}`
              : "причина в ответе СОД"
          if (result.k1_status === "ok") {
            setNotice(
              `След решения передан в СОД (К1), но вызов К2 не выполнен и в очередь не поставлен — ${diagnostics}`,
            )
            setRefusal(
              "Календарь этапа (К2) не передан: " +
                diagnostics +
                ". Фактический статус решения и план — в обновлённой карточке; откат К1 недоступен.",
            )
          } else {
            setRefusal(
              "Решение не передано: СОД отклонил вызов, повтор в очереди не создан — " +
                diagnostics,
            )
          }
        } else if (result.status === "skipped") {
          setNotice("Решение уже передано в СОД — повтор не выполнялся")
        } else {
          setNotice(
            result.status === "queued"
              ? "Решение передано, часть вызовов в очереди на повтор"
              : "Решение передано в СОД",
          )
        }
      } else {
        await updateStatus.mutateAsync({
          decisionId: decision.id,
          status: action,
          reason: reasonPayload,
        })
        setNotice(
          action === "implemented"
            ? "Отмечено как реализованное"
            : "Отмечено как проверенное",
        )
      }
      setConfirm(null)
      setReason("")
    } catch (err) {
      // Диалог закрывается; ошибка остаётся на экране. Список и история уже
      // перечитаны (onSettled) — карточка показывает фактический статус.
      setConfirm(null)
      setReason("")
      const apiErr = toApiError(err)
      if (action === "send") {
        // Отказ СОД по К2 приходит `409` с разобранным исходом: показываем
        // текст ответа, а не «ошибка запроса» (тот же разбор, что у sync).
        const scopeRefusal = sectionScopeRefusal(err)
        if (scopeRefusal) {
          setRefusal(scopeRefusal.message)
          return
        }
        if (apiErr.status === 409) {
          setActionError({
            message:
              `Передача отклонена СОД (409): ${apiErr.detail ?? "причина в ответе СОД"}. ` +
              "Список обновлён — проверьте фактический статус решения и плана реализации.",
            conflict: true,
          })
          return
        }
      }
      setActionError(
        formatActionFailure(
          apiErr.status,
          apiErr.detail,
          "Не удалось выполнить переход. Проверьте фактический статус и повторите.",
        ),
      )
    }
  }

  const openCreateDraft = () => {
    if (!canEditDraft || busy) return
    setActionError(null)
    setNotice(null)
    setRefusal(null)
    setEditingDraftId(null)
    setCreatingDraft(true)
  }

  const handleCreateDraft = async (
    values: DecisionDraftInput,
  ): Promise<boolean> => {
    if (!canEditDraft || createDraft.isPending) return false
    setActionError(null)
    setNotice(null)
    setRefusal(null)
    const built = buildDecisionDraftCreate(stageId, values)
    if (!built.ok) {
      setActionError({ message: built.error, conflict: false })
      return false
    }
    const proposalSelected = Boolean(built.payload.proposal_id)
    try {
      await createDraft.mutateAsync(built.payload)
      setCreatingDraft(false)
      setNotice("Черновик решения создан")
      return true
    } catch (err) {
      const apiErr = toApiError(err)
      setActionError(
        formatDecisionDraftFailure(
          apiErr.status,
          apiErr.detail,
          "Не удалось создать черновик решения",
          proposalSelected,
        ),
      )
      return false
    }
  }

  const openEditDraft = (decision: ManagementDecision) => {
    if (!canEditDraft || busy || decision.status !== "proposed") return
    setActionError(null)
    setNotice(null)
    setRefusal(null)
    setCreatingDraft(false)
    setEditingDraftId(decision.id)
  }

  const handleUpdateDraft = async (
    decision: ManagementDecision,
    values: DecisionDraftInput,
  ): Promise<boolean> => {
    if (!canEditDraft || updateDraft.isPending) return false
    setActionError(null)
    setNotice(null)
    setRefusal(null)
    const built = buildDecisionDraftPatch(decision, values)
    if (!built.ok) {
      setActionError({ message: built.error, conflict: false })
      return false
    }
    if (built.payload === null) {
      setEditingDraftId(null)
      setNotice("Изменений нет — черновик не отправлен")
      return true
    }
    try {
      await updateDraft.mutateAsync({
        decisionId: decision.id,
        payload: built.payload,
      })
      setEditingDraftId(null)
      setNotice("Черновик решения сохранён")
      return true
    } catch (err) {
      // 409 (уже не proposed) и прочие ошибки: форма остаётся открытой,
      // список/история перечитаны onSettled — карточка показывает факт.
      const apiErr = toApiError(err)
      setActionError(
        formatActionFailure(
          apiErr.status,
          apiErr.detail,
          "Не удалось сохранить черновик решения",
        ),
      )
      return false
    }
  }

  const renderAction = (decision: ManagementDecision) => {
    if (!canWrite) return null
    const action = nextDecisionTransition(decision.status)
    // verified и неизвестный статус — действия нет (ничего не выдумываем).
    if (!action) return null
    const spec = decisionTransitionSpec(action)
    const variant =
      action === "implemented" || action === "verified" ? "outline" : "default"
    const isPendingHere = pending && confirm?.decision.id === decision.id
    return (
      <Button
        size="sm"
        variant={variant}
        disabled={busy}
        onClick={() => openConfirm(decision, action)}
      >
        {isPendingHere ? spec.pendingLabel : spec.buttonLabel}
      </Button>
    )
  }

  const confirmDesc = confirm
    ? describeDecisionTransition(confirm.action, confirm.decision)
    : null

  return (
    <>
      <Card>
        <CardHeader>
          <CardTitle>Решения</CardTitle>
          <CardDescription>
            Предложено → Утверждено → Передано → Реализовано → Проверено
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {!canWrite ? (
            <p className="text-caption text-muted-foreground">
              Переходы решения доступны только ГИП и администратору. История
              переходов и план реализации открыты для чтения.
            </p>
          ) : null}
          {actionError ? (
            <Alert variant="destructive">
              <AlertDescription>{actionError.message}</AlertDescription>
            </Alert>
          ) : null}
          {refusal && (
            <Alert variant="destructive">
              <AlertDescription>{refusal}</AlertDescription>
            </Alert>
          )}
          {notice && (
            <Alert>
              <AlertDescription>{notice}</AlertDescription>
            </Alert>
          )}

          {canEditDraft ? (
            <div className="flex flex-wrap items-center gap-2">
              <Button
                size="sm"
                variant="outline"
                disabled={busy || creatingDraft}
                onClick={openCreateDraft}
              >
                {createDraft.isPending
                  ? "Создаю черновик…"
                  : "Создать черновик решения"}
              </Button>
              {!canWrite ? (
                <span className="text-caption text-muted-foreground">
                  Черновик можно создать и править; утверждение, передача и
                  план реализации доступны только ГИП и администратору.
                </span>
              ) : null}
            </div>
          ) : null}
          {creatingDraft && canEditDraft ? (
            <DecisionDraftForm
              key="create-draft"
              projectId={projectId}
              mode="create"
              initial={EMPTY_DECISION_DRAFT_INPUT}
              pending={draftPending}
              onSubmit={handleCreateDraft}
              onCancel={() => {
                if (draftPending) return
                setCreatingDraft(false)
              }}
            />
          ) : null}

          {isLoading && <p className="text-muted-foreground">Загрузка решений...</p>}
          {isError && (
            <Alert variant="destructive">
              <AlertDescription>Не удалось загрузить решения этапа</AlertDescription>
            </Alert>
          )}

          {!isLoading && !isError && (!decisions || decisions.length === 0) && (
            <p className="py-4 text-center text-body text-muted-foreground">
              Решений по этапу пока нет
            </p>
          )}

          {MANAGEMENT_DECISION_STATUS_ORDER.map((status) => {
            const group = (decisions ?? []).filter((d) => d.status === status)
            if (group.length === 0) return null
            return (
              <div key={status} className="space-y-2">
                <div className="flex items-center gap-2">
                  <DecisionStatusBadge status={status} />
                  <span className="text-body text-muted-foreground">
                    {group.length}
                  </span>
                </div>
                <div className="space-y-2">
                  {group.map((decision) => (
                    <div
                      key={decision.id}
                      id={`decision-${decision.id}`}
                      className={cn(
                        "space-y-2 rounded-lg border p-3",
                        focusedDecisionId === decision.id && "ring-2 ring-primary",
                      )}
                    >
                      <div className="flex flex-wrap items-start justify-between gap-3">
                        <div className="min-w-0 flex-1 space-y-1">
                          <p className="font-medium">{decision.formulation}</p>
                          {decision.rationale && (
                            <p className="text-body text-muted-foreground">
                              {decision.rationale}
                            </p>
                          )}
                          {decision.basis_ref && (
                            <p className="text-caption text-muted-foreground">
                              Основание: {decision.basis_ref}
                            </p>
                          )}
                        </div>
                        <div className="flex items-center gap-2">
                          <DecisionStatusBadge status={decision.status} />
                          {renderAction(decision)}
                          {decision.status === "proposed" && canEditDraft ? (
                            <Button
                              size="sm"
                              variant="ghost"
                              disabled={busy}
                              onClick={() => openEditDraft(decision)}
                            >
                              {editingDraftId === decision.id
                                ? "Редактируется…"
                                : "Редактировать черновик"}
                            </Button>
                          ) : null}
                        </div>
                      </div>
                      {decision.status === "proposed" &&
                      canEditDraft &&
                      editingDraftId === decision.id ? (
                        <DecisionDraftForm
                          key={decision.id}
                          projectId={projectId}
                          mode="edit"
                          initial={decisionDraftInputFrom(decision)}
                          pending={draftPending}
                          onSubmit={(values) =>
                            handleUpdateDraft(decision, values)
                          }
                          onCancel={() => {
                            if (draftPending) return
                            setEditingDraftId(null)
                          }}
                        />
                      ) : null}
                      <DecisionTransitionHistory decisionId={decision.id} />
                      {decision.status !== "proposed" ? (
                        <ImplementationPlanPanel
                          projectId={decision.project_id}
                          decisionId={decision.id}
                          decisionStatus={decision.status}
                          stageId={stageId}
                          role={role}
                        />
                      ) : null}
                      {/* G-F05: сквозной след решения (read-only) и ссылки на
                          план реализации / строки состава работ. Редактируемая
                          секция плана выше — G-F04 ImplementationPlanPanel. */}
                      <DecisionPlanTrace
                        projectId={projectId}
                        stageId={stageId}
                        decision={decision}
                        backlogItems={backlogItems}
                        focusedPlanId={focusedPlanId}
                      />
                    </div>
                  ))}
                </div>
              </div>
            )
          })}
        </CardContent>
      </Card>

      <ConfirmDialog
        open={confirm !== null && confirmDesc !== null}
        title={confirmDesc?.title ?? "Подтвердить переход решения?"}
        description={confirmDesc?.summary}
        confirmLabel={
          pending
            ? (confirmDesc?.pendingLabel ?? "Выполняю…")
            : (confirmDesc?.confirmLabel ?? "Подтвердить")
        }
        confirmVariant="default"
        pending={pending}
        onConfirm={() => {
          void handleConfirm()
        }}
        onCancel={closeConfirm}
      >
        {confirmDesc ? (
          <div className="max-h-[55vh] space-y-3 overflow-y-auto pr-1">
            <div className="space-y-1 rounded-md bg-surface-sunken px-3 py-2 text-caption text-foreground">
              <p className="font-medium">Основание решения</p>
              <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
                {confirmDesc.basis.map((line) => (
                  <div key={line.label} className="contents">
                    <dt>{line.label}</dt>
                    <dd className="break-words">{line.value}</dd>
                  </div>
                ))}
              </dl>
            </div>

            <div className="space-y-1">
              <p className="text-caption font-medium">
                Последствия подтверждения
              </p>
              <ul className="list-disc space-y-1 pl-4 text-caption text-muted-foreground">
                {confirmDesc.consequences.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
            </div>

            <p
              role="note"
              className="flex items-start gap-1.5 rounded-md border border-status-attention bg-status-attention-subtle px-3 py-2 text-caption text-status-attention-on"
            >
              <TriangleAlert
                aria-hidden="true"
                className="mt-0.5 size-4 shrink-0"
              />
              <span>{confirmDesc.irreversibilityNote}</span>
            </p>

            <div className="space-y-1.5">
              <label
                htmlFor="management-transition-reason"
                className="text-caption font-medium text-foreground"
              >
                Основание перехода (необязательно)
              </label>
              <Textarea
                id="management-transition-reason"
                value={reason}
                onChange={(event) => setReason(event.target.value)}
                maxLength={REASON_MAX_LENGTH}
                rows={2}
                disabled={pending}
                placeholder="Необязательно: основание перехода"
                aria-describedby="management-transition-reason-hint"
              />
              <p
                id="management-transition-reason-hint"
                className="text-caption text-muted-foreground"
              >
                До {REASON_MAX_LENGTH} символов. Основание, роль и автор попадут
                в историю переходов и журнал решений.
              </p>
            </div>
          </div>
        ) : null}
      </ConfirmDialog>
    </>
  )
}
