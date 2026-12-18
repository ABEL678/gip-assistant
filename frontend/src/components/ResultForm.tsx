import type { ReactElement } from "react"
import { useForm, useWatch } from "react-hook-form"
import { zodResolver } from "@hookform/resolvers/zod"
import { z } from "zod"
import {
  type ResultCreate,
  type ResultUpdate,
} from "@/api/resultApi"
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
import { Textarea } from "@/components/ui/textarea"

/**
 * Схема формы результата (Спека §4.3): обязательна формулировка, источник
 * необязателен (DTO `ResultCreate`/`ResultUpdate`).
 */
const resultFormSchema = z.object({
  formulation: z.string().trim().min(1, "Укажите формулировку результата"),
  source: z.string(),
})

type ResultFormValues = z.infer<typeof resultFormSchema>

/** Начальные значения формы: create — пустая форма, edit — из `initialData`. */
function resultFormDefaults(
  initialData?: ResultCreate | ResultUpdate,
): ResultFormValues {
  return {
    formulation: initialData?.formulation ?? "",
    source: initialData?.source ?? "",
  }
}

/** Поля тела POST/PATCH результата — для маппинга 422 `detail[]` (Спека §4.3). */
export type ResultFormField = "formulation" | "source"

interface ResultFormProps {
  initialData?: ResultCreate | ResultUpdate
  onSubmit: (data: ResultCreate | ResultUpdate) => void | Promise<void>
  onCancel: () => void
  submitLabel?: string
  /** Идёт сохранение — блокируем двойной сабмит. */
  submitting?: boolean
  /** Ошибка уровня запроса (сеть/5xx/доменное правило). */
  serverError?: string | null
  /** Ошибки полей от сервера (422), ключ — имя поля API. */
  fieldErrors?: Partial<Record<ResultFormField, string>>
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

export function ResultForm({
  initialData,
  onSubmit,
  onCancel,
  submitLabel = "Сохранить",
  submitting = false,
  serverError = null,
  fieldErrors = {},
}: ResultFormProps) {
  const form = useForm<ResultFormValues>({
    resolver: zodResolver(resultFormSchema),
    // Страница монтирует форму по `key` записи внутри Dialog — синхронизация
    // значений эффектом не нужна.
    defaultValues: resultFormDefaults(initialData),
  })
  const busy = submitting || form.formState.isSubmitting
  const formulation = useWatch({
    control: form.control,
    name: "formulation",
  })

  const handleSubmit = async (values: ResultFormValues) => {
    if (submitting) return

    await onSubmit({
      formulation: values.formulation.trim(),
      source: values.source || null,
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
          name="formulation"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Формулировка (обязательно)</FormLabel>
              <FieldControl serverError={fieldErrors.formulation}>
                <Textarea
                  placeholder="Краткая формулировка результата"
                  required
                  className="min-h-[100px]"
                  {...field}
                />
              </FieldControl>
              <FormMessage>{fieldErrors.formulation}</FormMessage>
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
                <Input placeholder="Откуда взят результат" {...field} />
              </FieldControl>
              <FormMessage>{fieldErrors.source}</FormMessage>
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
            disabled={busy || !formulation.trim()}
          >
            {submitting ? "Сохранение…" : submitLabel}
          </Button>
        </div>
      </form>
    </Form>
  )
}
