import type { ReactElement } from "react"
import { useForm, useWatch } from "react-hook-form"
import { zodResolver } from "@hookform/resolvers/zod"
import {
  type Rfi,
  type RfiProposal,
  type RfiUpdate,
  RFI_STATE_LABELS,
} from "@/api/rfiApi"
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
import {
  RFI_STATE_VALUES,
  type RfiFormValues,
  rfiFormDefaults,
  rfiFormSchema,
} from "@/lib/validation/rfi"

/** Поля тела POST/PATCH RFI — для маппинга 422 `detail[]` по именам (Спека §4.3). */
export type RfiFormField =
  | "title"
  | "rfi_cause_decision_id"
  | "rfi_cause_goal_id"
  | "rfi_due_date"
  | "rfi_state"

interface RfiCauseOptions {
  decisions: { id: string; label: string }[]
  goals: { id: string; label: string }[]
}

interface RfiFormProps {
  initialData?: Rfi | null
  /** Предложение системы: поля подставлены, сохранение утверждает RFI. */
  initialProposal?: RfiProposal | null
  causeOptions: RfiCauseOptions
  onSubmit: (payload: RfiUpdate) => void | Promise<void>
  onCancel: () => void
  submitting?: boolean
  submitLabel?: string
  /** Ошибка уровня запроса (сеть/5xx/доменное правило). */
  serverError?: string | null
  /** Ошибки полей от сервера (422), ключ — имя поля API. */
  fieldErrors?: Partial<Record<RfiFormField, string>>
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

export function RfiForm({
  initialData,
  initialProposal = null,
  causeOptions,
  onSubmit,
  onCancel,
  submitting = false,
  submitLabel,
  serverError = null,
  fieldErrors = {},
}: RfiFormProps) {
  const proposal = initialData ? null : initialProposal

  // «Грязные» флаги заменены сравнением с начальными значениями в submit:
  // в edit в payload попадают только реально изменённые поля.
  const causeLocked =
    (initialData?.rfi_cause_decision_id ??
      initialData?.rfi_cause_goal_id ??
      null) !== null
  const dueDateRequired =
    (!!initialData && initialData.rfi_due_date !== null) || !!proposal

  const form = useForm<RfiFormValues>({
    resolver: zodResolver(
      rfiFormSchema({
        causeRequired: !initialData,
        dueDateRequired,
      }),
    ),
    // Страница монтирует форму по `key` записи — синхронизация эффектом не нужна.
    defaultValues: rfiFormDefaults(initialData, initialProposal),
  })
  const busy = submitting || form.formState.isSubmitting

  const title = useWatch({ control: form.control, name: "title" })
  const causeType = useWatch({ control: form.control, name: "causeType" })
  const causeDecisionId = useWatch({
    control: form.control,
    name: "rfi_cause_decision_id",
  })
  const causeGoalId = useWatch({
    control: form.control,
    name: "rfi_cause_goal_id",
  })
  const dueDate = useWatch({ control: form.control, name: "rfi_due_date" })

  const activeCauseField =
    causeType === "decision"
      ? ("rfi_cause_decision_id" as const)
      : ("rfi_cause_goal_id" as const)
  const options =
    causeType === "decision" ? causeOptions.decisions : causeOptions.goals
  const selectedCauseId =
    causeType === "decision" ? causeDecisionId : causeGoalId
  const causeMissing = !initialData && !selectedCauseId
  const dueDateInvalid = dueDateRequired && !dueDate
  const submitDisabled =
    submitting || !title.trim() || causeMissing || dueDateInvalid

  const handleSubmit = async (values: RfiFormValues) => {
    if (submitting) return

    if (!initialData) {
      const payload: RfiUpdate = {
        title: values.title.trim(),
        rfi_state: values.rfi_state,
      }
      if (values.rfi_due_date) payload.rfi_due_date = values.rfi_due_date
      if (values.causeType === "decision") {
        payload.rfi_cause_decision_id = values.rfi_cause_decision_id
      } else {
        payload.rfi_cause_goal_id = values.rfi_cause_goal_id
      }
      await onSubmit(payload)
      return
    }

    // PATCH: отправляем только поля, отличающиеся от исходных.
    const payload: RfiUpdate = {}
    if (values.title !== initialData.title.trim()) {
      payload.title = values.title.trim()
    }
    const initialCause =
      values.causeType === "decision"
        ? (initialData.rfi_cause_decision_id ?? "")
        : (initialData.rfi_cause_goal_id ?? "")
    const selectedCause =
      values.causeType === "decision"
        ? values.rfi_cause_decision_id
        : values.rfi_cause_goal_id
    if (selectedCause !== initialCause) {
      if (values.causeType === "decision") {
        payload.rfi_cause_decision_id = values.rfi_cause_decision_id
      } else {
        payload.rfi_cause_goal_id = values.rfi_cause_goal_id
      }
    }
    if (
      values.rfi_due_date !== (initialData.rfi_due_date ?? "") &&
      values.rfi_due_date
    ) {
      payload.rfi_due_date = values.rfi_due_date
    }
    if (values.rfi_state !== initialData.rfi_state) {
      payload.rfi_state = values.rfi_state
    }
    await onSubmit(payload)
  }

  const label =
    submitLabel ??
    (initialData ? "Сохранить" : proposal ? "Утвердить RFI" : "Создать")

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
          name="title"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Заголовок (обязательно)</FormLabel>
              <FieldControl serverError={fieldErrors.title}>
                <Input
                  placeholder="Краткая формулировка запроса"
                  maxLength={1000}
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
          name="causeType"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Тип причины</FormLabel>
              <Select
                value={field.value}
                onValueChange={field.onChange}
                disabled={causeLocked}
              >
                <FormControl>
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                </FormControl>
                <SelectContent>
                  <SelectItem value="decision">Решение</SelectItem>
                  <SelectItem value="goal">Цель</SelectItem>
                </SelectContent>
              </Select>
              {causeLocked && (
                <p className="text-caption text-muted-foreground">
                  Тип причины нельзя изменить: он задан у RFI
                </p>
              )}
              <FormMessage />
            </FormItem>
          )}
        />

        <FormField
          control={form.control}
          name={activeCauseField}
          render={({ field }) => (
            <FormItem>
              <FormLabel>Причина (обязательно)</FormLabel>
              <Select
                value={field.value}
                onValueChange={field.onChange}
                disabled={options.length === 0}
              >
                <FieldControl serverError={fieldErrors[activeCauseField]}>
                  <SelectTrigger>
                    <SelectValue
                      placeholder={
                        causeType === "decision"
                          ? "Выберите решение"
                          : "Выберите цель"
                      }
                    />
                  </SelectTrigger>
                </FieldControl>
                <SelectContent>
                  {options.map((option) => (
                    <SelectItem key={option.id} value={option.id}>
                      {option.label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              {options.length === 0 && (
                <p className="text-caption text-muted-foreground">
                  {causeType === "decision"
                    ? "Нет доступных решений"
                    : "Нет доступных целей"}
                </p>
              )}
              <FormMessage>{fieldErrors[activeCauseField]}</FormMessage>
            </FormItem>
          )}
        />

        <FormField
          control={form.control}
          name="rfi_due_date"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Срок RFI{proposal ? " (обязательно)" : ""}</FormLabel>
              <FieldControl serverError={fieldErrors.rfi_due_date}>
                <Input type="date" {...field} />
              </FieldControl>
              {dueDateRequired && (
                <p className="text-caption text-muted-foreground">
                  Срок можно изменить, но не очистить
                </p>
              )}
              <FormMessage>{fieldErrors.rfi_due_date}</FormMessage>
            </FormItem>
          )}
        />

        <FormField
          control={form.control}
          name="rfi_state"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Состояние</FormLabel>
              <Select value={field.value} onValueChange={field.onChange}>
                <FieldControl serverError={fieldErrors.rfi_state}>
                  <SelectTrigger className="w-full">
                    <SelectValue />
                  </SelectTrigger>
                </FieldControl>
                <SelectContent>
                  {RFI_STATE_VALUES.map((value) => (
                    <SelectItem key={value} value={value}>
                      {RFI_STATE_LABELS[value]}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <FormMessage>{fieldErrors.rfi_state}</FormMessage>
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
          <Button type="submit" disabled={submitDisabled}>
            {submitting ? "Сохранение…" : label}
          </Button>
        </div>
      </form>
    </Form>
  )
}
