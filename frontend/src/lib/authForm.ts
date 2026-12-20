import { z } from "zod"
import { AUTH_ERRORS, AUTH_LABELS } from "../api/authDictionary.ts"

/**
 * Режим формы входа/регистрации. Режим — не значение формы: он живёт
 * React-состоянием страницы и выбирает схему валидации и ветку submit.
 */
export const AUTH_MODES = ["login", "register"] as const
export type AuthMode = (typeof AUTH_MODES)[number]

/**
 * Поля обеих схем одинаковы по форме: `name` необязательно на уровне типа
 * (вход его не требует), а правило «имя заполнено» проверяет superRefine
 * только у регистрации. `email`/`password` всегда строки из полей формы.
 */
const authFields = {
  name: z.string().optional(),
  email: z.string(),
  password: z.string(),
}

/** Вход: непустые email и пароль; имя не требуется. */
export const loginSchema = z
  .object(authFields)
  .superRefine((values, ctx) => {
    if (!values.email.trim()) {
      ctx.addIssue({
        code: "custom",
        path: ["email"],
        message: AUTH_ERRORS.validation,
      })
    }
    if (!values.password) {
      ctx.addIssue({
        code: "custom",
        path: ["password"],
        message: AUTH_ERRORS.validation,
      })
    }
  })

/**
 * Регистрация: непустое имя, непустые email/пароль и пароль не короче
 * 8 символов (`authDictionary.ts`).
 */
export const registerSchema = z
  .object(authFields)
  .superRefine((values, ctx) => {
    if (!values.name?.trim()) {
      ctx.addIssue({
        code: "custom",
        path: ["name"],
        message: AUTH_ERRORS.validation,
      })
    }
    if (!values.email.trim()) {
      ctx.addIssue({
        code: "custom",
        path: ["email"],
        message: AUTH_ERRORS.validation,
      })
    }
    if (!values.password) {
      ctx.addIssue({
        code: "custom",
        path: ["password"],
        message: AUTH_ERRORS.validation,
      })
    } else if (values.password.length < 8) {
      ctx.addIssue({
        code: "custom",
        path: ["password"],
        message: AUTH_LABELS.passwordMinLength,
      })
    }
  })

export type LoginFormValues = z.output<typeof loginSchema>
export type RegisterFormValues = z.output<typeof registerSchema>
/** Значения формы: `name` присутствует всегда (default "", поле есть в register). */
export type AuthFormValues = RegisterFormValues

/** Нормализованный payload для API: ветка выбирается по режиму страницы. */
export type AuthSubmission =
  | { mode: "login"; email: string; password: string }
  | {
      mode: "register"
      name: string
      email: string
      password: string
    }

/** Обрезает пробелы у email/имени и отбрасывает поля, ненужные режиму. */
export function toAuthSubmission(
  mode: AuthMode,
  values: AuthFormValues,
): AuthSubmission {
  const email = values.email.trim()
  const password = values.password
  if (mode === "register") {
    return { mode, name: (values.name ?? "").trim(), email, password }
  }
  return { mode, email, password }
}
