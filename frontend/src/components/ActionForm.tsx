import type { ReactElement } from "react"
import { useForm, useWatch } from "react-hook-form"
import { zodResolver } from "@hookform/resolvers/zod"
import {
  type ActionCreate,
  type ActionUpdate,
  type ActionState,
  ACTION_STATE_LABELS,
} from "@/api/actionApi"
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
import { Textarea } from "@/components/ui/textarea"
import {
  ACTION_STATE_VALUES,
  type ActionFormValues,
  actionFormDefaults,
  actionFormSchema,
} from "@/lib/validation/action"

/** Поля тела POST/PATCH действия — для маппинга 422 `detail[]` по именам (Спека §4.3). */
export type ActionFormField =
  | "formulation"
  | "measurable_result"
  | "deadline"
  | "state"
  | "task_id"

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
  const form = useForm<ActionFormValues>({
    resolver: zodResolver(actionFormSchema),
    // Страница монтирует форму по `key` записи — синхронизация эффектом не нужна.
    defaultValues: actionFormDefaults(initialData),
  })
  const busy = submitting || form.formState.isSubmitting
  const formulation = useWatch({ control: form.control, name: "formulation" })
  // Связь с задачей формой не редактируется: берём из записи или предзаполнения.
  const taskId = initialData?.task_id ?? prefillTaskId ?? null

  const handleSubmit = async (values: ActionFormValues) => {
    if (submitting) return

    await onSubmit({
      formulation: values.formulation.trim(),
      measurable_result: values.measurable_result || null,
      deadline: values.deadline || null,
      state: values.state,
      task_id: taskId,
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
                  placeholder="Краткая формулировка действия"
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
          name="measurable_result"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Измеримый результат</FormLabel>
              <FieldControl serverError={fieldErrors.measurable_result}>
                <Textarea
                  placeholder="Как будет измеряться результат?"
                  className="min-h-[80px]"
                  {...field}
                />
              </FieldControl>
              <FormMessage>{fieldErrors.measurable_result}</FormMessage>
            </FormItem>
          )}
        />

        <FormField
          control={form.control}
          name="deadline"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Дедлайн</FormLabel>
              <FieldControl serverError={fieldErrors.deadline}>
                <Input type="date" {...field} />
              </FieldControl>
              <FormMessage>{fieldErrors.deadline}</FormMessage>
            </FormItem>
          )}
        />

        <FormField
          control={form.control}
          name="state"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Состояние</FormLabel>
              <Select value={field.value} onValueChange={field.onChange}>
                <FieldControl serverError={fieldErrors.state}>
                  <SelectTrigger className="w-full">
                    <SelectValue />
                  </SelectTrigger>
                </FieldControl>
                <SelectContent>
                  {ACTION_STATE_VALUES.map((value: ActionState) => (
                    <SelectItem key={value} value={value}>
                      {ACTION_STATE_LABELS[value]}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <FormMessage>{fieldErrors.state}</FormMessage>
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
          <Button type="submit" disabled={busy || !formulation.trim()}>
            {submitting ? "Сохранение…" : submitLabel}
          </Button>
        </div>
      </form>
    </Form>
  )
}
