import type { ReactElement } from "react"
import { useForm, useWatch } from "react-hook-form"
import { zodResolver } from "@hookform/resolvers/zod"
import { z } from "zod"
import {
  type DecisionCreate,
  type DecisionUpdate,
  type DecisionState,
  DECISION_STATE_LABELS,
} from "@/api/decisionApi"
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

/** Состояния решения в порядке отображения. */
const DECISION_STATE_VALUES = [
  "plan",
  "in_progress",
  "accepted",
  "cancelled",
  "replaced",
] as const satisfies readonly DecisionState[]

/**
 * Схема формы решения (Спека §4.3): обязательна формулировка, длина — по DTO
 * `DecisionCreate`/`DecisionUpdate` (API.md: 1–500 символов); остальные поля
 * без серверных ограничений длины.
 */
const decisionFormSchema = z.object({
  formulation: z
    .string()
    .trim()
    .min(1, "Укажите формулировку решения")
    .max(500, "Формулировка не длиннее 500 символов"),
  rationale: z.string(),
  context: z.string(),
  deadline: z.string(),
  state: z.enum(DECISION_STATE_VALUES),
})

type DecisionFormValues = z.infer<typeof decisionFormSchema>

/** Начальные значения формы: create — пустая форма, edit — из `initialData`. */
function decisionFormDefaults(
  initialData?: DecisionCreate | DecisionUpdate,
): DecisionFormValues {
  return {
    formulation: initialData?.formulation ?? "",
    rationale: initialData?.rationale ?? "",
    context: initialData?.context ?? "",
    deadline: initialData?.deadline ?? "",
    state: initialData?.state ?? "plan",
  }
}

/** Поля тела POST/PATCH решения — для маппинга 422 `detail[]` по именам (Спека §4.3). */
export type DecisionFormField =
  | "formulation"
  | "rationale"
  | "context"
  | "deadline"
  | "state"

interface DecisionFormProps {
  initialData?: DecisionCreate | DecisionUpdate
  projectId: string
  onSubmit: (data: DecisionCreate | DecisionUpdate) => void | Promise<void>
  onCancel: () => void
  submitLabel?: string
  /**
   * Правка предложения системы: утверждение идёт через `from-proposal`, в
   * теле которого нет `context`, `deadline`, `state` — поля не показываются,
   * чтобы не терять введённое молча (Спека §4.3, ТЗ §5.3).
   */
  proposalMode?: boolean
  /** Идёт сохранение — блокируем двойной сабмит. */
  submitting?: boolean
  /** Ошибка уровня запроса (сеть/5xx/доменное правило). */
  serverError?: string | null
  /** Ошибки полей от сервера (422), ключ — имя поля API. */
  fieldErrors?: Partial<Record<DecisionFormField, string>>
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

export function DecisionForm({
  initialData,
  projectId: _projectId,
  onSubmit,
  onCancel,
  submitLabel = "Сохранить",
  proposalMode = false,
  submitting = false,
  serverError = null,
  fieldErrors = {},
}: DecisionFormProps) {
  const form = useForm<DecisionFormValues>({
    resolver: zodResolver(decisionFormSchema),
    // Форма живёт внутри содержимого Dialog и монтируется заново на каждое
    // открытие — синхронизация значений эффектом не нужна.
    defaultValues: decisionFormDefaults(initialData),
  })
  const busy = submitting || form.formState.isSubmitting
  const formulation = useWatch({ control: form.control, name: "formulation" })

  const handleSubmit = async (values: DecisionFormValues) => {
    if (submitting) return

    await onSubmit({
      formulation: values.formulation.trim(),
      rationale: values.rationale || null,
      context: values.context || null,
      deadline: values.deadline || null,
      state: values.state,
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
                  placeholder="Краткая формулировка решения"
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
          name="rationale"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Обоснование</FormLabel>
              <FieldControl serverError={fieldErrors.rationale}>
                <Textarea
                  placeholder="Почему это решение верно?"
                  className="min-h-[80px]"
                  {...field}
                />
              </FieldControl>
              <FormMessage>{fieldErrors.rationale}</FormMessage>
            </FormItem>
          )}
        />

        {proposalMode ? null : (
          <>
            <FormField
              control={form.control}
              name="context"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Контекст</FormLabel>
                  <FieldControl serverError={fieldErrors.context}>
                    <Textarea
                      placeholder="Дополнительный контекст"
                      className="min-h-[60px]"
                      {...field}
                    />
                  </FieldControl>
                  <FormMessage>{fieldErrors.context}</FormMessage>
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
                      {DECISION_STATE_VALUES.map((value: DecisionState) => (
                        <SelectItem key={value} value={value}>
                          {DECISION_STATE_LABELS[value]}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                  <FormMessage>{fieldErrors.state}</FormMessage>
                </FormItem>
              )}
            />
          </>
        )}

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
