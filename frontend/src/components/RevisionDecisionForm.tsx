import type { ReactElement } from "react"
import { useForm, useWatch } from "react-hook-form"
import { zodResolver } from "@hookform/resolvers/zod"
import { z } from "zod"
import { type Change, type RevisionDecisionCreate } from "@/api/revisionApi"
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

/** Коды решения по изменению (ТЗ §6.7, DOMAIN.md §решения по ревизии). */
const DECISION_VALUES = [
  "accepted",
  "accepted_with_frame",
  "remark",
  "rejected",
  "moved",
  "deadline",
] as const satisfies readonly RevisionDecisionCreate["decision"][]

const DECISION_LABELS: Record<RevisionDecisionCreate["decision"], string> = {
  accepted: "Принято",
  accepted_with_frame: "Принято с оговоркой",
  remark: "Замечание",
  rejected: "Отклонено",
  moved: "Перенесено",
  deadline: "Срок",
}

/** Решения, для которых поле «Срок» имеет смысл. */
const DEADLINE_DECISIONS: readonly RevisionDecisionCreate["decision"][] = [
  "moved",
  "deadline",
]

/** Поля тела POST решения — для маппинга 422 `detail[]` по именам (Спека §4.3). */
export type RevisionDecisionFormField = "decision" | "deadline"

/**
 * Схема формы решения. Валидация прежняя: решение обязательно, срок —
 * только для «Перенесено»/«Срок», пустой → `null` в payload.
 */
const decisionFormSchema = z.object({
  decision: z.enum(DECISION_VALUES),
  deadline: z.string(),
})

type DecisionFormValues = z.infer<typeof decisionFormSchema>

const decisionFormDefaults: DecisionFormValues = {
  decision: "accepted",
  deadline: "",
}

interface RevisionDecisionFormProps {
  change: Change
  onSubmit: (payload: RevisionDecisionCreate) => void | Promise<void>
  onCancel: () => void
  /** Идёт сохранение — блокируем двойной сабмит. */
  isPending?: boolean
  /** Ошибка уровня запроса (сеть/5xx/доменное правило). */
  serverError?: string | null
  /** Ошибки полей от сервера (422), ключ — имя поля API. */
  fieldErrors?: Partial<Record<RevisionDecisionFormField, string>>
}

/** Контрол поля: `aria-invalid`/`aria-describedby` с учётом zod и 422. */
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

export function RevisionDecisionForm({
  change,
  onSubmit,
  onCancel,
  isPending = false,
  serverError = null,
  fieldErrors = {},
}: RevisionDecisionFormProps) {
  const form = useForm<DecisionFormValues>({
    resolver: zodResolver(decisionFormSchema),
    // Страница монтирует форму по `key` изменения — эффект-синхронизация не нужна.
    defaultValues: decisionFormDefaults,
  })
  const busy = isPending || form.formState.isSubmitting
  const decision = useWatch({ control: form.control, name: "decision" })
  const needsDeadline = DEADLINE_DECISIONS.includes(decision)

  const handleSubmit = async (values: DecisionFormValues) => {
    if (isPending) return

    await onSubmit({
      decision: values.decision,
      deadline: DEADLINE_DECISIONS.includes(values.decision)
        ? values.deadline || null
        : null,
    })
  }

  return (
    <Form {...form}>
      <form
        onSubmit={form.handleSubmit(handleSubmit)}
        noValidate
        className="space-y-4"
      >
        {/* Пары «было/стало» — текстовыми подписями, а не цветом (ТЗ §8.1.2) */}
        <dl className="grid gap-1 rounded-md border border-line bg-surface p-3 text-body">
          <div className="flex gap-2">
            <dt className="text-muted-foreground">Поле:</dt>
            <dd className="font-medium">{change.field}</dd>
          </div>
          {change.old_value ? (
            <div className="flex gap-2">
              <dt className="shrink-0 text-muted-foreground">Было:</dt>
              <dd className="text-muted-foreground line-through">
                {change.old_value}
              </dd>
            </div>
          ) : null}
          {change.new_value ? (
            <div className="flex gap-2">
              <dt className="shrink-0 text-muted-foreground">Стало:</dt>
              <dd>{change.new_value}</dd>
            </div>
          ) : null}
        </dl>

        {serverError ? (
          <Alert variant="destructive">
            <AlertDescription>{serverError}</AlertDescription>
          </Alert>
        ) : null}

        <FormField
          control={form.control}
          name="decision"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Решение (обязательно)</FormLabel>
              <Select value={field.value} onValueChange={field.onChange}>
                <FieldControl serverError={fieldErrors.decision}>
                  <SelectTrigger className="w-full">
                    <SelectValue />
                  </SelectTrigger>
                </FieldControl>
                <SelectContent>
                  {DECISION_VALUES.map((value) => (
                    <SelectItem key={value} value={value}>
                      {DECISION_LABELS[value]}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <FormMessage>{fieldErrors.decision}</FormMessage>
            </FormItem>
          )}
        />

        {needsDeadline ? (
          <FormField
            control={form.control}
            name="deadline"
            render={({ field }) => (
              <FormItem>
                <FormLabel>Срок</FormLabel>
                <FieldControl serverError={fieldErrors.deadline}>
                  <Input type="date" {...field} />
                </FieldControl>
                <FormMessage>{fieldErrors.deadline}</FormMessage>
              </FormItem>
            )}
          />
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
          <Button type="submit" disabled={busy}>
            {isPending ? "Сохранение…" : "Сохранить"}
          </Button>
        </div>
      </form>
    </Form>
  )
}
