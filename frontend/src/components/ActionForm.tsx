import { useEffect, useState } from "react"
import {
  type ActionCreate,
  type ActionUpdate,
  type ActionState,
  ACTION_STATE_LABELS,
} from "@/api/actionApi"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Label } from "@/components/ui/label"
import { Textarea } from "@/components/ui/textarea"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Input } from "@/components/ui/input"

/** Поля тела POST/PATCH действия — для маппинга 422 `detail[]` по именам (Спека §4.3). */
export type ActionFormField =
  | "formulation"
  | "measurable_result"
  | "deadline"
  | "state"
  | "task_id"

const STATES: ActionState[] = [
  "plan",
  "in_progress",
  "done",
  "overdue",
  "cancelled",
]

interface ActionFormProps {
  initialData?: ActionCreate | ActionUpdate
  projectId: string
  onSubmit: (data: ActionCreate | ActionUpdate) => void | Promise<void>
  onCancel: () => void
  submitLabel?: string
  prefillTaskId?: string
  /** Идёт сохранение — блокируем двойной сабмит. */
  submitting?: boolean
  /** Ошибка уровня запроса (сеть/5xx/доменное правило). */
  serverError?: string | null
  /** Ошибки полей от сервера (422), ключ — имя поля API. */
  fieldErrors?: Partial<Record<ActionFormField, string>>
}

export function ActionForm({
  initialData,
  projectId: _projectId,
  onSubmit,
  onCancel,
  submitLabel = "Сохранить",
  prefillTaskId,
  submitting = false,
  serverError = null,
  fieldErrors = {},
}: ActionFormProps) {
  const [formulation, setFormulation] = useState(
    initialData?.formulation ?? "",
  )
  const [measurableResult, setMeasurableResult] = useState(
    initialData?.measurable_result ?? "",
  )
  const [deadline, setDeadline] = useState(
    initialData?.deadline ?? "",
  )
  const [state, setState] = useState<ActionState>(
    initialData?.state ?? "plan",
  )
  const [taskId] = useState<string | null>(
    initialData?.task_id ?? prefillTaskId ?? null,
  )
  const [errors, setErrors] = useState<
    Partial<Record<ActionFormField, string>>
  >({})

  // Sync state when initialData changes (edit mode)
  useEffect(() => {
    if (initialData) {
      setFormulation(initialData.formulation ?? "")
      setMeasurableResult(initialData.measurable_result ?? "")
      setDeadline(initialData.deadline ?? "")
      setState(initialData.state ?? "plan")
    }
  }, [initialData])

  const errorOf = (field: ActionFormField): string | undefined =>
    errors[field] ?? fieldErrors[field]

  const clearFieldError = (field: ActionFormField) => {
    setErrors((prev) => {
      if (!prev[field]) return prev
      const next = { ...prev }
      delete next[field]
      return next
    })
  }

  const inputProps = (field: ActionFormField) => ({
    "aria-invalid": errorOf(field) ? true : undefined,
    "aria-describedby": errorOf(field) ? `action-${field}-error` : undefined,
  })

  const fieldError = (field: ActionFormField) => {
    const message = errorOf(field)
    if (!message) return null
    return (
      <p id={`action-${field}-error`} className="text-caption text-destructive">
        {message}
      </p>
    )
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (submitting) return

    if (!formulation.trim()) {
      setErrors({ formulation: "Укажите формулировку действия" })
      return
    }
    setErrors({})

    await onSubmit({
      formulation: formulation.trim(),
      measurable_result: measurableResult || null,
      deadline: deadline || null,
      state,
      task_id: taskId,
    })
  }

  return (
    <form onSubmit={handleSubmit} noValidate className="space-y-4">
      {serverError ? (
        <Alert variant="destructive">
          <AlertDescription>{serverError}</AlertDescription>
        </Alert>
      ) : null}

      <div className="space-y-2">
        <Label htmlFor="formulation">Формулировка (обязательно)</Label>
        <Textarea
          id="formulation"
          value={formulation}
          onChange={(e) => {
            setFormulation(e.target.value)
            clearFieldError("formulation")
          }}
          placeholder="Краткая формулировка действия"
          required
          className="min-h-[100px]"
          {...inputProps("formulation")}
        />
        {fieldError("formulation")}
      </div>

      <div className="space-y-2">
        <Label htmlFor="measurable_result">Измеримый результат</Label>
        <Textarea
          id="measurable_result"
          value={measurableResult}
          onChange={(e) => {
            setMeasurableResult(e.target.value)
            clearFieldError("measurable_result")
          }}
          placeholder="Как будет измеряться результат?"
          className="min-h-[80px]"
          {...inputProps("measurable_result")}
        />
        {fieldError("measurable_result")}
      </div>

      <div className="space-y-2">
        <Label htmlFor="deadline">Дедлайн</Label>
        <Input
          id="deadline"
          type="date"
          value={deadline}
          onChange={(e) => {
            setDeadline(e.target.value)
            clearFieldError("deadline")
          }}
          {...inputProps("deadline")}
        />
        {fieldError("deadline")}
      </div>

      <div className="space-y-2">
        <Label htmlFor="state">Состояние</Label>
        <Select
          value={state}
          onValueChange={(v) => {
            setState(v as ActionState)
            clearFieldError("state")
          }}
        >
          <SelectTrigger id="state" className="w-full" {...inputProps("state")}>
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {STATES.map((value) => (
              <SelectItem key={value} value={value}>
                {ACTION_STATE_LABELS[value]}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        {fieldError("state")}
      </div>

      <div className="flex justify-end gap-2 pt-2">
        <Button
          type="button"
          variant="outline"
          onClick={onCancel}
          disabled={submitting}
        >
          Отмена
        </Button>
        <Button
          type="submit"
          disabled={submitting || !formulation.trim()}
        >
          {submitting ? "Сохранение…" : submitLabel}
        </Button>
      </div>
    </form>
  )
}
