import { z } from "zod"
import {
  type ActionCreate,
  type ActionState,
  type ActionUpdate,
} from "@/api/actionApi"

/** Состояния действия в порядке отображения. */
export const ACTION_STATE_VALUES = [
  "plan",
  "in_progress",
  "done",
  "overdue",
  "cancelled",
] as const satisfies readonly ActionState[]

/**
 * Схема формы действия (Спека §4.3): обязательна формулировка, длины —
 * по DTO `ActionCreate`/`ActionUpdate` (API.md).
 */
export const actionFormSchema = z.object({
  formulation: z
    .string()
    .trim()
    .min(1, "Укажите формулировку действия")
    .max(1000, "Формулировка не длиннее 1000 символов"),
  measurable_result: z
    .string()
    .max(1000, "Измеримый результат не длиннее 1000 символов"),
  deadline: z.string(),
  state: z.enum(ACTION_STATE_VALUES),
})

export type ActionFormValues = z.infer<typeof actionFormSchema>

/** Начальные значения формы: create — пустая форма, edit — из `initialData`. */
export function actionFormDefaults(
  initialData?: ActionCreate | ActionUpdate,
): ActionFormValues {
  return {
    formulation: initialData?.formulation ?? "",
    measurable_result: initialData?.measurable_result ?? "",
    deadline: initialData?.deadline ?? "",
    state: initialData?.state ?? "plan",
  }
}
