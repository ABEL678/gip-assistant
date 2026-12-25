/**
 * Общая настройка Vitest + React Testing Library для тестов конструктора
 * агентов GIP (волна 2.4B). Ждём UI-обновления до 5 с (холодный jsdom + React
 * Flow инициализируются не мгновенно); после каждого теста — cleanup и чистое
 * localStorage (черновик редактора).
 */
import { afterEach } from "vitest"
import { cleanup, configure } from "@testing-library/react"

configure({ asyncUtilTimeout: 5000 })

// jsdom не реализует scrollIntoView (его вызывает лента разделов проекта).
if (typeof Element !== "undefined" && typeof Element.prototype.scrollIntoView !== "function") {
  Element.prototype.scrollIntoView = () => undefined
}

afterEach(() => {
  cleanup()
  localStorage.clear()
})
