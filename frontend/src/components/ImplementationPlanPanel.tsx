import { useState, type FormEvent } from "react"
import { TriangleAlert } from "lucide-react"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Textarea } from "@/components/ui/textarea"
import { ConfirmDialog } from "@/components/ConfirmDialog"
import { ImplementationPlanEditor } from "@/components/ImplementationPlanEditor"
import {
  useAddImplementationPlanItem,
  useCreateImplementationPlan,
  useDecisionPlans,
  useMarkImplementationPlanReady,
  useRemoveImplementationPlanItem,
} from "@/hooks/useManagementDecision"
import { useReleaseStageOverview } from "@/hooks/useReleaseStage"
import {
  type ImplementationPlan,
  type ImplementationPlanItem,
  type ImplementationPlanItemCreate,
  type ManagementDecisionStatus,
} from "@/api/releaseStageApi"
import { toApiError } from "@/lib/apiError"
import { buildPlanItemCreate } from "@/lib/gipDecisionForms"
import {
  canEditImplementationPlan,
  canManageDecisionTransitions,
  describePlanTransition,
  formatActionFailure,
  planStatusLabel,
} from "@/lib/managementActions"

interface BacklogOption {
  id: string
  formulation: string
}

const FIELD_CLASS =
  "h-ctl-sm rounded-md border border-input bg-background px-2 text-foreground focus-visible:outline-none focus-visible:shadow-ring disabled:opacity-50"

interface ImplementationPlanPanelProps {
  projectId: string
  decisionId: string
  decisionStatus: ManagementDecisionStatus
  stageId: string
  /** Роль пользователя: план и строки — только ГИП/ADMIN (require_gip_or_admin). */
  role: string | null | undefined
}

interface AddPlanItemFormProps {
  backlogItems: BacklogOption[]
  pending: boolean
  onAdd: (payload: ImplementationPlanItemCreate) => Promise<boolean>
}

/**
 * Форма строки плана: элемент состава этапа, плановый период, часы, DoD,
 * приоритет (1–5 | не задан → `null`), порядок строки (целое ≥ 0; по умолчанию
 * 0 — как дефолт backend DTO `ImplementationPlanItemCreate`).
 * Проверку и сборку тела делает `buildPlanItemCreate` (те же границы, что у
 * backend), окончательно проверяет сервер (400/409/422 → понятный текст).
 */
function AddPlanItemForm({
  backlogItems,
  pending,
  onAdd,
}: AddPlanItemFormProps) {
  const [error, setError] = useState<string | null>(null)

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (pending) return
    const form = event.currentTarget
    const fd = new FormData(form)
    const built = buildPlanItemCreate({
      backlog_item_id: String(fd.get("backlog_item_id") ?? ""),
      plan_start_date: String(fd.get("plan_start_date") ?? ""),
      plan_end_date: String(fd.get("plan_end_date") ?? ""),
      man_hours: String(fd.get("man_hours") ?? ""),
      dod_criteria: String(fd.get("dod_criteria") ?? ""),
      priority: String(fd.get("priority") ?? ""),
      order_index: String(fd.get("order_index") ?? ""),
      reason: "",
    })
    if (!built.ok) {
      setError(built.error)
      return
    }
    setError(null)
    const ok = await onAdd(built.payload)
    if (ok) form.reset()
  }

  return (
    <form
      className="space-y-2 rounded-md border border-line bg-surface-sunken p-2 text-caption text-foreground"
      onSubmit={(event) => {
        void handleSubmit(event)
      }}
    >
      <p className="font-medium">Добавить строку следа</p>
      {backlogItems.length === 0 ? (
        <p>
          В составе этапа нет элементов работ — добавьте их в составе, затем
          вернитесь к плану.
        </p>
      ) : null}
      <div className="grid gap-2 sm:grid-cols-2">
        <label className="flex flex-col gap-1">
          <span>Элемент состава работ</span>
          <select
            name="backlog_item_id"
            defaultValue=""
            disabled={pending || backlogItems.length === 0}
            className="h-ctl-sm rounded-md border border-input bg-background px-2 text-foreground focus-visible:outline-none focus-visible:shadow-ring disabled:opacity-50"
          >
            <option value="">— выберите —</option>
            {backlogItems.map((item) => (
              <option key={item.id} value={item.id}>
                {item.formulation}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1">
          <span>Человеко-часы</span>
          <input
            name="man_hours"
            type="number"
            inputMode="decimal"
            min="0.01"
            step="0.01"
            required
            disabled={pending}
            className="h-ctl-sm rounded-md border border-input bg-background px-2 text-foreground focus-visible:outline-none focus-visible:shadow-ring disabled:opacity-50"
          />
        </label>
        <label className="flex flex-col gap-1">
          <span>Плановое начало</span>
          <input
            name="plan_start_date"
            type="date"
            required
            disabled={pending}
            className="h-ctl-sm rounded-md border border-input bg-background px-2 text-foreground focus-visible:outline-none focus-visible:shadow-ring disabled:opacity-50"
          />
        </label>
        <label className="flex flex-col gap-1">
          <span>Плановое окончание</span>
          <input
            name="plan_end_date"
            type="date"
            required
            disabled={pending}
            className="h-ctl-sm rounded-md border border-input bg-background px-2 text-foreground focus-visible:outline-none focus-visible:shadow-ring disabled:opacity-50"
          />
        </label>
        <label className="flex flex-col gap-1">
          <span>Приоритет (необязательно)</span>
          <select
            name="priority"
            defaultValue=""
            disabled={pending}
            className={FIELD_CLASS}
          >
            <option value="">— не задан —</option>
            {[1, 2, 3, 4, 5].map((priority) => (
              <option key={priority} value={String(priority)}>
                {priority}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1">
          <span>Порядок строки</span>
          <input
            name="order_index"
            type="number"
            inputMode="numeric"
            min="0"
            step="1"
            defaultValue="0"
            required
            disabled={pending}
            className={FIELD_CLASS}
          />
          <span className="text-muted-foreground">
            Целое число ≥ 0; по умолчанию 0.
          </span>
        </label>
      </div>
      <label className="flex flex-col gap-1">
        <span>Критерии DoD (каждый с новой строки)</span>
        <Textarea
          name="dod_criteria"
          rows={2}
          required
          disabled={pending}
          placeholder="Например: раздел передан заказчику"
        />
      </label>
      {error ? (
        <p role="alert" className="text-status-attention-on">
          {error}
        </p>
      ) : null}
      <Button
        type="submit"
        size="sm"
        variant="outline"
        disabled={pending || backlogItems.length === 0}
      >
        {pending ? "Добавляю…" : "Добавить строку"}
      </Button>
    </form>
  )
}

/**
 * G-F04: план реализации ManagementDecision (G-B08) в карточке решения.
 *
 * Показывает версии плана и строки следа; ГИП/ADMIN могут создать черновик,
 * добавить/удалить строку, объявить план готовым (draft→ready — только через
 * ConfirmDialog с последствиями и недоступностью отката статуса). Передача
 * плана в СОД (ready→sent) происходит в рамках подтверждённого действия
 * «Передать» у решения и замораживает план; отката нет.
 */
export function ImplementationPlanPanel({
  projectId,
  decisionId,
  decisionStatus,
  stageId,
  role,
}: ImplementationPlanPanelProps) {
  const canWrite = canManageDecisionTransitions(role)
  const {
    data: plans,
    isPending,
    isError,
    refetch,
    isFetching,
  } = useDecisionPlans(projectId, decisionId)
  const { data: overview } = useReleaseStageOverview(stageId)
  const createPlan = useCreateImplementationPlan(projectId, decisionId)
  const markReady = useMarkImplementationPlanReady(projectId, decisionId)
  const addItem = useAddImplementationPlanItem(projectId, decisionId)
  const removeItem = useRemoveImplementationPlanItem(projectId, decisionId)

  const [actionError, setActionError] = useState<string | null>(null)
  const [editingPlanId, setEditingPlanId] = useState<string | null>(null)
  const [planConfirm, setPlanConfirm] = useState<ImplementationPlan | null>(null)
  const [planReason, setPlanReason] = useState("")
  const [removeTarget, setRemoveTarget] = useState<{
    plan: ImplementationPlan
    item: ImplementationPlanItem
  } | null>(null)

  // План существует только у утверждённого и далее решения; у черновика
  // (proposed) раздела нет — backend создаст план только для approved (409).
  if (decisionStatus === "proposed") return null

  const backlogItems: BacklogOption[] = (overview?.backlog_items ?? []).map(
    (item) => ({ id: item.id, formulation: item.formulation }),
  )
  const backlogNames = new Map(backlogItems.map((item) => [item.id, item.formulation]))
  const rows = plans ?? []
  const anyPending =
    createPlan.isPending ||
    markReady.isPending ||
    addItem.isPending ||
    removeItem.isPending

  const handleCreate = async () => {
    if (!canWrite || createPlan.isPending) return
    setActionError(null)
    try {
      await createPlan.mutateAsync({})
    } catch (err) {
      const apiErr = toApiError(err)
      setActionError(
        formatActionFailure(
          apiErr.status,
          apiErr.detail,
          "Не удалось создать план реализации",
        ).message,
      )
    }
  }

  const handleAdd = async (
    planId: string,
    payload: ImplementationPlanItemCreate,
  ): Promise<boolean> => {
    if (!canWrite || addItem.isPending) return false
    setActionError(null)
    try {
      await addItem.mutateAsync({ planId, payload })
      return true
    } catch (err) {
      const apiErr = toApiError(err)
      setActionError(
        formatActionFailure(
          apiErr.status,
          apiErr.detail,
          "Не удалось добавить строку плана",
        ).message,
      )
      return false
    }
  }

  const confirmReady = async () => {
    const target = planConfirm
    if (!target || !canWrite || markReady.isPending) return
    setActionError(null)
    const reason = planReason.trim()
    try {
      await markReady.mutateAsync({
        planId: target.id,
        reason: reason ? reason : null,
      })
      setPlanConfirm(null)
      setPlanReason("")
    } catch (err) {
      const apiErr = toApiError(err)
      setPlanConfirm(null)
      setPlanReason("")
      setActionError(
        formatActionFailure(
          apiErr.status,
          apiErr.detail,
          "Не удалось объявить план готовым",
        ).message,
      )
    }
  }

  const confirmRemove = async () => {
    const target = removeTarget
    if (!target || !canWrite || removeItem.isPending) return
    setActionError(null)
    try {
      await removeItem.mutateAsync({
        planId: target.plan.id,
        itemId: target.item.id,
      })
      setRemoveTarget(null)
    } catch (err) {
      const apiErr = toApiError(err)
      setRemoveTarget(null)
      setActionError(
        formatActionFailure(
          apiErr.status,
          apiErr.detail,
          "Не удалось удалить строку плана",
        ).message,
      )
    }
  }

  const planDesc = planConfirm
    ? describePlanTransition("mark_ready", {
        version: planConfirm.version,
        status: planConfirm.status,
      })
    : null

  return (
    <section
      aria-label="План реализации"
      className="space-y-2 rounded-md border border-line bg-surface px-3 py-2.5 text-caption text-foreground"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 className="font-medium">План реализации</h4>
        {canWrite && decisionStatus === "approved" ? (
          <Button
            size="sm"
            variant="outline"
            disabled={anyPending}
            onClick={() => {
              void handleCreate()
            }}
          >
            {createPlan.isPending
              ? "Создаю…"
              : rows.length > 0
                ? "Новая версия плана"
                : "Создать черновик плана"}
          </Button>
        ) : null}
      </div>

      {actionError ? (
        <Alert variant="destructive">
          <AlertDescription>{actionError}</AlertDescription>
        </Alert>
      ) : null}

      {isPending ? (
        <p className="text-muted-foreground">Загрузка плана реализации…</p>
      ) : isError ? (
        <div role="alert" className="flex flex-wrap items-center gap-2">
          <span>Не удалось загрузить план реализации.</span>
          <button
            type="button"
            className="rounded-sm text-primary underline underline-offset-4 hover:no-underline focus-visible:outline-none focus-visible:shadow-ring disabled:opacity-50"
            disabled={isFetching}
            onClick={() => {
              void refetch()
            }}
          >
            {isFetching ? "Загружаю…" : "Повторить"}
          </button>
        </div>
      ) : rows.length === 0 ? (
        <p className="text-muted-foreground">
          {decisionStatus === "approved"
            ? "План реализации ещё не создан. Без активного плана с непустым следом передать решение в СОД нельзя."
            : "План реализации не найден."}
        </p>
      ) : (
        <div className="space-y-2">
          {rows.map((plan) => {
            const canEditPlan = canEditImplementationPlan(
              role,
              decisionStatus,
              plan.status,
            )
            return (
              <article
                key={plan.id}
                aria-label={`План реализации версии ${plan.version}`}
                className="space-y-2 rounded-md border border-line bg-surface-sunken p-2.5"
              >
                <div className="flex flex-wrap items-center gap-2">
                  <Badge variant="outline">Версия {plan.version}</Badge>
                  <Badge variant="outline">{planStatusLabel(plan.status)}</Badge>
                  <span>payload: {plan.payload_version}</span>
                  {canEditPlan && editingPlanId !== plan.id ? (
                    <Button
                      size="sm"
                      variant="outline"
                      className="ml-auto"
                      disabled={anyPending}
                      onClick={() => {
                        setActionError(null)
                        setEditingPlanId(plan.id)
                      }}
                    >
                      Редактировать план
                    </Button>
                  ) : null}
                </div>

                {canEditPlan && editingPlanId === plan.id ? (
                  <ImplementationPlanEditor
                    key={plan.id}
                    projectId={projectId}
                    decisionId={decisionId}
                    planId={plan.id}
                    backlogNames={backlogNames}
                    onClose={() => setEditingPlanId(null)}
                  />
                ) : null}

                {plan.status === "sent" ? (
                  <p className="flex items-start gap-1.5 text-status-attention-on">
                    <TriangleAlert
                      aria-hidden="true"
                      className="mt-0.5 size-3.5 shrink-0"
                    />
                    <span>
                      План передан в СОД и заморожен: правка плана и его строк
                      недоступна. Откат недоступен.
                    </span>
                  </p>
                ) : null}
                {plan.status === "ready" && decisionStatus === "approved" ? (
                  <p>
                    План готов к передаче. Передача выполняется подтверждённым
                    действием «Передать» у решения.
                  </p>
                ) : null}

                {plan.items.length === 0 ? (
                  <p>Строк следа пока нет — план пуст.</p>
                ) : (
                  <ul className="space-y-1.5">
                    {plan.items.map((item) => {
                      const itemLabel =
                        backlogNames.get(item.backlog_item_id) ??
                        "Элемент состава (нет в списке)"
                      return (
                        <li
                          key={item.id}
                          className="rounded border border-line bg-surface px-2.5 py-1.5"
                        >
                          <div className="flex flex-wrap items-start justify-between gap-2">
                            <div className="min-w-0 flex-1 space-y-0.5">
                              <p className="font-medium break-words">{itemLabel}</p>
                              <p>
                                Период: {item.plan_start_date} — {item.plan_end_date};
                                часы: {String(item.man_hours)}
                              </p>
                              <p>
                                Приоритет:{" "}
                                {item.priority === null ||
                                item.priority === undefined
                                  ? "не задан"
                                  : item.priority}
                                ; порядок: {item.order_index}
                              </p>
                              <p className="break-words">
                                DoD: {item.dod_criteria.join("; ")}
                              </p>
                            </div>
                            {canEditPlan ? (
                              <Button
                                size="sm"
                                variant="ghost"
                                disabled={anyPending}
                                onClick={() => {
                                  setRemoveTarget({ plan, item })
                                }}
                              >
                                Удалить
                              </Button>
                            ) : null}
                          </div>
                        </li>
                      )
                    })}
                  </ul>
                )}

                {canEditPlan ? (
                  <AddPlanItemForm
                    backlogItems={backlogItems}
                    pending={anyPending}
                    onAdd={(payload) => handleAdd(plan.id, payload)}
                  />
                ) : null}

                {canEditPlan && plan.status === "draft" ? (
                  <div className="flex flex-wrap items-center gap-2">
                    <Button
                      size="sm"
                      disabled={anyPending || plan.items.length === 0}
                      onClick={() => {
                        setActionError(null)
                        setPlanReason("")
                        setPlanConfirm(plan)
                      }}
                    >
                      Объявить готовым
                    </Button>
                    {plan.items.length === 0 ? (
                      <span>Сначала добавьте хотя бы одну строку следа.</span>
                    ) : null}
                  </div>
                ) : null}
              </article>
            )
          })}
        </div>
      )}

      <ConfirmDialog
        open={planConfirm !== null && planDesc !== null}
        title={planDesc?.title ?? "Объявить план готовым к передаче?"}
        description={planDesc?.summary}
        confirmLabel={
          markReady.isPending
            ? (planDesc?.pendingLabel ?? "Проверяю след…")
            : (planDesc?.confirmLabel ?? "Объявить готовым")
        }
        confirmVariant="default"
        pending={markReady.isPending}
        onConfirm={() => {
          void confirmReady()
        }}
        onCancel={() => {
          if (markReady.isPending) return
          setPlanConfirm(null)
          setPlanReason("")
        }}
      >
        {planDesc ? (
          <div className="max-h-[55vh] space-y-3 overflow-y-auto pr-1">
            <div className="space-y-1">
              <p className="text-caption font-medium">
                Последствия подтверждения
              </p>
              <ul className="list-disc space-y-1 pl-4 text-caption text-muted-foreground">
                {planDesc.consequences.map((line) => (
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
              <span>{planDesc.irreversibilityNote}</span>
            </p>
            <div className="space-y-1.5">
              <label
                htmlFor={`plan-ready-reason-${planConfirm?.id ?? "plan"}`}
                className="text-caption font-medium text-foreground"
              >
                Основание перехода (необязательно)
              </label>
              <Textarea
                id={`plan-ready-reason-${planConfirm?.id ?? "plan"}`}
                value={planReason}
                onChange={(event) => setPlanReason(event.target.value)}
                maxLength={2000}
                rows={2}
                disabled={markReady.isPending}
                placeholder="Необязательно: основание решения"
              />
              <p className="text-caption text-muted-foreground">
                До 2000 символов. Основание, роль и автор попадут в журнал
                решений.
              </p>
            </div>
          </div>
        ) : null}
      </ConfirmDialog>

      <ConfirmDialog
        open={removeTarget !== null}
        title={
          removeTarget
            ? `Удалить строку плана «${
                backlogNames.get(removeTarget.item.backlog_item_id) ??
                "Элемент состава"
              }»?`
            : "Удалить строку плана?"
        }
        description={
          removeTarget
            ? `Строка будет удалена из плана реализации версии ${removeTarget.plan.version}. Пока план не передан, её можно добавить снова; запись об удалении сохранится в журнале решений.`
            : undefined
        }
        confirmLabel={removeItem.isPending ? "Удаляю…" : "Удалить строку"}
        pending={removeItem.isPending}
        onConfirm={() => {
          void confirmRemove()
        }}
        onCancel={() => {
          if (removeItem.isPending) return
          setRemoveTarget(null)
        }}
      />
    </section>
  )
}
