import type { ReactElement, ReactNode } from "react"
import { useForm, useWatch } from "react-hook-form"
import { zodResolver } from "@hookform/resolvers/zod"
import {
  type GoalCreate,
  type GoalUpdate,
  type GoalState,
  type VerificationStatus,
} from "@/api/goalApi"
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
import { Label } from "@/components/ui/label"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { StatusBadge } from "@/components/StatusBadge"
import { Textarea } from "@/components/ui/textarea"
import { VERIFICATION_STATUS_TONE } from "@/lib/statusTones"
import { parseJsonObject, toISODate } from "@/lib/validation/common"
import {
  GOAL_STATE_VALUES,
  type GoalFormValues,
  goalFormDefaults,
  goalFormSchema,
} from "@/lib/validation/goal"
import {
  CircleCheck,
  CircleDashed,
  CircleX,
  Clock,
  TriangleAlert,
} from "lucide-react"

/** Поля тела POST/PATCH цели — для маппинга 422 `detail[]` по именам (Спека §4.3). */
export type GoalFormField =
  | "formulation"
  | "deadline"
  | "priority"
  | "state"
  | "premise_ids"
  | "field_schema"

const STATE_LABELS: Record<GoalState, string> = {
  plan: "В плане",
  in_progress: "В работе",
  achieved: "Достигнута",
  cancelled: "Отменена",
}

const PRIORITIES = [1, 2, 3, 4, 5]

const NO_PRIORITY = "none"

const VERIFICATION_LABELS: Record<VerificationStatus, string> = {
  confirmed: "Подтверждена",
  requires_check: "Требуется проверка",
  no_data: "Нет данных",
  not_confirmed: "Не подтверждена",
  changed_silently: "Изменено молча",
}

const VERIFICATION_ICONS: Record<VerificationStatus, ReactNode> = {
  confirmed: <CircleCheck />,
  requires_check: <Clock />,
  no_data: <CircleDashed />,
  not_confirmed: <CircleX />,
  changed_silently: <TriangleAlert />,
}

interface GoalFormProps {
  initialData?: GoalCreate | GoalUpdate
  premiseNames?: Map<string, string>
  onSubmit: (data: GoalCreate | GoalUpdate) => void | Promise<void>
  onCancel: () => void
  submitLabel?: string
  /** Идёт сохранение — блокируем двойной сабмит. */
  submitting?: boolean
  /** Ошибка уровня запроса (сеть/5xx/доменное правило). */
  serverError?: string | null
  /** Ошибки полей от сервера (422), ключ — имя поля API. */
  fieldErrors?: Partial<Record<GoalFormField, string>>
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

export function GoalForm({
  initialData,
  premiseNames = new Map(),
  onSubmit,
  onCancel,
  submitLabel = "Сохранить",
  submitting = false,
  serverError = null,
  fieldErrors = {},
}: GoalFormProps) {
  const form = useForm<GoalFormValues>({
    resolver: zodResolver(goalFormSchema),
    // Страница монтирует форму по `key` записи — синхронизация эффектом не нужна.
    defaultValues: goalFormDefaults(initialData),
  })
  const busy = submitting || form.formState.isSubmitting
  const formulation = useWatch({ control: form.control, name: "formulation" })
  const verificationStatus = (
    initialData as Record<string, unknown> | undefined
  )?.verification_status as VerificationStatus | undefined

  const handleSubmit = async (values: GoalFormValues) => {
    if (submitting) return

    const parsedSchema = values.field_schema.trim()
      ? (parseJsonObject(values.field_schema) ?? undefined)
      : undefined

    await onSubmit({
      formulation: values.formulation.trim(),
      deadline: toISODate(values.deadline),
      priority:
        values.priority === NO_PRIORITY ? null : Number(values.priority),
      state: values.state,
      premise_ids: values.premise_ids,
      field_schema: parsedSchema,
    } as GoalCreate | GoalUpdate)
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
                <Input
                  placeholder="Что нужно достичь"
                  required
                  {...field}
                />
              </FieldControl>
              <FormMessage>{fieldErrors.formulation}</FormMessage>
            </FormItem>
          )}
        />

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

        <div className="grid grid-cols-2 gap-4">
          <FormField
            control={form.control}
            name="priority"
            render={({ field }) => (
              <FormItem>
                <FormLabel>Приоритет</FormLabel>
                <Select value={field.value} onValueChange={field.onChange}>
                  <FieldControl serverError={fieldErrors.priority}>
                    <SelectTrigger className="w-full">
                      <SelectValue />
                    </SelectTrigger>
                  </FieldControl>
                  <SelectContent>
                    <SelectItem value={NO_PRIORITY}>Нет данных</SelectItem>
                    {PRIORITIES.map((p) => (
                      <SelectItem key={p} value={p.toString()}>
                        {p}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
                <FormMessage>{fieldErrors.priority}</FormMessage>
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
                    {GOAL_STATE_VALUES.map((value) => (
                      <SelectItem key={value} value={value}>
                        {STATE_LABELS[value]}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
                <FormMessage>{fieldErrors.state}</FormMessage>
              </FormItem>
            )}
          />
        </div>

        <FormField
          control={form.control}
          name="premise_ids"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Связанные вводные</FormLabel>
              <div className="flex max-h-32 flex-wrap gap-2 overflow-y-auto rounded-md border border-line p-2">
                {Array.from(premiseNames.entries()).map(([id, name]) => {
                  const selected = field.value.includes(id)
                  return (
                    <button
                      key={id}
                      type="button"
                      aria-pressed={selected}
                      disabled={busy}
                      onClick={() =>
                        field.onChange(
                          selected
                            ? field.value.filter((value) => value !== id)
                            : [...field.value, id],
                        )
                      }
                      className={
                        selected
                          ? "rounded-md border border-primary bg-primary px-2 py-1 text-sm text-primary-foreground transition-colors focus-visible:outline-none focus-visible:shadow-ring"
                          : "rounded-md border border-line bg-background px-2 py-1 text-sm transition-colors hover:bg-muted focus-visible:outline-none focus-visible:shadow-ring"
                      }
                    >
                      {name}
                    </button>
                  )
                })}
                {premiseNames.size === 0 && (
                  <span className="text-sm text-muted-foreground">
                    Вводных пока нет — сначала добавьте вводные
                  </span>
                )}
              </div>
              <FormMessage>{fieldErrors.premise_ids}</FormMessage>
            </FormItem>
          )}
        />

        <div className="space-y-2">
          <Label>Статус проверки</Label>
          <div className="flex flex-wrap items-center gap-2">
            {verificationStatus ? (
              <StatusBadge
                tone={VERIFICATION_STATUS_TONE[verificationStatus]}
                icon={VERIFICATION_ICONS[verificationStatus]}
                label={
                  VERIFICATION_LABELS[verificationStatus] ?? verificationStatus
                }
              />
            ) : (
              <span className="text-sm text-muted-foreground">Не проверена</span>
            )}
            <span className="text-caption text-muted-foreground">
              Статус назначает проверка по вводным, не эта форма.
            </span>
          </div>
        </div>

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
          <Button type="submit" disabled={busy || !formulation.trim()}>
            {submitting ? "Сохранение…" : submitLabel}
          </Button>
        </div>
      </form>
    </Form>
  )
}
