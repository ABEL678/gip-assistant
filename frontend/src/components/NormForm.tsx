import type { ReactElement } from "react"
import { useForm, useWatch } from "react-hook-form"
import { zodResolver } from "@hookform/resolvers/zod"
import { z } from "zod"
import {
  type NormCreate,
  type NormType,
  type NormUpdate,
  NORM_TYPE_LABELS,
} from "@/api/normApi"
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
import { Input } from "@/components/ui/input"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"

/** Типы нормативного источника в порядке отображения. */
const NORM_TYPE_VALUES = [
  "gost",
  "snip",
  "npa",
  "xml_schema",
  "other",
] as const satisfies readonly NormType[]

/**
 * Схема формы нормы (Спека §4.3): обязательны обозначение и название
 * (ограничение API — «400: пустые code/title», `API.md` §16); остальные поля
 * DTO необязательны.
 */
const normFormSchema = z.object({
  code: z.string().trim().min(1, "Укажите обозначение нормы"),
  title: z.string().trim().min(1, "Укажите название нормы"),
  norm_type: z.enum(NORM_TYPE_VALUES),
  issued_at: z.string(),
  source_url: z.string(),
  document_id: z.string(),
})

type NormFormValues = z.infer<typeof normFormSchema>

/** Начальные значения формы: create — пустая форма, edit — из `initialData`. */
function normFormDefaults(
  initialData?: NormCreate | NormUpdate,
): NormFormValues {
  return {
    code: initialData?.code ?? "",
    title: initialData?.title ?? "",
    norm_type: initialData?.norm_type ?? "gost",
    issued_at: initialData?.issued_at ?? "",
    source_url: initialData?.source_url ?? "",
    document_id: initialData?.document_id ?? "",
  }
}

/** Поля тела POST/PATCH нормы — для маппинга 422 `detail[]` по именам (Спека §4.3). */
export type NormFormField =
  | "code"
  | "title"
  | "norm_type"
  | "issued_at"
  | "source_url"
  | "document_id"

interface NormFormProps {
  initialData?: NormCreate | NormUpdate
  projectId: string
  onSubmit: (data: NormCreate | NormUpdate) => void | Promise<void>
  onCancel: () => void
  submitLabel?: string
  /** Идёт сохранение — блокируем двойной сабмит. */
  submitting?: boolean
  /** Ошибка уровня запроса (сеть/5xx/доменное правило). */
  serverError?: string | null
  /** Ошибки полей от сервера (422), ключ — имя поля API. */
  fieldErrors?: Partial<Record<NormFormField, string>>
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

export function NormForm({
  initialData,
  projectId: _projectId,
  onSubmit,
  onCancel,
  submitLabel = "Сохранить",
  submitting = false,
  serverError = null,
  fieldErrors = {},
}: NormFormProps) {
  const form = useForm<NormFormValues>({
    resolver: zodResolver(normFormSchema),
    // Страница монтирует форму по `key` записи внутри Dialog — синхронизация
    // значений эффектом не нужна.
    defaultValues: normFormDefaults(initialData),
  })
  const busy = submitting || form.formState.isSubmitting
  const code = useWatch({ control: form.control, name: "code" })
  const title = useWatch({ control: form.control, name: "title" })

  const handleSubmit = async (values: NormFormValues) => {
    if (submitting) return

    await onSubmit({
      code: values.code.trim(),
      title: values.title.trim(),
      norm_type: values.norm_type,
      issued_at: values.issued_at || null,
      source_url: values.source_url || null,
      document_id: values.document_id || null,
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
          name="code"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Обозначение (обязательно)</FormLabel>
              <FieldControl serverError={fieldErrors.code}>
                <Input
                  placeholder="ГОСТ Р 21.101-2026"
                  required
                  {...field}
                />
              </FieldControl>
              <FormMessage>{fieldErrors.code}</FormMessage>
            </FormItem>
          )}
        />

        <FormField
          control={form.control}
          name="title"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Название (обязательно)</FormLabel>
              <FieldControl serverError={fieldErrors.title}>
                <Input
                  placeholder="Название нормативного документа"
                  required
                  {...field}
                />
              </FieldControl>
              <FormMessage>{fieldErrors.title}</FormMessage>
            </FormItem>
          )}
        />

        <FormField
          control={form.control}
          name="norm_type"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Тип (обязательно)</FormLabel>
              <Select value={field.value} onValueChange={field.onChange}>
                <FieldControl serverError={fieldErrors.norm_type}>
                  <SelectTrigger className="w-full">
                    <SelectValue />
                  </SelectTrigger>
                </FieldControl>
                <SelectContent>
                  {NORM_TYPE_VALUES.map((value: NormType) => (
                    <SelectItem key={value} value={value}>
                      {NORM_TYPE_LABELS[value]}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <FormMessage>{fieldErrors.norm_type}</FormMessage>
            </FormItem>
          )}
        />

        <FormField
          control={form.control}
          name="issued_at"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Дата введения</FormLabel>
              <FieldControl serverError={fieldErrors.issued_at}>
                <Input type="date" {...field} />
              </FieldControl>
              <FormMessage>{fieldErrors.issued_at}</FormMessage>
            </FormItem>
          )}
        />

        <FormField
          control={form.control}
          name="source_url"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Источник (ссылка)</FormLabel>
              <FieldControl serverError={fieldErrors.source_url}>
                <Input
                  type="url"
                  placeholder="https://..."
                  {...field}
                />
              </FieldControl>
              <FormMessage>{fieldErrors.source_url}</FormMessage>
            </FormItem>
          )}
        />

        <FormField
          control={form.control}
          name="document_id"
          render={({ field }) => (
            <FormItem>
              <FormLabel>ID документа (UUID)</FormLabel>
              <FieldControl serverError={fieldErrors.document_id}>
                <Input placeholder="uuid (необязательно)" {...field} />
              </FieldControl>
              <FormMessage>{fieldErrors.document_id}</FormMessage>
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
          <Button
            type="submit"
            disabled={busy || !code.trim() || !title.trim()}
          >
            {submitting ? "Сохранение…" : submitLabel}
          </Button>
        </div>
      </form>
    </Form>
  )
}
