import { z } from "zod"
import { type GoalCreate, type GoalUpdate, type GoalState } from "@/api/goalApi"
import { jsonObjectField } from "./common"

/** Состояния цели в порядке отображения. */
export const GOAL_STATE_VALUES = [
  "plan",
  "in_progress",
  "achieved",
  "cancelled",
] as const satisfies readonly GoalState[]

/**
 * Схема формы цели (Спека §4.3). `priority: "none"` — приоритета нет
 * (в API уходит `null`): у предложения системы `priority` может быть `null`,
 * и форма не должна молча ставить 1.
 */
export const goalFormSchema = z.object({
  formulation: z
    .string()
    .trim()
    .min(1, "Укажите формулировку цели")
    .max(1000, "Формулировка не длиннее 1000 символов"),
  deadline: z.string(),
  priority: z.union([
    z.literal("none"),
    z.string().regex(/^\d+$/, "Некорректный приоритет"),
  ]),
  state: z.enum(GOAL_STATE_VALUES),
  premise_ids: z.array(z.string()),
  field_schema: jsonObjectField(
    "Невалидный JSON в поле «Schema» — ожидается объект {...}",
  ),
})

export type GoalFormValues = z.infer<typeof goalFormSchema>

/** Начальные значения формы: create — пустая форма, edit — из `initialData`. */
export function goalFormDefaults(
  initialData?: GoalCreate | GoalUpdate,
): GoalFormValues {
  return {
    formulation: initialData?.formulation ?? "",
    deadline: initialData?.deadline ?? "",
    // Пустое значение = приоритета нет; null из предложения не превращается в 1.
    priority:
      initialData?.priority != null ? String(initialData.priority) : "none",
    state: initialData?.state ?? "plan",
    premise_ids: initialData?.premise_ids ?? [],
    field_schema: initialData?.field_schema
      ? JSON.stringify(initialData.field_schema, null, 2)
      : "",
  }
}
