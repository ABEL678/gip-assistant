import { useEffect, useState, type ReactNode } from "react"
import {
  type GoalCreate,
  type GoalUpdate,
  type GoalState,
  type VerificationStatus,
} from "@/api/goalApi"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { StatusBadge } from "@/components/StatusBadge"
import { Textarea } from "@/components/ui/textarea"
import { VERIFICATION_STATUS_TONE } from "@/lib/statusTones"
import {
  CircleCheck,
  CircleDashed,
  CircleX,
  Clock,
  TriangleAlert,
} from "lucide-react"

/** Поля тела POST/PATCH цели — для маппинга 422 `detail[]` по именам (Спека §4.3). */
export type GoalFormField =
  | "formulation"
  | "deadline"
  | "priority"
  | "state"
  | "premise_ids"
  | "field_schema"

const STATES: { value: GoalState; label: string }[] = [
  { value: "plan", label: "В плане" },
  { value: "in_progress", label: "В работе" },
  { value: "achieved", label: "Достигнута" },
  { value: "cancelled", label: "Отменена" },
]

const PRIORITIES = [1, 2, 3, 4, 5]

const VERIFICATION_LABELS: Record<VerificationStatus, string> = {
  confirmed: "Подтверждена",
  requires_check: "Требуется проверка",
  no_data: "Нет данных",
  not_confirmed: "Не подтверждена",
  changed_silently: "Изменено молча",
}

const VERIFICATION_ICONS: Record<VerificationStatus, ReactNode> = {
  confirmed: <CircleCheck />,
  requires_check: <Clock />,
  no_data: <CircleDashed />,
  not_confirmed: <CircleX />,
  changed_silently: <TriangleAlert />,
}

interface GoalFormProps {
  initialData?: GoalCreate | GoalUpdate
  premiseNames?: Map<string, string>
  onSubmit: (data: GoalCreate | GoalUpdate) => void | Promise<void>
  onCancel: () => void
  submitLabel?: string
  /** Идёт сохранение — блокируем двойной сабмит. */
  submitting?: boolean
  /** Ошибка уровня запроса (сеть/5xx/доменное правило). */
  serverError?: string | null
  /** Ошибки полей от сервера (422), ключ — имя поля API. */
  fieldErrors?: Partial<Record<GoalFormField, string>>
}

function parseJsonObject(value: string): Record<string, unknown> | null {
  try {
    const parsed: unknown = JSON.parse(value)
    if (parsed === null || typeof parsed !== "object" || Array.isArray(parsed)) {
      return null
    }
    return parsed as Record<string, unknown>
  } catch {
    return null
  }
}

function toISODate(v: string): string | null {
  if (!v) return null
  if (/^\d{4}-\d{2}-\d{2}$/.test(v)) return v
  const m = v.match(/^(\d{1,2})[./](\d{1,2})[./](\d{4})$/)
  if (m) {
    const [, day, month, year] = m
    return `${year}-${month.padStart(2, "0")}-${day.padStart(2, "0")}`
  }
  return v
}

export function GoalForm({
  initialData,
  premiseNames = new Map(),
  onSubmit,
  onCancel,
  submitLabel = "Сохранить",
  submitting = false,
  serverError = null,
  fieldErrors = {},
}: GoalFormProps) {
  const [formulation, setFormulation] = useState(initialData?.formulation ?? "")
  const [deadline, setDeadline] = useState(initialData?.deadline ?? "")
  // Пустая строка — приоритета нет (в API уходит null): у предложения
  // системы `priority` может быть null, и форма не должна молча ставить 1.
  const [priority, setPriority] = useState(initialData?.priority?.toString() ?? "")
  const [state, setState] = useState<GoalState>(initialData?.state ?? "plan")
  const [selectedPremises, setSelectedPremises] = useState<string[]>(
    initialData?.premise_ids ?? [],
  )
  const [schemaJson, setSchemaJson] = useState(() => {
    const fs = initialData?.field_schema
    return fs ? JSON.stringify(fs, null, 2) : ""
  })
  const [errors, setErrors] = useState<Partial<Record<GoalFormField, string>>>({})
  const verificationStatus = (
    initialData as Record<string, unknown> | undefined
  )?.verification_status as VerificationStatus | undefined

  // Sync state when initialData changes (edit mode)
  useEffect(() => {
    if (initialData) {
      setFormulation(initialData.formulation ?? "")
      setDeadline(initialData.deadline ?? "")
      setPriority(initialData.priority?.toString() ?? "")
      setState(initialData.state ?? "plan")
      setSelectedPremises(initialData.premise_ids ?? [])
      setSchemaJson(
        initialData.field_schema
          ? JSON.stringify(initialData.field_schema, null, 2)
          : "",
      )
    }
  }, [initialData])

  const errorOf = (field: GoalFormField): string | undefined =>
    errors[field] ?? fieldErrors[field]

  const clearFieldError = (field: GoalFormField) => {
    setErrors((prev) => {
      if (!prev[field]) return prev
      const next = { ...prev }
      delete next[field]
      return next
    })
  }

  const inputProps = (field: GoalFormField) => ({
    "aria-invalid": errorOf(field) ? true : undefined,
    "aria-describedby": errorOf(field) ? `goal-${field}-error` : undefined,
  })

  const fieldError = (field: GoalFormField) => {
    const message = errorOf(field)
    if (!message) return null
    return (
      <p id={`goal-${field}-error`} className="text-caption text-destructive">
        {message}
      </p>
    )
  }

  const togglePremise = (premiseId: string) => {
    setSelectedPremises((prev) =>
      prev.includes(premiseId)
        ? prev.filter((id) => id !== premiseId)
        : [...prev, premiseId],
    )
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (submitting) return

    const nextErrors: Partial<Record<GoalFormField, string>> = {}
    if (!formulation.trim()) {
      nextErrors.formulation = "Укажите формулировку цели"
    }

    let parsedSchema: Record<string, unknown> | undefined
    if (schemaJson.trim()) {
      const parsed = parseJsonObject(schemaJson)
      if (!parsed) {
        nextErrors.field_schema =
          "Невалидный JSON в поле «Schema» — ожидается объект {...}"
      } else {
        parsedSchema = parsed
      }
    }

    setErrors(nextErrors)
    if (Object.keys(nextErrors).length > 0) return

    await onSubmit({
      formulation: formulation.trim(),
      deadline: toISODate(deadline),
      priority: priority ? Number(priority) : null,
      state,
      premise_ids: selectedPremises,
      field_schema: parsedSchema,
    } as GoalCreate | GoalUpdate)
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
        <Input
          id="formulation"
          value={formulation}
          onChange={(e) => {
            setFormulation(e.target.value)
            clearFieldError("formulation")
          }}
          placeholder="Что нужно достичь"
          required
          {...inputProps("formulation")}
        />
        {fieldError("formulation")}
      </div>

      <div className="space-y-2">
        <Label htmlFor="deadline">Срок</Label>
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

      <div className="grid grid-cols-2 gap-4">
        <div className="space-y-2">
          <Label htmlFor="priority">Приоритет</Label>
          <Select
            value={priority || "none"}
            onValueChange={(v) => {
              setPriority(v === "none" ? "" : v)
              clearFieldError("priority")
            }}
          >
            <SelectTrigger id="priority" className="w-full" {...inputProps("priority")}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="none">Нет данных</SelectItem>
              {PRIORITIES.map((p) => (
                <SelectItem key={p} value={p.toString()}>
                  {p}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          {fieldError("priority")}
        </div>

        <div className="space-y-2">
          <Label htmlFor="state">Состояние</Label>
          <Select
            value={state}
            onValueChange={(v) => {
              setState(v as GoalState)
              clearFieldError("state")
            }}
          >
            <SelectTrigger id="state" className="w-full" {...inputProps("state")}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {STATES.map((s) => (
                <SelectItem key={s.value} value={s.value}>
                  {s.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          {fieldError("state")}
        </div>
      </div>

      <div className="space-y-2">
        <Label>Связанные вводные</Label>
        <div className="flex max-h-32 flex-wrap gap-2 overflow-y-auto rounded-md border border-line p-2">
          {Array.from(premiseNames.entries()).map(([id, name]) => {
            const selected = selectedPremises.includes(id)
            return (
              <button
                key={id}
                type="button"
                aria-pressed={selected}
                disabled={submitting}
                onClick={() => togglePremise(id)}
                className={
                  selected
                    ? "rounded-md border border-primary bg-primary px-2 py-1 text-sm text-primary-foreground transition-colors focus-visible:outline-none focus-visible:shadow-ring"
                    : "rounded-md border border-line bg-background px-2 py-1 text-sm transition-colors hover:bg-muted focus-visible:outline-none focus-visible:shadow-ring"
                }
              >
                {name}
              </button>
            )
          })}
          {premiseNames.size === 0 && (
            <span className="text-sm text-muted-foreground">
              Вводных пока нет — сначала добавьте вводные
            </span>
          )}
        </div>
        {fieldError("premise_ids")}
      </div>

      <div className="space-y-2">
        <Label>Статус проверки</Label>
        <div className="flex flex-wrap items-center gap-2">
          {verificationStatus ? (
            <StatusBadge
              tone={VERIFICATION_STATUS_TONE[verificationStatus]}
              icon={VERIFICATION_ICONS[verificationStatus]}
              label={VERIFICATION_LABELS[verificationStatus] ?? verificationStatus}
            />
          ) : (
            <span className="text-sm text-muted-foreground">Не проверена</span>
          )}
          <span className="text-caption text-muted-foreground">
            Статус назначает проверка по вводным, не эта форма.
          </span>
        </div>
      </div>

      <div className="space-y-2">
        <Label htmlFor="schema">Schema (JSON, опционально)</Label>
        <Textarea
          id="schema"
          value={schemaJson}
          onChange={(e) => {
            setSchemaJson(e.target.value)
            clearFieldError("field_schema")
          }}
          placeholder='{"deadline": "date"}'
          className="min-h-16 font-mono"
          {...inputProps("field_schema")}
        />
        {fieldError("field_schema")}
      </div>

      <div className="flex justify-end gap-2 pt-2">
        <Button type="button" variant="outline" onClick={onCancel} disabled={submitting}>
          Отмена
        </Button>
        <Button type="submit" disabled={submitting || !formulation.trim()}>
          {submitting ? "Сохранение…" : submitLabel}
        </Button>
      </div>
    </form>
  )
}
