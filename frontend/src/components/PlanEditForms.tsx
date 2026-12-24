import { useState, type FormEvent } from "react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import {
  PLAN_PAYLOAD_VERSION_MAX,
  PLAN_REASON_MAX,
  type PlanItemInput,
} from "@/lib/gipDecisionForms"

const FIELD_CLASS =
  "h-ctl-sm rounded-md border border-input bg-background px-2 text-foreground focus-visible:outline-none focus-visible:shadow-ring disabled:opacity-50"

export interface PlanPatchFormValues {
  payload_version: string
  reason: string
}

interface PlanPayloadFormProps {
  planId: string
  initial: PlanPatchFormValues
  pending: boolean
  onSubmit: (values: PlanPatchFormValues) => Promise<boolean>
  onCancel: () => void
}

/**
 * G-B08: правка плана (`PATCH .../implementation-plans/{plan_id}`).
 * Фактический DTO `ImplementationPlanUpdateIn` меняет только
 * `payload_version` (+ необязательный `reason`); версия и статус — read-only.
 */
export function PlanPayloadForm({
  planId,
  initial,
  pending,
  onSubmit,
  onCancel,
}: PlanPayloadFormProps) {
  const [payloadVersion, setPayloadVersion] = useState(
    initial.payload_version,
  )
  const [reason, setReason] = useState(initial.reason)
  const fieldId = `plan-payload-version-${planId}`

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (pending) return
    await onSubmit({ payload_version: payloadVersion, reason })
  }

  return (
    <form
      aria-label={`Редактирование плана версии ${planId}`}
      className="space-y-2 rounded-md border border-line bg-surface p-2.5"
      onSubmit={(event) => {
        void handleSubmit(event)
      }}
    >
      <p className="font-medium">Параметры плана</p>
      <div className="grid gap-2 sm:grid-cols-2">
        <label htmlFor={fieldId} className="flex flex-col gap-1">
          <span>Версия payload</span>
          <Input
            id={fieldId}
            name="payload_version"
            value={payloadVersion}
            onChange={(event) => setPayloadVersion(event.target.value)}
            maxLength={PLAN_PAYLOAD_VERSION_MAX}
            required
            disabled={pending}
          />
          <span className="text-muted-foreground">
            От 1 до {PLAN_PAYLOAD_VERSION_MAX} символов.
          </span>
        </label>
        <label className="flex flex-col gap-1">
          <span>Основание изменения (необязательно)</span>
          <Textarea
            name="reason"
            value={reason}
            onChange={(event) => setReason(event.target.value)}
            maxLength={PLAN_REASON_MAX}
            rows={2}
            disabled={pending}
          />
          <span className="text-muted-foreground">
            До {PLAN_REASON_MAX} символов; попадёт в журнал решений.
          </span>
        </label>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Button type="submit" size="sm" disabled={pending}>
          {pending ? "Сохраняю…" : "Сохранить план"}
        </Button>
        <Button
          type="button"
          size="sm"
          variant="outline"
          disabled={pending}
          onClick={onCancel}
        >
          Отмена
        </Button>
      </div>
    </form>
  )
}

interface PlanItemEditFormProps {
  itemId: string
  initial: PlanItemInput
  pending: boolean
  onSubmit: (values: PlanItemInput) => Promise<boolean>
  onCancel: () => void
}

/**
 * G-B08: правка строки плана
 * (`PATCH .../implementation-plans/{plan_id}/items/{item_id}`).
 * Доступные DTO-поля: плановые даты, часы, DoD, приоритет (1–5 | null),
 * порядок (≥ 0), основание. Элемент состава (`backlog_item_id`) не меняется.
 */
export function PlanItemEditForm({
  itemId,
  initial,
  pending,
  onSubmit,
  onCancel,
}: PlanItemEditFormProps) {
  const [values, setValues] = useState<PlanItemInput>(initial)
  const idPrefix = `plan-item-${itemId}`

  const update = (field: keyof PlanItemInput, value: string) => {
    setValues((previous) => ({ ...previous, [field]: value }))
  }

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (pending) return
    await onSubmit(values)
  }

  return (
    <form
      aria-label="Редактирование строки плана"
      className="space-y-2 rounded-md border border-line bg-surface-sunken p-2 text-caption text-foreground"
      onSubmit={(event) => {
        void handleSubmit(event)
      }}
    >
      <p className="font-medium">Редактирование строки плана</p>
      <div className="grid gap-2 sm:grid-cols-2">
        <label className="flex flex-col gap-1">
          <span>Плановое начало</span>
          <input
            name="plan_start_date"
            type="date"
            value={values.plan_start_date}
            onChange={(event) => update("plan_start_date", event.target.value)}
            required
            disabled={pending}
            className={FIELD_CLASS}
          />
        </label>
        <label className="flex flex-col gap-1">
          <span>Плановое окончание</span>
          <input
            name="plan_end_date"
            type="date"
            value={values.plan_end_date}
            onChange={(event) => update("plan_end_date", event.target.value)}
            required
            disabled={pending}
            className={FIELD_CLASS}
          />
        </label>
        <label className="flex flex-col gap-1">
          <span>Человеко-часы</span>
          <input
            name="man_hours"
            type="number"
            inputMode="decimal"
            min="0.01"
            step="0.01"
            value={values.man_hours}
            onChange={(event) => update("man_hours", event.target.value)}
            required
            disabled={pending}
            className={FIELD_CLASS}
          />
        </label>
        <label className="flex flex-col gap-1">
          <span>Приоритет (необязательно)</span>
          <select
            name="priority"
            value={values.priority}
            onChange={(event) => update("priority", event.target.value)}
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
            value={values.order_index}
            onChange={(event) => update("order_index", event.target.value)}
            required
            disabled={pending}
            className={FIELD_CLASS}
          />
        </label>
      </div>
      <label className="flex flex-col gap-1">
        <span>Критерии DoD (каждый с новой строки)</span>
        <Textarea
          name="dod_criteria"
          value={values.dod_criteria}
          onChange={(event) => update("dod_criteria", event.target.value)}
          rows={2}
          required
          disabled={pending}
        />
      </label>
      <label
        htmlFor={`${idPrefix}-reason`}
        className="flex flex-col gap-1 font-medium"
      >
        <span>Основание изменения (необязательно)</span>
        <Textarea
          id={`${idPrefix}-reason`}
          name="reason"
          value={values.reason}
          onChange={(event) => update("reason", event.target.value)}
          maxLength={PLAN_REASON_MAX}
          rows={2}
          disabled={pending}
        />
      </label>
      <div className="flex flex-wrap items-center gap-2">
        <Button type="submit" size="sm" disabled={pending}>
          {pending ? "Сохраняю…" : "Сохранить строку"}
        </Button>
        <Button
          type="button"
          size="sm"
          variant="outline"
          disabled={pending}
          onClick={onCancel}
        >
          Отмена
        </Button>
      </div>
    </form>
  )
}
