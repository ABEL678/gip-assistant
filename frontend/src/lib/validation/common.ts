import { z } from "zod"

/** Разбор строки JSON-объекта; `null`, если это не `{...}` (Спека §4.3). */
export function parseJsonObject(value: string): Record<string, unknown> | null {
  try {
    const parsed: unknown = JSON.parse(value)
    if (parsed === null || typeof parsed !== "object" || Array.isArray(parsed)) {
      return null
    }
    return parsed as Record<string, unknown>
  } catch {
    return null
  }
}

/**
 * Приводит дату `dd.mm.yyyy` / `dd/mm/yyyy` к ISO `yyyy-mm-dd`.
 * Пустая строка → `null` (поле не заполнено); нераспознанное значение
 * возвращается как есть — конвертация не является валидацией.
 */
export function toISODate(v: string): string | null {
  if (!v) return null
  if (/^\d{4}-\d{2}-\d{2}$/.test(v)) return v
  const m = v.match(/^(\d{1,2})[./](\d{1,2})[./](\d{4})$/)
  if (m) {
    const [, day, month, year] = m
    return `${year}-${month.padStart(2, "0")}-${day.padStart(2, "0")}`
  }
  return v
}

/**
 * Поле формы с JSON-объектом: пустая строка допустима, непустая —
 * только `{...}`. Сообщение — как в ручной проверке форм до перехода на zod.
 */
export function jsonObjectField(message: string) {
  return z.string().superRefine((value, ctx) => {
    if (!value.trim()) return
    if (parseJsonObject(value) === null) {
      ctx.addIssue({ code: "custom", message })
    }
  })
}
