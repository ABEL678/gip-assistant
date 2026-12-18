import type { ReactElement } from "react"
import { useForm } from "react-hook-form"
import { zodResolver } from "@hookform/resolvers/zod"
import { z } from "zod"
import {
  type ProjectStandardCreate,
  type ProjectStandardType,
  type ProjectStandardUpdate,
} from "@/api/projectStandardApi"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import {
  Form,
  FormControl,
  FormField,
  FormItem,
  FormLabel,
  FormMessage,
  useFormField,
} from "@/components/ui/form"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Textarea } from "@/components/ui/textarea"
import {
  jsonObjectField,
  parseJsonObject,
} from "@/lib/validation/common"

/** Типы стандарта в порядке отображения. */
const STANDARD_TYPES = [
  { value: "deadline", label: "Срок" },
  { value: "composition", label: "Состав" },
  { value: "format", label: "Формат" },
] as const satisfies readonly {
  value: ProjectStandardType
  label: string
}[]

/** Значения `ProjectStandardType` в порядке отображения. */
const STANDARD_TYPE_VALUES = [
  "deadline",
  "composition",
  "format",
] as const satisfies readonly ProjectStandardType[]

/**
 * Схема формы стандарта (Спека §4.3): тип обязателен, значение — JSON-объект
 * (DTO `value?: Record<string, unknown>`); пустая строка допустима и даёт `{}`.
 */
const projectStandardFormSchema = z.object({
  type: z.enum(STANDARD_TYPE_VALUES),
  value: jsonObjectField("Невалидный JSON"),
})

type ProjectStandardFormValues = z.infer<typeof projectStandardFormSchema>

/** Начальные значения формы: create — `{}`, edit — из `initialData`. */
function projectStandardFormDefaults(
  initialData?: ProjectStandardCreate | ProjectStandardUpdate,
): ProjectStandardFormValues {
  return {
    type: initialData?.type ?? "deadline",
    value: initialData?.value
      ? JSON.stringify(initialData.value, null, 2)
      : "{}",
  }
}

/** Поля тела POST/PATCH стандарта — для маппинга 422 `detail[]` (Спека §4.3). */
export type ProjectStandardFormField = "type" | "value"

interface ProjectStandardFormProps {
  initialData?: ProjectStandardCreate | ProjectStandardUpdate
  onSubmit: (
    data: ProjectStandardCreate | ProjectStandardUpdate,
  ) => void | Promise<void>
  onCancel: () => void
  submitLabel?: string
  /** Идёт сохранение — блокируем двойной сабмит. */
  submitting?: boolean
  /** Ошибка уровня запроса (сеть/5xx/доменное правило). */
  serverError?: string | null
  /** Ошибки полей от сервера (422), ключ — имя поля API. */
  fieldErrors?: Partial<Record<ProjectStandardFormField, string>>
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

export function ProjectStandardForm({
  initialData,
  onSubmit,
  onCancel,
  submitLabel = "Сохранить",
  submitting = false,
  serverError = null,
  fieldErrors = {},
}: ProjectStandardFormProps) {
  const form = useForm<ProjectStandardFormValues>({
    resolver: zodResolver(projectStandardFormSchema),
    // Страница монтирует форму по `key` записи внутри Dialog — синхронизация
    // значений эффектом не нужна.
    defaultValues: projectStandardFormDefaults(initialData),
  })
  const busy = submitting || form.formState.isSubmitting

  const handleSubmit = async (values: ProjectStandardFormValues) => {
    if (submitting) return

    // JSON уже проверен схемой: пустая строка → {}, иначе объект {...}.
    const value = values.value.trim()
      ? (parseJsonObject(values.value) ?? {})
      : {}
    await onSubmit({
      type: values.type,
      value,
    } as ProjectStandardCreate | ProjectStandardUpdate)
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
          name="type"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Тип (обязательно)</FormLabel>
              <Select value={field.value} onValueChange={field.onChange}>
                <FieldControl serverError={fieldErrors.type}>
                  <SelectTrigger className="w-full">
                    <SelectValue />
                  </SelectTrigger>
                </FieldControl>
                <SelectContent>
                  {STANDARD_TYPES.map((item) => (
                    <SelectItem key={item.value} value={item.value}>
                      {item.label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <FormMessage>{fieldErrors.type}</FormMessage>
            </FormItem>
          )}
        />

        <FormField
          control={form.control}
          name="value"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Значение (JSON)</FormLabel>
              <FieldControl serverError={fieldErrors.value}>
                <Textarea
                  placeholder='{"deadline": "2026-12-31"}'
                  className="min-h-[120px] font-mono"
                  {...field}
                />
              </FieldControl>
              <FormMessage>{fieldErrors.value}</FormMessage>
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
          <Button type="submit" disabled={busy}>
            {submitting ? "Сохранение…" : submitLabel}
          </Button>
        </div>
      </form>
    </Form>
  )
}
