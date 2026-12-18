import type { ReactElement } from "react"
import { useForm } from "react-hook-form"
import { zodResolver } from "@hookform/resolvers/zod"
import { z } from "zod"
import { type RevisionCreate } from "@/api/revisionApi"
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

/** Поля тела POST ревизии — для маппинга 422 `detail[]` по именам (Спека §4.3). */
export type RevisionFormField =
  | "version"
  | "date"
  | "source"
  | "notified"
  | "stop_flag"

/**
 * Схема формы ревизии (Спека §4.3). Правила — как в ручной проверке до RHF:
 * версия обязательна и целая ≥ 1; дата, источник, флаги — по желанию.
 */
const revisionFormSchema = z.object({
  version: z
    .string()
    .trim()
    .min(1, "Укажите номер версии")
    .regex(/^\d+$/, "Номер версии — целое число")
    .refine((value) => Number(value) >= 1, "Номер версии — целое число ≥ 1"),
  date: z.string(),
  source: z.string(),
  notified: z.boolean(),
  stop_flag: z.boolean(),
})

type RevisionFormValues = z.infer<typeof revisionFormSchema>

const revisionFormDefaults: RevisionFormValues = {
  version: "",
  date: "",
  source: "",
  notified: false,
  stop_flag: false,
}

interface RevisionFormProps {
  onSubmit: (data: RevisionCreate) => void | Promise<void>
  onCancel: () => void
  /** Идёт сохранение — блокируем двойной сабмит. */
  isPending?: boolean
  /** Ошибка уровня запроса (сеть/5xx/доменное правило). */
  serverError?: string | null
  /** Ошибки полей от сервера (422), ключ — имя поля API. */
  fieldErrors?: Partial<Record<RevisionFormField, string>>
}

/**
 * Контрол поля: `aria-invalid`/`aria-describedby` учитывают и ошибку zod
 * (RHF), и ошибку поля от сервера (422) — как в формах шага 5.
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

export function RevisionForm({
  onSubmit,
  onCancel,
  isPending = false,
  serverError = null,
  fieldErrors = {},
}: RevisionFormProps) {
  const form = useForm<RevisionFormValues>({
    resolver: zodResolver(revisionFormSchema),
    // Страница монтирует форму по `key` — синхронизация эффектом не нужна.
    defaultValues: revisionFormDefaults,
  })
  const busy = isPending || form.formState.isSubmitting

  const handleSubmit = async (values: RevisionFormValues) => {
    if (isPending) return

    await onSubmit({
      version: Number(values.version),
      date: values.date || null,
      source: values.source.trim() || null,
      notified: values.notified,
      stop_flag: values.stop_flag,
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
          name="version"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Версия (обязательно)</FormLabel>
              <FieldControl serverError={fieldErrors.version}>
                <Input
                  type="number"
                  min={1}
                  placeholder="1"
                  {...field}
                />
              </FieldControl>
              <FormMessage>{fieldErrors.version}</FormMessage>
            </FormItem>
          )}
        />

        <FormField
          control={form.control}
          name="date"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Дата</FormLabel>
              <FieldControl serverError={fieldErrors.date}>
                <Input type="date" {...field} />
              </FieldControl>
              <FormMessage>{fieldErrors.date}</FormMessage>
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
                <Input placeholder="Откуда взята ревизия" {...field} />
              </FieldControl>
              <FormMessage>{fieldErrors.source}</FormMessage>
            </FormItem>
          )}
        />

        <FormField
          control={form.control}
          name="notified"
          render={({ field }) => (
            <FormItem>
              <div className="flex items-center gap-2">
                <FieldControl serverError={fieldErrors.notified}>
                  <Checkbox
                    checked={field.value}
                    onCheckedChange={(checked) =>
                      field.onChange(checked === true)
                    }
                  />
                </FieldControl>
                <FormLabel className="font-normal">Уведомил</FormLabel>
              </div>
              <FormMessage>{fieldErrors.notified}</FormMessage>
            </FormItem>
          )}
        />

        <FormField
          control={form.control}
          name="stop_flag"
          render={({ field }) => (
            <FormItem>
              <div className="flex items-center gap-2">
                <FieldControl serverError={fieldErrors.stop_flag}>
                  <Checkbox
                    checked={field.value}
                    onCheckedChange={(checked) =>
                      field.onChange(checked === true)
                    }
                  />
                </FieldControl>
                <FormLabel className="font-normal">Стоп-флаг</FormLabel>
              </div>
              <FormMessage>{fieldErrors.stop_flag}</FormMessage>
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
            {isPending ? "Сохранение…" : "Сохранить"}
          </Button>
        </div>
      </form>
    </Form>
  )
}
