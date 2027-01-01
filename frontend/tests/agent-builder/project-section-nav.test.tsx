import { afterEach, beforeEach, describe, expect, it } from "vitest"
import { render, screen, within } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { ProjectSectionNav } from "@/components/ProjectSectionNav"
import {
  resetAgentBuilderAvailability,
  setAgentBuilderAvailability,
} from "@/lib/agentBuilderAvailability"

const PROJECT = "p-1"

const EXPECTED_LABELS = [
  "Обзор",
  "Что горит",
  "Вводные",
  "Цели",
  "Решения",
  "Упр. решения",
  "Задачи",
  "Матрица",
  "RFI",
  "Агенты",
  "Документы",
  "Нормы",
  "Этапы",
  "Время",
  "CDE-tracker",
  "Сущности",
  "Импорт",
]

function renderNav(path = `/projects/${PROJECT}/goals`) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <ProjectSectionNav />
    </MemoryRouter>,
  )
}

function navLinks() {
  const nav = screen.getByRole("navigation", { name: "Разделы проекта" })
  return within(nav).getAllByRole("link")
}

beforeEach(() => {
  resetAgentBuilderAvailability()
})

afterEach(() => {
  resetAgentBuilderAvailability()
})

describe("Лента разделов проекта: короткие подписи и перенос без горизонтального скролла", () => {
  it("все 17 вкладок рендерятся с новыми подписями; старых длинных подписей нет", () => {
    renderNav()
    const links = navLinks()
    expect(links).toHaveLength(17)
    expect(links.map((link) => link.textContent)).toEqual(EXPECTED_LABELS)
    expect(screen.getByRole("link", { name: "Упр. решения" }).getAttribute("href")).toBe(
      `/projects/${PROJECT}/management-decisions`,
    )
    expect(screen.getByRole("link", { name: "Задачи" }).getAttribute("href")).toBe(
      `/projects/${PROJECT}/actions`,
    )
    expect(screen.queryByRole("link", { name: "Управленческие решения" })).toBeNull()
    expect(screen.queryByRole("link", { name: "Задачи и действия" })).toBeNull()
  })

  it("контейнер — flex flex-wrap без overflow-x-auto/overflow-y-hidden, пункты компактные (h-7, px-2, 13px)", () => {
    renderNav()
    const links = navLinks()
    const container = links[0].parentElement as HTMLElement
    expect(container.classList.contains("flex")).toBe(true)
    expect(container.classList.contains("flex-wrap")).toBe(true)
    expect(container.classList.contains("gap-0.5")).toBe(true)
    expect(container.classList.contains("overflow-x-auto")).toBe(false)
    expect(container.classList.contains("overflow-y-hidden")).toBe(false)
    for (const link of links) {
      expect(link.classList.contains("h-7")).toBe(true)
      expect(link.classList.contains("shrink-0")).toBe(true)
      expect(link.classList.contains("whitespace-nowrap")).toBe(true)
      expect(link.classList.contains("px-2")).toBe(true)
      expect(link.classList.contains("text-[13px]")).toBe(true)
      expect(link.classList.contains("h-8")).toBe(false)
    }
    // Активная подсветка сохранена: на /goals активен пункт «Цели».
    const active = screen.getByRole("link", { name: "Цели" })
    expect(active.getAttribute("aria-current")).toBe("page")
    expect(active.classList.contains("bg-secondary")).toBe(true)
    expect(active.classList.contains("font-medium")).toBe(true)
    expect(screen.getByRole("link", { name: "Решения" }).getAttribute("aria-current")).toBeNull()
  })

  it("пункт «Агенты» скрывается при availability === false и остаётся при неизвестном/включённом флаге", () => {
    setAgentBuilderAvailability(PROJECT, false)
    const first = renderNav()
    const linksWithoutAgents = navLinks()
    expect(linksWithoutAgents).toHaveLength(16)
    expect(linksWithoutAgents.map((link) => link.textContent)).not.toContain("Агенты")
    expect(screen.queryByRole("link", { name: "Агенты" })).toBeNull()
    expect(screen.getByRole("link", { name: "Упр. решения" })).toBeTruthy()
    first.unmount()

    // Флаг включён — вкладка на месте, по-прежнему активна на своих маршрутах.
    setAgentBuilderAvailability(PROJECT, true)
    const second = renderNav(`/projects/${PROJECT}/agents/runs`)
    expect(navLinks()).toHaveLength(17)
    const agents = screen.getByRole("link", { name: "Агенты" })
    expect(agents.getAttribute("aria-current")).toBe("page")
    second.unmount()

    // Флаг неизвестен — вкладка видима (раздел сам покажет состояние).
    resetAgentBuilderAvailability()
    renderNav()
    expect(navLinks()).toHaveLength(17)
    expect(screen.getByRole("link", { name: "Агенты" })).toBeTruthy()
  })
})
