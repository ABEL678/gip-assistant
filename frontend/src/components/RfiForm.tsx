import { useEffect, useState } from "react"
import {
  type Rfi,
  type RfiProposal,
  type RfiState,
  type RfiUpdate,
  RFI_STATE_LABELS,
} from "@/api/rfiApi"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Label } from "@/components/ui/label"
import { Input } from "@/components/ui/input"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"

type CauseType = "decision" | "goal"

/** Поля тела POST/PATCH RFI — для маппинга 422 `detail[]` по именам (Спека §4.3). */
export type RfiFormField =
  | "title"
  | "rfi_cause_decision_id"
  | "rfi_cause_goal_id"
  | "rfi_due_date"
  | "rfi_state"

interface RfiCauseOptions {
  decisions: { id: string; label: string }[]
  goals: { id: string; label: string }[]
}

interface RfiFormProps {
  initialData?: Rfi | null
  /** Предложение системы: поля подставлены, сохранение утверждает RFI. */
  initialProposal?: RfiProposal | null
  causeOptions: RfiCauseOptions
  onSubmit: (payload: RfiUpdate) => void | Promise<void>
  onCancel: () => void
  submitting?: boolean
  submitLabel?: string
  /** Ошибка уровня запроса (сеть/5xx/доменное правило). */
  serverError?: string | null
  /** Ошибки полей от сервера (422), ключ — имя поля API. */
  fieldErrors?: Partial<Record<RfiFormField, string>>
}

export function RfiForm({
  initialData,
  initialProposal = null,
  causeOptions,
  onSubmit,
  onCancel,
  submitting = false,
  submitLabel,
  serverError = null,
  fieldErrors = {},
}: RfiFormProps) {
  const proposal = initialData ? null : initialProposal
  const [title, setTitle] = useState(
    initialData?.title ?? proposal?.formulation ?? "",
  )
  const [causeType, setCauseType] = useState<CauseType>(
    initialData?.rfi_cause_goal_id || proposal?.reason_goal_id
      ? "goal"
      : "decision",
  )
  const [causeDecisionId, setCauseDecisionId] = useState(
    initialData?.rfi_cause_decision_id ?? proposal?.reason_decision_id ?? "",
  )
  const [causeGoalId, setCauseGoalId] = useState(
    initialData?.rfi_cause_goal_id ?? proposal?.reason_goal_id ?? "",
  )
  const [dueDate, setDueDate] = useState(
    initialData?.rfi_due_date ?? proposal?.rfi_due_date ?? "",
  )
  const [rfiState, setRfiState] = useState<RfiState>(
    initialData?.rfi_state ?? "open",
  )
  const [errors, setErrors] = useState<
    Partial<Record<RfiFormField, string>>
  >({})

  // «Грязные» флаги: в edit в payload попадают только реально изменённые поля.
  const [titleDirty, setTitleDirty] = useState(false)
  const [causeDirty, setCauseDirty] = useState(false)
  const [dueDateDirty, setDueDateDirty] = useState(false)
  const [stateDirty, setStateDirty] = useState(false)

  useEffect(() => {
    if (initialData) {
      setTitle(initialData.title)
      setCauseType(initialData.rfi_cause_goal_id ? "goal" : "decision")
      setCauseDecisionId(initialData.rfi_cause_decision_id ?? "")
      setCauseGoalId(initialData.rfi_cause_goal_id ?? "")
      setDueDate(initialData.rfi_due_date ?? "")
      setRfiState(initialData.rfi_state)
    } else if (initialProposal) {
      setTitle(initialProposal.formulation)
      setCauseType(initialProposal.reason_goal_id ? "goal" : "decision")
      setCauseDecisionId(initialProposal.reason_decision_id ?? "")
      setCauseGoalId(initialProposal.reason_goal_id ?? "")
      setDueDate(initialProposal.rfi_due_date ?? "")
      setRfiState("open")
    }
    setTitleDirty(false)
    setCauseDirty(false)
    setDueDateDirty(false)
    setStateDirty(false)
    setErrors({})
  }, [initialData, initialProposal])

  const causeLocked =
    (initialData?.rfi_cause_decision_id ?? initialData?.rfi_cause_goal_id ?? null) !== null
  const options = causeType === "decision" ? causeOptions.decisions : causeOptions.goals
  const selectedCauseId = causeType === "decision" ? causeDecisionId : causeGoalId
  const dueDateRequired =
    (!!initialData && initialData.rfi_due_date !== null) || !!proposal

  const causeMissing = !initialData && !selectedCauseId
  const dueDateInvalid = dueDateRequired && !dueDate
  const submitDisabled = submitting || !title.trim() || causeMissing || dueDateInvalid

  const errorOf = (field: RfiFormField): string | undefined =>
    errors[field] ?? fieldErrors[field]

  const clearFieldError = (field: RfiFormField) => {
    setErrors((prev) => {
      if (!prev[field]) return prev
      const next = { ...prev }
      delete next[field]
      return next
    })
  }

  const inputProps = (field: RfiFormField) => ({
    "aria-invalid": errorOf(field) ? true : undefined,
    "aria-describedby": errorOf(field) ? `rfi-${field}-error` : undefined,
  })

  const fieldError = (field: RfiFormField) => {
    const message = errorOf(field)
    if (!message) return null
    return (
      <p id={`rfi-${field}-error`} className="text-caption text-destructive">
        {message}
      </p>
    )
  }

  const handleTitleChange = (value: string) => {
    setTitle(value)
    setTitleDirty(value !== (initialData?.title ?? ""))
    clearFieldError("title")
  }

  const handleCauseTypeChange = (value: CauseType) => {
    setCauseType(value)
    const initialValue =
      value === "decision"
        ? (initialData?.rfi_cause_decision_id ?? "")
        : (initialData?.rfi_cause_goal_id ?? "")
    const selectedValue = value === "decision" ? causeDecisionId : causeGoalId
    setCauseDirty(selectedValue !== initialValue)
    clearFieldError(
      value === "decision" ? "rfi_cause_decision_id" : "rfi_cause_goal_id",
    )
  }

  const handleCauseChange = (value: string) => {
    if (causeType === "decision") {
      setCauseDecisionId(value)
      setCauseDirty(value !== (initialData?.rfi_cause_decision_id ?? ""))
      clearFieldError("rfi_cause_decision_id")
    } else {
      setCauseGoalId(value)
      setCauseDirty(value !== (initialData?.rfi_cause_goal_id ?? ""))
      clearFieldError("rfi_cause_goal_id")
    }
  }

  const handleDueDateChange = (value: string) => {
    setDueDate(value)
    setDueDateDirty(value !== (initialData?.rfi_due_date ?? ""))
    clearFieldError("rfi_due_date")
  }

  const handleStateChange = (value: string) => {
    const next = value as RfiState
    setRfiState(next)
    setStateDirty(next !== (initialData?.rfi_state ?? "open"))
    clearFieldError("rfi_state")
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (submitDisabled) return

    if (!initialData) {
      const payload: RfiUpdate = {
        title: title.trim(),
        rfi_state: rfiState,
      }
      if (dueDate) payload.rfi_due_date = dueDate
      if (causeType === "decision") {
        payload.rfi_cause_decision_id = causeDecisionId
      } else {
        payload.rfi_cause_goal_id = causeGoalId
      }
      await onSubmit(payload)
      return
    }

    const payload: RfiUpdate = {}
    if (titleDirty) payload.title = title.trim()
    if (causeDirty) {
      if (causeType === "decision") {
        payload.rfi_cause_decision_id = causeDecisionId
      } else {
        payload.rfi_cause_goal_id = causeGoalId
      }
    }
    if (dueDateDirty && dueDate) payload.rfi_due_date = dueDate
    if (stateDirty) payload.rfi_state = rfiState
    await onSubmit(payload)
  }

  const label =
    submitLabel ?? (initialData ? "Сохранить" : proposal ? "Утвердить RFI" : "Создать")

  return (
    <form onSubmit={handleSubmit} noValidate className="space-y-4">
      {serverError ? (
        <Alert variant="destructive">
          <AlertDescription>{serverError}</AlertDescription>
        </Alert>
      ) : null}

      <div className="space-y-2">
        <Label htmlFor="rfi-title">Заголовок (обязательно)</Label>
        <Input
          id="rfi-title"
          value={title}
          onChange={(e) => handleTitleChange(e.target.value)}
          placeholder="Краткая формулировка запроса"
          maxLength={1000}
          required
          {...inputProps("title")}
        />
        {fieldError("title")}
      </div>

      <div className="space-y-2">
        <Label htmlFor="rfi-cause-type">Тип причины</Label>
        <Select
          value={causeType}
          onValueChange={(v) => handleCauseTypeChange(v as CauseType)}
          disabled={causeLocked}
        >
          <SelectTrigger id="rfi-cause-type">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="decision">Решение</SelectItem>
            <SelectItem value="goal">Цель</SelectItem>
          </SelectContent>
        </Select>
        {causeLocked && (
          <p className="text-caption text-muted-foreground">
            Тип причины нельзя изменить: он задан у RFI
          </p>
        )}
      </div>

      <div className="space-y-2">
        <Label htmlFor="rfi-cause">Причина (обязательно)</Label>
        <Select
          value={selectedCauseId}
          onValueChange={handleCauseChange}
          disabled={options.length === 0}
        >
          <SelectTrigger
            id="rfi-cause"
            {...inputProps(
              causeType === "decision"
                ? "rfi_cause_decision_id"
                : "rfi_cause_goal_id",
            )}
          >
            <SelectValue
              placeholder={
                causeType === "decision" ? "Выберите решение" : "Выберите цель"
              }
            />
          </SelectTrigger>
          <SelectContent>
            {options.map((option) => (
              <SelectItem key={option.id} value={option.id}>
                {option.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        {options.length === 0 && (
          <p className="text-caption text-muted-foreground">
            {causeType === "decision"
              ? "Нет доступных решений"
              : "Нет доступных целей"}
          </p>
        )}
        {fieldError("rfi_cause_decision_id")}
        {fieldError("rfi_cause_goal_id")}
      </div>

      <div className="space-y-2">
        <Label htmlFor="rfi-due-date">
          Срок RFI{proposal ? " (обязательно)" : ""}
        </Label>
        <Input
          id="rfi-due-date"
          type="date"
          value={dueDate}
          onChange={(e) => handleDueDateChange(e.target.value)}
          {...inputProps("rfi_due_date")}
        />
        {dueDateRequired && (
          <p className="text-caption text-muted-foreground">
            Срок можно изменить, но не очистить
          </p>
        )}
        {fieldError("rfi_due_date")}
      </div>

      <div className="space-y-2">
        <Label htmlFor="rfi-state">Состояние</Label>
        <Select value={rfiState} onValueChange={handleStateChange}>
          <SelectTrigger id="rfi-state" className="w-full" {...inputProps("rfi_state")}>
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {Object.entries(RFI_STATE_LABELS).map(([value, stateLabel]) => (
              <SelectItem key={value} value={value}>
                {stateLabel}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        {fieldError("rfi_state")}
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
        <Button type="submit" disabled={submitDisabled}>
          {submitting ? "Сохранение…" : label}
        </Button>
      </div>
    </form>
  )
}
