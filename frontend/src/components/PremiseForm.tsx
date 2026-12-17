import type { ReactElement } from "react"
import { useForm, useWatch } from "react-hook-form"
import { zodResolver } from "@hookform/resolvers/zod"
import {
  type PremiseCategory,
  type PremiseCreate,
  type PremiseUpdate,
} from "@/api/premiseApi"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import {
  Form,
  FormControl,
  FormField,
  FormItem,
  FormLabel,
  FormMessage,
  useFormField,
} from "@/components/ui/form"
import { Input } from "@/components/ui/input"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Textarea } from "@/components/ui/textarea"
import { parseJsonObject, toISODate } from "@/lib/validation/common"
import {
  PREMISE_CATEGORIES,
  type PremiseFormValues,
  premiseFormDefaults,
  premiseFormSchema,
} from "@/lib/validation/premise"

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

const CATEGORY_LABELS: Record<PremiseCategory, string> = {
  contract: "Договор",
  tz: "ТЗ",
  customer_requirement: "Требование заказчика",
  source_data: "Исходные данные",
  norm: "Нормативные документы",
  npa: "НПА",
  bureaucracy: "Гос. бюрократия",
  internal: "Внутренние причины",
}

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

/**
 * Контрол поля: `aria-invalid`/`aria-describedby` учитывают и ошибку zod
 * (RHF), и ошибку поля от сервера (422) — как в ручных формах до RHF.
 */
function FieldControl({
  serverError,
  children,
}: {
  serverError?: string
  children: ReactElement
}) {
  const { error, formDescriptionId, formMessageId } = useFormField()
  const hasError = Boolean(error) || Boolean(serverError)
  return (
    <FormControl
      aria-invalid={hasError}
      aria-describedby={
        hasError ? `${formDescriptionId} ${formMessageId}` : formDescriptionId
      }
    >
      {children}
    </FormControl>
  )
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
  const form = useForm<PremiseFormValues>({
    resolver: zodResolver(premiseFormSchema),
    // Страница монтирует форму по `key` записи — синхронизация эффектом не нужна.
    defaultValues: premiseFormDefaults(initialData),
  })
  const busy = submitting || form.formState.isSubmitting
  const category = useWatch({ control: form.control, name: "category" })
  const name = useWatch({ control: form.control, name: "name" })

  const handleSubmit = async (values: PremiseFormValues) => {
    if (submitting) return

    // JSON уже проверен схемой: пустая строка → {}, иначе объект {...}.
    const parsedData = values.data.trim()
      ? (parseJsonObject(values.data) ?? {})
      : {}
    const dataPayload: Record<string, unknown> = { ...parsedData }
    if (values.category === "contract" && values.deadline) {
      dataPayload.deadline = toISODate(values.deadline)
    } else if (values.category !== "contract") {
      delete dataPayload.deadline
    }
    const parsedSchema = values.field_schema.trim()
      ? (parseJsonObject(values.field_schema) ?? undefined)
      : undefined

    await onSubmit({
      category: values.category,
      name: values.name.trim(),
      source: values.source || null,
      date: toISODate(values.date),
      actual: values.actual,
      mandatory: values.mandatory,
      link: values.link || null,
      valid_until: toISODate(values.valid_until),
      data: dataPayload,
      field_schema: parsedSchema,
    })
  }

  return (
    <Form {...form}>
      <form
        onSubmit={form.handleSubmit(handleSubmit)}
        noValidate
        className="space-y-4"
      >
        {serverError ? (
          <Alert variant="destructive">
            <AlertDescription>{serverError}</AlertDescription>
          </Alert>
        ) : null}

        <FormField
          control={form.control}
          name="category"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Категория (обязательно)</FormLabel>
              <Select value={field.value} onValueChange={field.onChange}>
                <FieldControl serverError={fieldErrors.category}>
                  <SelectTrigger className="w-full">
                    <SelectValue />
                  </SelectTrigger>
                </FieldControl>
                <SelectContent>
                  {PREMISE_CATEGORIES.map((value) => (
                    <SelectItem key={value} value={value}>
                      {CATEGORY_LABELS[value]}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <FormMessage>{fieldErrors.category}</FormMessage>
            </FormItem>
          )}
        />

        <FormField
          control={form.control}
          name="name"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Название (обязательно)</FormLabel>
              <FieldControl serverError={fieldErrors.name}>
                <Input
                  placeholder="Краткое название вводной"
                  required
                  {...field}
                />
              </FieldControl>
              <FormMessage>{fieldErrors.name}</FormMessage>
            </FormItem>
          )}
        />

        <FormField
          control={form.control}
          name="source"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Источник</FormLabel>
              <FieldControl serverError={fieldErrors.source}>
                <Input placeholder="Откуда пришла" {...field} />
              </FieldControl>
              <p className="text-caption text-muted-foreground">
                Если источник не указать, карточка покажет предупреждение —
                сохранить вводную это не помешает.
              </p>
              <FormMessage>{fieldErrors.source}</FormMessage>
            </FormItem>
          )}
        />

        <FormField
          control={form.control}
          name="date"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Дата вступления</FormLabel>
              <FieldControl serverError={fieldErrors.date}>
                <Input type="date" {...field} />
              </FieldControl>
              <FormMessage>{fieldErrors.date}</FormMessage>
            </FormItem>
          )}
        />

        <FormField
          control={form.control}
          name="actual"
          render={({ field }) => (
            <FormItem>
              <div className="flex items-center justify-between gap-2">
                <FormLabel>Актуальна</FormLabel>
                <FieldControl serverError={fieldErrors.actual}>
                  <Checkbox
                    checked={field.value}
                    onCheckedChange={(checked) =>
                      field.onChange(checked === true)
                    }
                  />
                </FieldControl>
              </div>
              <FormMessage>{fieldErrors.actual}</FormMessage>
            </FormItem>
          )}
        />

        <FormField
          control={form.control}
          name="mandatory"
          render={({ field }) => (
            <FormItem>
              <div className="flex items-center justify-between gap-2">
                <FormLabel>Обязательна</FormLabel>
                <FieldControl serverError={fieldErrors.mandatory}>
                  <Checkbox
                    checked={field.value}
                    onCheckedChange={(checked) =>
                      field.onChange(checked === true)
                    }
                  />
                </FieldControl>
              </div>
              <FormMessage>{fieldErrors.mandatory}</FormMessage>
            </FormItem>
          )}
        />

        <FormField
          control={form.control}
          name="link"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Ссылка на документ</FormLabel>
              <FieldControl serverError={fieldErrors.link}>
                <Input
                  type="url"
                  placeholder="https://..."
                  {...field}
                />
              </FieldControl>
              <FormMessage>{fieldErrors.link}</FormMessage>
            </FormItem>
          )}
        />

        <FormField
          control={form.control}
          name="valid_until"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Действует до</FormLabel>
              <FieldControl serverError={fieldErrors.valid_until}>
                <Input type="date" {...field} />
              </FieldControl>
              <FormMessage>{fieldErrors.valid_until}</FormMessage>
            </FormItem>
          )}
        />

        {category === "contract" && (
          <FormField
            control={form.control}
            name="deadline"
            render={({ field }) => (
              <FormItem>
                <FormLabel>Срок сдачи</FormLabel>
                <FormControl>
                  <Input type="date" placeholder="2026-12-31" {...field} />
                </FormControl>
                <FormMessage />
              </FormItem>
            )}
          />
        )}

        <FormField
          control={form.control}
          name="data"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Данные (JSON)</FormLabel>
              <FieldControl serverError={fieldErrors.data}>
                <Textarea
                  placeholder='{"deadline": {"value": "2026-12-01", "owner": "contract", "source": "Договор №1"}}'
                  className="min-h-20 font-mono"
                  {...field}
                />
              </FieldControl>
              <FormMessage>{fieldErrors.data}</FormMessage>
            </FormItem>
          )}
        />

        <FormField
          control={form.control}
          name="field_schema"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Schema (JSON, опционально)</FormLabel>
              <FieldControl serverError={fieldErrors.field_schema}>
                <Textarea
                  placeholder='{"deadline": "date"}'
                  className="min-h-16 font-mono"
                  {...field}
                />
              </FieldControl>
              <FormMessage>{fieldErrors.field_schema}</FormMessage>
            </FormItem>
          )}
        />

        <div className="flex justify-end gap-2 pt-2">
          <Button
            type="button"
            variant="outline"
            onClick={onCancel}
            disabled={busy}
          >
            Отмена
          </Button>
          <Button type="submit" disabled={busy || !name.trim()}>
            {submitting ? "Сохранение…" : submitLabel}
          </Button>
        </div>
      </form>
    </Form>
  )
}
