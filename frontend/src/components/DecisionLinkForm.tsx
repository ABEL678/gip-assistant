import type { ReactElement } from "react"
import { useForm, useWatch } from "react-hook-form"
import { zodResolver } from "@hookform/resolvers/zod"
import { z } from "zod"
import {
  type DecisionLinkCreate,
  type DecisionLinkType,
  DECISION_LINK_TYPE_LABELS,
} from "@/api/decisionLinkApi"
import { type Decision } from "@/api/decisionApi"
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

/** Типы связи в порядке отображения. */
const DECISION_LINK_TYPE_VALUES = [
  "sequential",
  "parallel",
  "nested",
] as const satisfies readonly DecisionLinkType[]

/**
 * Схема формы связи решений (Спека §4.3): оба решения обязательны и должны
 * различаться (ограничение БД `from_decision_id != to_decision_id`).
 */
const decisionLinkFormSchema = z
  .object({
    from_decision_id: z.string(),
    to_decision_id: z.string(),
    link_type: z.enum(DECISION_LINK_TYPE_VALUES),
  })
  .superRefine((values, ctx) => {
    if (!values.from_decision_id) {
      ctx.addIssue({
        code: "custom",
        path: ["from_decision_id"],
        message: "Выберите решение",
      })
    }
    if (!values.to_decision_id) {
      ctx.addIssue({
        code: "custom",
        path: ["to_decision_id"],
        message: "Выберите решение",
      })
    }
    if (
      values.from_decision_id &&
      values.from_decision_id === values.to_decision_id
    ) {
      ctx.addIssue({
        code: "custom",
        path: ["to_decision_id"],
        message: "Нельзя создать связь решения с самим собой",
      })
    }
  })

type DecisionLinkFormValues = z.infer<typeof decisionLinkFormSchema>

/** Начальные значения формы: связи не редактируются, create — пустая форма. */
function decisionLinkFormDefaults(): DecisionLinkFormValues {
  return {
    from_decision_id: "",
    to_decision_id: "",
    link_type: "sequential",
  }
}

/** Поля тела POST связи — для маппинга 422 `detail[]` по именам (Спека §4.3). */
export type DecisionLinkFormField =
  | "from_decision_id"
  | "to_decision_id"
  | "link_type"

interface DecisionLinkFormProps {
  decisions: Decision[]
  onSubmit: (data: DecisionLinkCreate) => void | Promise<void>
  onCancel: () => void
  submitLabel?: string
  /** Идёт сохранение — блокируем двойной сабмит. */
  submitting?: boolean
  /** Ошибка уровня запроса (сеть/5xx/доменное правило). */
  serverError?: string | null
  /** Ошибки полей от сервера (422), ключ — имя поля API. */
  fieldErrors?: Partial<Record<DecisionLinkFormField, string>>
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

export function DecisionLinkForm({
  decisions,
  onSubmit,
  onCancel,
  submitLabel = "Создать связь",
  submitting = false,
  serverError = null,
  fieldErrors = {},
}: DecisionLinkFormProps) {
  const form = useForm<DecisionLinkFormValues>({
    resolver: zodResolver(decisionLinkFormSchema),
    // Форма живёт внутри содержимого Dialog и монтируется заново на каждое
    // открытие — синхронизация значений эффектом не нужна.
    defaultValues: decisionLinkFormDefaults(),
  })
  const busy = submitting || form.formState.isSubmitting
  const fromDecisionId = useWatch({
    control: form.control,
    name: "from_decision_id",
  })
  const toDecisionId = useWatch({ control: form.control, name: "to_decision_id" })

  const handleSubmit = async (values: DecisionLinkFormValues) => {
    if (submitting) return

    await onSubmit({
      from_decision_id: values.from_decision_id,
      to_decision_id: values.to_decision_id,
      link_type: values.link_type,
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
          name="from_decision_id"
          render={({ field }) => (
            <FormItem>
              <FormLabel>От решения (обязательно)</FormLabel>
              <Select value={field.value} onValueChange={field.onChange}>
                <FieldControl serverError={fieldErrors.from_decision_id}>
                  <SelectTrigger className="w-full">
                    <SelectValue placeholder="Выберите решение" />
                  </SelectTrigger>
                </FieldControl>
                <SelectContent>
                  {decisions.map((d) => (
                    <SelectItem key={d.id} value={d.id}>
                      {d.formulation}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <FormMessage>{fieldErrors.from_decision_id}</FormMessage>
            </FormItem>
          )}
        />

        <FormField
          control={form.control}
          name="to_decision_id"
          render={({ field }) => (
            <FormItem>
              <FormLabel>К решению (обязательно)</FormLabel>
              <Select value={field.value} onValueChange={field.onChange}>
                <FieldControl serverError={fieldErrors.to_decision_id}>
                  <SelectTrigger className="w-full">
                    <SelectValue placeholder="Выберите решение" />
                  </SelectTrigger>
                </FieldControl>
                <SelectContent>
                  {decisions.map((d) => (
                    <SelectItem key={d.id} value={d.id}>
                      {d.formulation}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <FormMessage>{fieldErrors.to_decision_id}</FormMessage>
            </FormItem>
          )}
        />

        <FormField
          control={form.control}
          name="link_type"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Тип связи (обязательно)</FormLabel>
              <Select value={field.value} onValueChange={field.onChange}>
                <FieldControl serverError={fieldErrors.link_type}>
                  <SelectTrigger className="w-full">
                    <SelectValue />
                  </SelectTrigger>
                </FieldControl>
                <SelectContent>
                  {DECISION_LINK_TYPE_VALUES.map((value: DecisionLinkType) => (
                    <SelectItem key={value} value={value}>
                      {DECISION_LINK_TYPE_LABELS[value]}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <FormMessage>{fieldErrors.link_type}</FormMessage>
            </FormItem>
          )}
        />

        {fromDecisionId && toDecisionId && fromDecisionId === toDecisionId ? (
          <p className="text-sm text-destructive">
            Нельзя создать связь решения с самим собой
          </p>
        ) : null}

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
            disabled={
              busy ||
              !fromDecisionId ||
              !toDecisionId ||
              fromDecisionId === toDecisionId
            }
          >
            {submitting ? "Сохранение…" : submitLabel}
          </Button>
        </div>
      </form>
    </Form>
  )
}
