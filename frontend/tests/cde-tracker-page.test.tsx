import { beforeEach, describe, expect, it, vi } from "vitest"
import { fireEvent, render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { MemoryRouter, Route, Routes } from "react-router-dom"

const auth = vi.hoisted(() => ({
  user: { id: "u-1", name: "ГИП", email: null, role: "GIP", is_admin: false } as {
    id: string
    name: string
    email: string | null
    role: string
    is_admin: boolean
  },
}))

vi.mock("@/auth/AuthContext", () => ({
  useAuth: () => ({
    user: auth.user,
    isAuthenticated: true,
    isAdmin: false,
    isBootstrapping: false,
    login: vi.fn(),
    register: vi.fn(),
    logout: vi.fn(),
  }),
}))

vi.mock("@/api/client", () => ({
  apiClient: {
    get: vi.fn(),
    post: vi.fn(),
    put: vi.fn(),
    patch: vi.fn(),
    delete: vi.fn(),
  },
}))

import { apiClient } from "@/api/client"
import { CdeTrackerPage } from "@/pages/CdeTrackerPage"
import { ToastHost } from "@/components/ToastHost"

const PROJECT = "p-1"
const get = apiClient.get as unknown as ReturnType<typeof vi.fn>
const patch = apiClient.patch as unknown as ReturnType<typeof vi.fn>

type Comment = {
  id: number
  doc_id: number
  comment: string
  status: string
  doc_status: string
  sheet_group: string
  author: string
  discipline: string
  section: string
  complex: string
  location: string
  marka: string
  sheet: string
  sheet_raw: string
  sheet_number: string
  sheet_name: string
  created: string
  fix_date: string | null
  category: string | null
  category_date: string | null
  category_user: string | null
  category_version: number
  holder: string
  our_status: string | null
  our_bucket: string | null
  customer_bucket: string | null
  category_flag: string
  due_date: string | null
  days_overdue_work: number
  days_waiting_customer: number
  vitro_guid: string | null
  vitro_version: number | null
}

function makeComment(id: number, patch: Partial<Comment> = {}): Comment {
  return {
    id,
    doc_id: 1,
    comment: "Проверить узел крепления",
    status: "Новое",
    doc_status: "B",
    sheet_group: "B — к сдаче",
    author: "Иванов",
    discipline: "02_КР",
    section: "Секция 1",
    complex: "АТ-РД-КЖ1-1-00",
    location: "00",
    marka: "КЖ1",
    sheet: "АТ-РД-КЖ1-1-00-1",
    sheet_raw: "АТ-РД-КЖ1-1-00-1.pdf",
    sheet_number: "1",
    sheet_name: "Общие данные",
    created: "2026-01-11T09:00:00",
    fix_date: null,
    category: null,
    category_date: null,
    category_user: null,
    category_version: 1,
    holder: "ours",
    our_status: "new",
    our_bucket: "≤10",
    customer_bucket: null,
    category_flag: "new_in_progress",
    due_date: "2026-01-25",
    days_overdue_work: 0,
    days_waiting_customer: 0,
    vitro_guid: null,
    vitro_version: null,
    ...patch,
  }
}

function lastGetParams(path: string): Record<string, unknown> | undefined {
  const call = [...get.mock.calls].reverse().find(([url]) => String(url).includes(path))
  return call?.[1]?.params as Record<string, unknown> | undefined
}

/** Ошибка-конверт axios в том виде, в каком её видит `toApiError`. */
function apiError(status: number, detail: string) {
  return Object.assign(new Error(`Request failed with status code ${status}`), {
    isAxiosError: true,
    response: { status, data: { detail } },
  })
}

function renderPage() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 }, mutations: { retry: false } },
  })
  return render(
    <ToastHost>
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={[`/projects/${PROJECT}/cde`]}>
          <Routes>
            <Route path="/projects/:id/cde" element={<CdeTrackerPage />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>
    </ToastHost>,
  )
}

beforeEach(() => {
  get.mockReset()
  patch.mockReset()
  get.mockImplementation(async (url: string) => {
    if (url === `/projects/${PROJECT}`) {
      return { data: { id: PROJECT, name: "Проект" } }
    }
    if (url === "/cde/meta") {
      return {
        data: { enabled: true, source: "vitro", ready: true, sync_enabled: true },
      }
    }
    if (url.includes("/filters")) {
      return {
        data: {
          disciplines: [],
          sections: [],
          complexes: [],
          locations: [],
          marks: [],
          remark_statuses: [],
          sheet_groups: [],
          categories: [],
        },
      }
    }
    if (url.includes("/comments")) {
      return {
        data: { items: [makeComment(101), makeComment(102, { author: "Петров" })], total: 2, page: 1, page_size: 50 },
      }
    }
    return { data: {} }
  })
})

describe("CDE-tracker: реестр замечаний — сортировка, виртуализация, конфликт версий", () => {
  it("клик по заголовку колонки меняет серверную сортировку и страницу", async () => {
    renderPage()
    const user = userEvent.setup()
    await screen.findByTestId("cde-total")

    expect(lastGetParams("/comments")?.sort).toBe("id")
    expect(lastGetParams("/comments")?.order).toBe("asc")

    await user.click(screen.getByRole("button", { name: /Автор/ }))
    await waitFor(() => {
      expect(lastGetParams("/comments")?.sort).toBe("author")
      expect(lastGetParams("/comments")?.order).toBe("asc")
    })

    await user.click(screen.getByRole("button", { name: /Автор/ }))
    await waitFor(() => {
      expect(lastGetParams("/comments")?.sort).toBe("author")
      expect(lastGetParams("/comments")?.order).toBe("desc")
    })
  })

  it("длинная страница виртуализируется: видно окно строк и нижняя распорка", async () => {
    const items = Array.from({ length: 50 }, (_, i) =>
      makeComment(100 + i, { comment: `Замечание ${100 + i}` }),
    )
    get.mockImplementation(async (url: string) => {
      if (url === `/projects/${PROJECT}`) return { data: { id: PROJECT, name: "Проект" } }
      if (url === "/cde/meta") {
        return { data: { enabled: true, source: "vitro", ready: true, sync_enabled: true } }
      }
      if (url.includes("/filters")) {
        return {
          data: {
            disciplines: [],
            sections: [],
            complexes: [],
            locations: [],
            marks: [],
            remark_statuses: [],
            sheet_groups: [],
            categories: [],
          },
        }
      }
      if (url.includes("/comments")) {
        return { data: { items, total: 200, page: 1, page_size: 50 } }
      }
      return { data: {} }
    })
    renderPage()
    await screen.findByTestId("cde-total")
    // из 50 строк отрисовано только окно видимости (меньше 50)
    const rendered = screen.getAllByText(/^Замечание \d+$/)
    expect(rendered.length).toBeGreaterThan(0)
    expect(rendered.length).toBeLessThan(items.length)
    // нижняя распорка держит полную высоту списка
    expect(screen.getByTestId("cde-spacer-bottom")).toBeTruthy()
  })

  it("наблюдатель видит категории только для чтения (без селекта)", async () => {
    auth.user = { ...auth.user, role: "OBSERVER" }
    try {
      renderPage()
      await screen.findByTestId("cde-total")
      expect(screen.queryByRole("combobox", { name: /Категория замечания/ })).toBeNull()
    } finally {
      auth.user = { ...auth.user, role: "GIP" }
    }
  })

  it("конфликт версий при смене категории (409) показывает тост и не ломает страницу", async () => {
    patch.mockRejectedValue(apiError(409, "Версия устарела"))
    renderPage()
    const user = userEvent.setup()
    await screen.findByTestId("cde-total")

    // открываем селект категории первой строки и выбираем значение
    await user.click(screen.getByRole("combobox", { name: /Категория замечания 101/ }))
    await user.click(await screen.findByRole("option", { name: "Принято/корректное" }))

    await waitFor(() => {
      expect(patch).toHaveBeenCalledWith(
        `/cde/projects/${PROJECT}/comments/101/category`,
        { category: "Принято/корректное", version: 1 },
      )
    })
    expect(await screen.findByText("Конфликт версий")).toBeTruthy()
    expect(await screen.findByText("Версия устарела")).toBeTruthy()
    // после 409 реестр перечитывается с сервера (восстановление после конфликта)
    await waitFor(() => {
      const commentCalls = get.mock.calls.filter(([url]) =>
        String(url).includes("/comments"),
      )
      expect(commentCalls.length).toBeGreaterThanOrEqual(2)
    })
    // таблица осталась на месте
    expect(screen.getByTestId("cde-total")).toBeTruthy()
  })

  it("ошибка сохранения категории (500) показывает тост", async () => {
    patch.mockRejectedValue(apiError(500, "Сбой сервера"))
    renderPage()
    const user = userEvent.setup()
    await screen.findByTestId("cde-total")

    await user.click(screen.getByRole("combobox", { name: /Категория замечания 101/ }))
    await user.click(await screen.findByRole("option", { name: "Принято/корректное" }))
    expect(await screen.findByText("Не удалось сохранить категорию")).toBeTruthy()
    expect(await screen.findByText("Сбой сервера")).toBeTruthy()
  })
})
