import { useState } from "react"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import {
  PlanItemEditForm,
  PlanPayloadForm,
  type PlanPatchFormValues,
} from "@/components/PlanEditForms"
import {
  useImplementationPlan,
  useUpdateImplementationPlan,
  useUpdateImplementationPlanItem,
} from "@/hooks/useManagementDecision"
import { toApiError } from "@/lib/apiError"
import { formatActionFailure } from "@/lib/managementActions"
import {
  buildPlanItemPatch,
  buildPlanPatch,
  planItemInputFrom,
  type PlanItemInput,
} from "@/lib/gipDecisionForms"

interface ImplementationPlanEditorProps {
  projectId: string
  decisionId: string
  planId: string
  /** Имена строк состава для подписей (id → формулировка). */
  backlogNames: Map<string, string>
  onClose: () => void
}

/**
 * G-B08: редактирование плана и его строк (только ГИП/ADMIN, решение
 * `approved`, план `draft`/`ready` — гейт в `ImplementationPlanPanel`).
 *
 * Открывается по «Редактировать план» и читает свежий план со строками через
 * `GET /projects/{id}/implementation-plans/{plan_id}` (не из кэша списка).
 * Сохранение плана — `PATCH .../implementation-plans/{plan_id}` (только
 * `payload_version`), строки — `PATCH .../items/{item_id}` (только изменённые
 * DTO-поля). После мутаций `onSettled` инвалидирует список, одиночный GET и
 * read-only след F05; 409/403/400 показываются понятным текстом.
 */
export function ImplementationPlanEditor({
  projectId,
  decisionId,
  planId,
  backlogNames,
  onClose,
}: ImplementationPlanEditorProps) {
  const { data: plan, isPending, isError, isFetching, refetch } =
    useImplementationPlan(projectId, planId)
  const updatePlan = useUpdateImplementationPlan(projectId, decisionId)
  const updateItem = useUpdateImplementationPlanItem(projectId, decisionId)

  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [editingItemId, setEditingItemId] = useState<string | null>(null)

  const anyPending = updatePlan.isPending || updateItem.isPending

  if (isPending) {
    return (
      <p className="rounded-md border border-line bg-surface p-2.5 text-caption text-muted-foreground">
        Загрузка плана с сервера…
      </p>
    )
  }

  if (isError || !plan) {
    return (
      <div
        role="alert"
        className="flex flex-wrap items-center gap-2 rounded-md border border-line bg-surface p-2.5 text-caption"
      >
        <span>Не удалось загрузить план для редактирования.</span>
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
        <Button size="sm" variant="ghost" onClick={onClose}>
          Закрыть
        </Button>
      </div>
    )
  }

  const handleSavePlan = async (
    values: PlanPatchFormValues,
  ): Promise<boolean> => {
    if (updatePlan.isPending) return false
    setError(null)
    setNotice(null)
    const built = buildPlanPatch(plan, values)
    if (!built.ok) {
      setError(built.error)
      return false
    }
    if (built.payload === null) {
      setNotice("Изменений нет — план не отправлен.")
      return true
    }
    try {
      await updatePlan.mutateAsync({ planId: plan.id, payload: built.payload })
      setNotice("Параметры плана сохранены.")
      return true
    } catch (err) {
      const apiErr = toApiError(err)
      setError(
        formatActionFailure(
          apiErr.status,
          apiErr.detail,
          "Не удалось сохранить план реализации",
        ).message,
      )
      return false
    }
  }

  const handleSaveItem = async (
    itemId: string,
    values: PlanItemInput,
  ): Promise<boolean> => {
    if (updateItem.isPending) return false
    setError(null)
    setNotice(null)
    const item = plan.items.find((candidate) => candidate.id === itemId)
    if (!item) {
      setError(
        "Строка плана не найдена в актуальной версии — план перечитан с сервера, повторите правку.",
      )
      return false
    }
    const built = buildPlanItemPatch(item, values)
    if (!built.ok) {
      setError(built.error)
      return false
    }
    if (built.payload === null) {
      setNotice("Изменений нет — строка не отправлена.")
      setEditingItemId(null)
      return true
    }
    try {
      await updateItem.mutateAsync({
        planId: plan.id,
        itemId: item.id,
        payload: built.payload,
      })
      setNotice("Строка плана сохранена.")
      setEditingItemId(null)
      return true
    } catch (err) {
      const apiErr = toApiError(err)
      setError(
        formatActionFailure(
          apiErr.status,
          apiErr.detail,
          "Не удалось сохранить строку плана",
        ).message,
      )
      return false
    }
  }

  return (
    <section
      aria-label="Редактирование плана реализации"
      className="space-y-2 rounded-md border border-line bg-surface-sunken p-2.5 text-caption text-foreground"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h5 className="font-medium">
          Редактирование плана · версия {plan.version}
        </h5>
        <Button
          size="sm"
          variant="ghost"
          disabled={anyPending}
          onClick={onClose}
        >
          Закрыть редактирование
        </Button>
      </div>

      {error ? (
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      ) : null}
      {notice ? (
        <Alert>
          <AlertDescription>{notice}</AlertDescription>
        </Alert>
      ) : null}

      <PlanPayloadForm
        planId={plan.id}
        initial={{
          payload_version: plan.payload_version,
          reason: "",
        }}
        pending={anyPending}
        onSubmit={handleSavePlan}
        onCancel={onClose}
      />

      <div className="space-y-1.5">
        <p className="font-medium">Строки плана</p>
        {plan.items.length === 0 ? (
          <p className="text-muted-foreground">
            Строк следа нет — добавьте строку в плане, затем вернитесь к правке.
          </p>
        ) : (
          <ul className="space-y-1.5">
            {plan.items.map((item) => {
              const label =
                backlogNames.get(item.backlog_item_id) ??
                "Элемент состава (нет в списке)"
              const isEditing = editingItemId === item.id
              return (
                <li
                  key={item.id}
                  className="space-y-1.5 rounded border border-line bg-surface px-2.5 py-1.5"
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0 flex-1 space-y-0.5">
                      <p className="font-medium break-words">{label}</p>
                      <p>
                        Период: {item.plan_start_date} — {item.plan_end_date};
                        часы: {String(item.man_hours)}
                      </p>
                      <p className="break-words">
                        DoD: {item.dod_criteria.join("; ")}
                      </p>
                      <p className="text-muted-foreground">
                        Приоритет:{" "}
                        {item.priority === null ? "не задан" : item.priority};
                        порядок: {item.order_index}
                      </p>
                    </div>
                    {!isEditing ? (
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={anyPending}
                        onClick={() => {
                          setError(null)
                          setNotice(null)
                          setEditingItemId(item.id)
                        }}
                      >
                        Редактировать строку
                      </Button>
                    ) : null}
                  </div>
                  {isEditing ? (
                    <PlanItemEditForm
                      key={item.id}
                      itemId={item.id}
                      initial={planItemInputFrom(item)}
                      pending={anyPending}
                      onSubmit={(values) => handleSaveItem(item.id, values)}
                      onCancel={() => {
                        if (anyPending) return
                        setEditingItemId(null)
                      }}
                    />
                  ) : null}
                </li>
              )
            })}
          </ul>
        )}
      </div>
    </section>
  )
}
