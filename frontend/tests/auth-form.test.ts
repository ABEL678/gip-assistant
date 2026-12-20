import assert from "node:assert/strict"
import test from "node:test"

import {
  loginSchema,
  registerSchema,
  toAuthSubmission,
  type AuthFormValues,
} from "../src/lib/authForm.ts"

const VALIDATION_MESSAGE = "Проверьте правильность заполнения полей"
const PASSWORD_MIN_LENGTH_MESSAGE = "Пароль должен быть не короче 8 символов"

function issuesOf(result: {
  success: boolean
  error?: { issues: ReadonlyArray<{ path: PropertyKey[]; message: string }> }
}): Array<{ path: string; message: string }> {
  assert.equal(result.success, false)
  return (result.error?.issues ?? []).map((issue) => ({
    path: issue.path.map(String).join("."),
    message: issue.message,
  }))
}

test("login: принимает валидные email/password без поля mode", () => {
  const result = loginSchema.safeParse({
    email: "user@example.com",
    password: "secret-123",
  })
  assert.equal(result.success, true)
  if (result.success) {
    assert.equal(result.data.email, "user@example.com")
    assert.equal(result.data.password, "secret-123")
    assert.equal(result.data.name, undefined)
    assert.equal("mode" in result.data, false)
  }
})

test("login: короткий пароль допустим — правило длины 8 символов только у регистрации", () => {
  // Вход не ужесточает парольные правила: короткий пароль проверяет backend (401).
  const result = loginSchema.safeParse({
    email: "user@example.com",
    password: "short",
  })
  assert.equal(result.success, true)
})

test("login: пустые email/password отклоняются с path по полям", () => {
  const issues = issuesOf(loginSchema.safeParse({ email: "", password: "" }))
  assert.deepEqual(issues, [
    { path: "email", message: VALIDATION_MESSAGE },
    { path: "password", message: VALIDATION_MESSAGE },
  ])
})

test("login: email из одних пробелов отклоняется, имя не проверяется", () => {
  const issues = issuesOf(
    loginSchema.safeParse({ email: "   ", password: "secret-123", name: "" }),
  )
  assert.deepEqual(issues, [
    { path: "email", message: VALIDATION_MESSAGE },
  ])
})

test("register: требует имя — отсутствующее, пустое или из пробелов отклоняется с path name", () => {
  const cases = [
    { email: "user@example.com", password: "secret-123" },
    { name: "", email: "user@example.com", password: "secret-123" },
    { name: "   ", email: "user@example.com", password: "secret-123" },
  ]
  for (const values of cases) {
    const issues = issuesOf(registerSchema.safeParse(values))
    assert.deepEqual(issues, [{ path: "name", message: VALIDATION_MESSAGE }])
  }
})

test("register: пароль короче 8 символов отклоняется с path password", () => {
  const issues = issuesOf(
    registerSchema.safeParse({
      name: "Иван Иванов",
      email: "user@example.com",
      password: "1234567",
    }),
  )
  assert.deepEqual(issues, [
    { path: "password", message: PASSWORD_MIN_LENGTH_MESSAGE },
  ])
})

test("register: пароль ровно 8 символов и заполненные поля принимаются", () => {
  const result = registerSchema.safeParse({
    name: "Иван Иванов",
    email: "user@example.com",
    password: "12345678",
  })
  assert.equal(result.success, true)
})

test("register: пустые поля отклоняются с path по каждому полю", () => {
  const issues = issuesOf(
    registerSchema.safeParse({ name: "", email: "", password: "" }),
  )
  assert.deepEqual(issues, [
    { path: "name", message: VALIDATION_MESSAGE },
    { path: "email", message: VALIDATION_MESSAGE },
    { path: "password", message: VALIDATION_MESSAGE },
  ])
})

test("register: пустой email при валидном пароле даёт только ошибку email", () => {
  const issues = issuesOf(
    registerSchema.safeParse({
      name: "Иван Иванов",
      email: "  ",
      password: "12345678",
    }),
  )
  assert.deepEqual(issues, [
    { path: "email", message: VALIDATION_MESSAGE },
  ])
})

test("submit-payload: login обрезает email, не трогает пароль и не шлёт name", () => {
  const values: AuthFormValues = {
    name: "  Иван  ",
    email: "  user@example.com  ",
    password: " pass word ",
  }
  assert.deepEqual(toAuthSubmission("login", values), {
    mode: "login",
    email: "user@example.com",
    password: " pass word ",
  })
})

test("submit-payload: register обрезает имя/email и несёт пароль без изменений", () => {
  const values: AuthFormValues = {
    name: "  Иван Иванов  ",
    email: " user@example.com ",
    password: "secret-123",
  }
  assert.deepEqual(toAuthSubmission("register", values), {
    mode: "register",
    name: "Иван Иванов",
    email: "user@example.com",
    password: "secret-123",
  })
})
