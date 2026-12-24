import { useState, type FormEvent } from "react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import { MANAGEMENT_DECISION_BASIS_LABELS } from "@/lib/managementActions"
import {
  DECISION_BASIS_REF_MAX,
  DECISION_FORMULATION_MAX,
  DECISION_RATIONALE_MAX,
  DECISION_REASON_MAX,
  type DecisionDraftInput,
} from "@/lib/gipDecisionForms"

const BASIS_OPTIONS = ["bi_slice", "rule", "llm_proposal"] as const
const FIELD_CLASS =
  "h-ctl-sm rounded-md border border-input bg-background px-2 text-foreground focus-visible:outline-none focus-visible:shadow-ring disabled:opacity-50"

interface DecisionDraftFormProps {
  mode: "create" | "edit"
  initial: DecisionDraftInput
  pending: boolean
  /** Возвращает `true`, если форма должна закрыться (успех/нет изменений). */
  onSubmit: (values: DecisionDraftInput) => Promise<boolean>
  onCancel: () => void
}

/**
 * G-B08: форма черновика ManagementDecision (`proposed`).
 *
 * Создание: `POST /projects/{project_id}/management-decisions` — поля
 * `release_stage_id` (этап карточки), `formulation`, `basis`, `basis_ref?`,
 * `rationale?`, `reason?`; статус и `proposal_id` не передаются.
 * Правка: `PATCH .../management-decisions/{decision_id}` — только изменённые
 * поля. Проверку и сборку тела делает `gipDecisionForms.ts`, сервер — правда
 * по правам/статусу (403/409 показываются в панели).
 */
export function DecisionDraftForm({
  mode,
  initial,
  pending,
  onSubmit,
  onCancel,
}: DecisionDraftFormProps) {
  const [values, setValues] = useState<DecisionDraftInput>(initial)
  const idPrefix = `decision-draft-${mode}`

  const update = (field: keyof DecisionDraftInput, value: string) => {
    setValues((previous) => ({ ...previous, [field]: value }))
  }

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (pending) return
    await onSubmit(values)
  }

  return (
    <form
      aria-label={
        mode === "create"
          ? "Новый черновик решения"
          : "Редактирование черновика решения"
      }
      className="space-y-2 rounded-md border border-line bg-surface-sunken p-2.5 text-caption text-foreground"
      onSubmit={(event) => {
        void handleSubmit(event)
      }}
    >
      <p className="font-medium">
        {mode === "create"
          ? "Новый черновик решения"
          : "Редактирование черновика решения"}
      </p>

      <div className="space-y-1">
        <label htmlFor={`${idPrefix}-formulation`} className="block font-medium">
          Формулировка решения
        </label>
        <Textarea
          id={`${idPrefix}-formulation`}
          name="formulation"
          value={values.formulation}
          onChange={(event) => update("formulation", event.target.value)}
          maxLength={DECISION_FORMULATION_MAX}
          rows={2}
          required
          disabled={pending}
          aria-describedby={`${idPrefix}-formulation-hint`}
        />
        <p
          id={`${idPrefix}-formulation-hint`}
          className="text-muted-foreground"
        >
          От 10 до {DECISION_FORMULATION_MAX} символов.
        </p>
      </div>

      <div className="grid gap-2 sm:grid-cols-2">
        <label className="flex flex-col gap-1">
          <span>Основание решения</span>
          <select
            name="basis"
            value={values.basis}
            onChange={(event) => update("basis", event.target.value)}
            required
            disabled={pending}
            className={FIELD_CLASS}
          >
            <option value="">— выберите —</option>
            {BASIS_OPTIONS.map((basis) => (
              <option key={basis} value={basis}>
                {MANAGEMENT_DECISION_BASIS_LABELS[basis]}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1">
          <span>Ссылка на основание (необязательно)</span>
          <Input
            name="basis_ref"
            value={values.basis_ref}
            onChange={(event) => update("basis_ref", event.target.value)}
            maxLength={DECISION_BASIS_REF_MAX}
            disabled={pending}
          />
        </label>
      </div>

      <div className="space-y-1">
        <label htmlFor={`${idPrefix}-rationale`} className="block font-medium">
          Обоснование (необязательно)
        </label>
        <Textarea
          id={`${idPrefix}-rationale`}
          name="rationale"
          value={values.rationale}
          onChange={(event) => update("rationale", event.target.value)}
          maxLength={DECISION_RATIONALE_MAX}
          rows={3}
          disabled={pending}
        />
        <p className="text-muted-foreground">
          До {DECISION_RATIONALE_MAX} символов.
        </p>
      </div>

      <div className="space-y-1">
        <label htmlFor={`${idPrefix}-reason`} className="block font-medium">
          {mode === "create"
            ? "Основание создания (необязательно)"
            : "Комментарий к изменению (необязательно)"}
        </label>
        <Textarea
          id={`${idPrefix}-reason`}
          name="reason"
          value={values.reason}
          onChange={(event) => update("reason", event.target.value)}
          maxLength={DECISION_REASON_MAX}
          rows={2}
          disabled={pending}
        />
        <p className="text-muted-foreground">
          До {DECISION_REASON_MAX} символов. Попадает в журнал решений.
        </p>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <Button type="submit" size="sm" disabled={pending}>
          {pending
            ? "Сохраняю…"
            : mode === "create"
              ? "Создать черновик"
              : "Сохранить черновик"}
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
