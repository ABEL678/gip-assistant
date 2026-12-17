import { z } from "zod"
import {
  type PremiseCategory,
  type PremiseCreate,
  type PremiseUpdate,
} from "@/api/premiseApi"
import { jsonObjectField } from "./common"

/** Категории вводной в порядке отображения (совпадает с `PremiseCategory`). */
export const PREMISE_CATEGORIES = [
  "contract",
  "tz",
  "customer_requirement",
  "source_data",
  "norm",
  "npa",
  "bureaucracy",
  "internal",
] as const satisfies readonly PremiseCategory[]

/**
 * Схема формы вводной (Спека §4.3). Правила и тексты — как в ручной
 * валидации формы: обязательное название, JSON-поля `data` и `field_schema`
 * допустимы пустыми, иначе обязаны быть объектом; длины — по DTO
 * `PremiseCreate`/`PremiseUpdate` (API.md).
 */
export const premiseFormSchema = z.object({
  category: z.enum(PREMISE_CATEGORIES),
  name: z
    .string()
    .trim()
    .min(1, "Укажите название вводной")
    .max(500, "Название не длиннее 500 символов"),
  source: z.string().max(500, "Источник не длиннее 500 символов"),
  date: z.string(),
  actual: z.boolean(),
  mandatory: z.boolean(),
  link: z.string().max(1000, "Ссылка не длиннее 1000 символов"),
  valid_until: z.string(),
  /** Срок сдачи договора — хранится в `data.deadline`, не в поле API. */
  deadline: z.string(),
  data: jsonObjectField(
    "Невалидный JSON в поле «Данные» — ожидается объект {...}",
  ),
  field_schema: jsonObjectField(
    "Невалидный JSON в поле «Schema» — ожидается объект {...}",
  ),
})

export type PremiseFormValues = z.infer<typeof premiseFormSchema>

/** Начальные значения формы: create — пустая форма, edit — из `initialData`. */
export function premiseFormDefaults(
  initialData?: PremiseCreate | PremiseUpdate,
): PremiseFormValues {
  const deadline = (initialData?.data as Record<string, unknown> | undefined)
    ?.deadline
  return {
    category: initialData?.category ?? "contract",
    name: initialData?.name ?? "",
    source: initialData?.source ?? "",
    date: initialData?.date ?? "",
    actual: initialData?.actual ?? true,
    mandatory: initialData?.mandatory ?? true,
    link: initialData?.link ?? "",
    valid_until: initialData?.valid_until ?? "",
    deadline: typeof deadline === "string" ? deadline : "",
    data: initialData?.data ? JSON.stringify(initialData.data, null, 2) : "",
    field_schema: initialData?.field_schema
      ? JSON.stringify(initialData.field_schema, null, 2)
      : "",
  }
}
