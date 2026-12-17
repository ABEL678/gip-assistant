import { useState, useEffect } from "react"
import {
  type PremiseCreate,
  type PremiseUpdate,
  type PremiseCategory,
} from "@/api/premiseApi"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Textarea } from "@/components/ui/textarea"

/** Поля тела POST/PATCH вводной — для маппинга 422 `detail[]` по именам (Спека §4.3). */
export type PremiseFormField =
  | "category"
  | "name"
  | "source"
  | "date"
  | "actual"
  | "mandatory"
  | "link"
  | "valid_until"
  | "data"
  | "field_schema"

const CATEGORIES: { value: PremiseCategory; label: string }[] = [
  { value: "contract", label: "Договор" },
  { value: "tz", label: "ТЗ" },
  { value: "customer_requirement", label: "Требование заказчика" },
  { value: "source_data", label: "Исходные данные" },
  { value: "norm", label: "Нормативные документы" },
  { value: "npa", label: "НПА" },
  { value: "bureaucracy", label: "Гос. бюрократия" },
  { value: "internal", label: "Внутренние причины" },
]

interface PremiseFormProps {
  initialData?: PremiseCreate | PremiseUpdate
  onSubmit: (data: PremiseCreate | PremiseUpdate) => void | Promise<void>
  onCancel: () => void
  submitLabel?: string
  /** Идёт сохранение — блокируем двойной сабмит и закрытие формы. */
  submitting?: boolean
  /** Ошибка уровня запроса (сеть/5xx/доменное правило). */
  serverError?: string | null
  /** Ошибки полей от сервера (422), ключ — имя поля API. */
  fieldErrors?: Partial<Record<PremiseFormField, string>>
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

export function PremiseForm({
  initialData,
  onSubmit,
  onCancel,
  submitLabel = "Сохранить",
  submitting = false,
  serverError = null,
  fieldErrors = {},
}: PremiseFormProps) {
  const [name, setName] = useState(initialData?.name ?? "")
  const [category, setCategory] = useState<PremiseCategory>(
    initialData?.category ?? "contract",
  )
  const [source, setSource] = useState(initialData?.source ?? "")
  const [date, setDate] = useState(initialData?.date ?? "")
  const [actual, setActual] = useState(initialData?.actual ?? true)
  const [mandatory, setMandatory] = useState(initialData?.mandatory ?? true)
  const [link, setLink] = useState(initialData?.link ?? "")
  const [validUntil, setValidUntil] = useState(initialData?.valid_until ?? "")
  const initialDeadline = (
    initialData?.data as Record<string, unknown> | undefined
  )?.deadline
  const [deadline, setDeadline] = useState<string | null>(
    typeof initialDeadline === "string" ? initialDeadline : null,
  )
  const [dataJson, setDataJson] = useState(() =>
    initialData?.data ? JSON.stringify(initialData.data, null, 2) : "",
  )
  const [schemaJson, setSchemaJson] = useState(() =>
    initialData?.field_schema ? JSON.stringify(initialData.field_schema, null, 2) : "",
  )
  const [errors, setErrors] = useState<Partial<Record<PremiseFormField, string>>>({})

  // Sync state when initialData changes (edit mode)
  useEffect(() => {
    if (initialData) {
      setName(initialData.name ?? "")
      setCategory(initialData.category ?? "contract")
      setSource(initialData.source ?? "")
      setDate(initialData.date ?? "")
      setActual(initialData.actual ?? true)
      setMandatory(initialData.mandatory ?? true)
      setLink(initialData.link ?? "")
      setValidUntil(initialData.valid_until ?? "")
      setDataJson(initialData.data ? JSON.stringify(initialData.data, null, 2) : "")
      setSchemaJson(
        initialData.field_schema ? JSON.stringify(initialData.field_schema, null, 2) : "",
      )
      const d = (initialData.data as Record<string, unknown>)?.deadline
      setDeadline(typeof d === "string" ? d : null)
    }
  }, [initialData])

  const errorOf = (field: PremiseFormField): string | undefined =>
    errors[field] ?? fieldErrors[field]

  const clearFieldError = (field: PremiseFormField) => {
    setErrors((prev) => {
      if (!prev[field]) return prev
      const next = { ...prev }
      delete next[field]
      return next
    })
  }

  const inputProps = (field: PremiseFormField) => ({
    "aria-invalid": errorOf(field) ? true : undefined,
    "aria-describedby": errorOf(field) ? `premise-${field}-error` : undefined,
  })

  const fieldError = (field: PremiseFormField) => {
    const message = errorOf(field)
    if (!message) return null
    return (
      <p
        id={`premise-${field}-error`}
        className="text-caption text-destructive"
      >
        {message}
      </p>
    )
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (submitting) return

    const nextErrors: Partial<Record<PremiseFormField, string>> = {}
    if (!name.trim()) {
      nextErrors.name = "Укажите название вводной"
    }

    // Parse data JSON
    let parsedData: Record<string, unknown> = {}
    if (dataJson.trim()) {
      const parsed = parseJsonObject(dataJson)
      if (!parsed) {
        nextErrors.data = "Невалидный JSON в поле «Данные» — ожидается объект {...}"
      } else {
        parsedData = parsed
      }
    }

    // Parse schema JSON (опционально)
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

    // Build data payload for category-specific fields
    const dataPayload: Record<string, unknown> = { ...parsedData }
    if (category === "contract" && deadline) {
      dataPayload.deadline = toISODate(deadline)
    } else if (category !== "contract") {
      delete dataPayload.deadline
    }

    await onSubmit({
      category,
      name: name.trim(),
      source: source || null,
      date: toISODate(date),
      actual,
      mandatory,
      link: link || null,
      valid_until: toISODate(validUntil),
      data: dataPayload,
      field_schema: parsedSchema,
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
        <Label htmlFor="category">Категория (обязательно)</Label>
        <Select
          value={category}
          onValueChange={(v) => {
            setCategory(v as PremiseCategory)
            clearFieldError("category")
          }}
        >
          <SelectTrigger id="category" className="w-full" {...inputProps("category")}>
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {CATEGORIES.map((cat) => (
              <SelectItem key={cat.value} value={cat.value}>
                {cat.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        {fieldError("category")}
      </div>

      <div className="space-y-2">
        <Label htmlFor="name">Название (обязательно)</Label>
        <Input
          id="name"
          value={name}
          onChange={(e) => {
            setName(e.target.value)
            clearFieldError("name")
          }}
          placeholder="Краткое название вводной"
          required
          {...inputProps("name")}
        />
        {fieldError("name")}
      </div>

      <div className="space-y-2">
        <Label htmlFor="source">Источник</Label>
        <Input
          id="source"
          value={source}
          onChange={(e) => {
            setSource(e.target.value)
            clearFieldError("source")
          }}
          placeholder="Откуда пришла"
          {...inputProps("source")}
        />
        <p className="text-caption text-muted-foreground">
          Если источник не указать, карточка покажет предупреждение — сохранить
          вводную это не помешает.
        </p>
        {fieldError("source")}
      </div>

      <div className="space-y-2">
        <Label htmlFor="date">Дата вступления</Label>
        <Input
          id="date"
          type="date"
          value={date}
          onChange={(e) => {
            setDate(e.target.value)
            clearFieldError("date")
          }}
          {...inputProps("date")}
        />
        {fieldError("date")}
      </div>

      <div className="flex items-center justify-between gap-2">
        <Label htmlFor="actual">Актуальна</Label>
        <Checkbox
          id="actual"
          checked={actual}
          onCheckedChange={(checked) => setActual(checked === true)}
        />
      </div>

      <div className="flex items-center justify-between gap-2">
        <Label htmlFor="mandatory">Обязательна</Label>
        <Checkbox
          id="mandatory"
          checked={mandatory}
          onCheckedChange={(checked) => setMandatory(checked === true)}
        />
      </div>

      <div className="space-y-2">
        <Label htmlFor="link">Ссылка на документ</Label>
        <Input
          id="link"
          type="url"
          value={link}
          onChange={(e) => {
            setLink(e.target.value)
            clearFieldError("link")
          }}
          placeholder="https://..."
          {...inputProps("link")}
        />
        {fieldError("link")}
      </div>

      <div className="space-y-2">
        <Label htmlFor="validUntil">Действует до</Label>
        <Input
          id="validUntil"
          type="date"
          value={validUntil}
          onChange={(e) => {
            setValidUntil(e.target.value)
            clearFieldError("valid_until")
          }}
          {...inputProps("valid_until")}
        />
        {fieldError("valid_until")}
      </div>

      {category === "contract" && (
        <div className="space-y-2">
          <Label htmlFor="deadline">Срок сдачи</Label>
          <Input
            id="deadline"
            type="date"
            value={deadline ?? ""}
            onChange={(e) => setDeadline(e.target.value)}
            placeholder="2026-12-31"
          />
        </div>
      )}

      <div className="space-y-2">
        <Label htmlFor="data">Данные (JSON)</Label>
        <Textarea
          id="data"
          value={dataJson}
          onChange={(e) => {
            setDataJson(e.target.value)
            clearFieldError("data")
          }}
          placeholder='{"deadline": {"value": "2026-12-01", "owner": "contract", "source": "Договор №1"}}'
          className="min-h-20 font-mono"
          {...inputProps("data")}
        />
        {fieldError("data")}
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
        <Button type="submit" disabled={submitting || !name.trim()}>
          {submitting ? "Сохранение…" : submitLabel}
        </Button>
      </div>
    </form>
  )
}
