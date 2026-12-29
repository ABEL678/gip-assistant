import { useSyncExternalStore } from "react"
import { Link, useLocation } from "react-router-dom"
import {
  getAgentBuilderAvailability,
  subscribeAgentBuilderAvailability,
} from "@/lib/agentBuilderAvailability"

/**
 * Лента разделов проекта (шаг 4 Спеки, §5.1/§7.1).
 *
 * Показывается только на `/projects/:id/*`, sticky под хедером 48px.
 * Ссылки ведут только на реальные маршруты из `App.tsx`. У раздела «Этапы»
 * индексного маршрута нет (`/stages/:stageId` — карточка этапа), поэтому
 * пункт ведёт на хаб проекта (блок «Релиз-этапы»), а активен на `/stages/…`.
 */

interface ProjectSection {
  key: string
  label: string
  /** Путь раздела относительно `/projects/:id` (пустая строка — обзор). */
  path: string
  /** Путь, который подсвечивает пункт; по умолчанию — `path` и его подпути. */
  activePath?: string
}

const PROJECT_SECTIONS: ProjectSection[] = [
  { key: "overview", label: "Обзор", path: "" },
  { key: "deadlines", label: "Что горит", path: "/deadlines" },
  { key: "premises", label: "Вводные", path: "/premises" },
  { key: "goals", label: "Цели", path: "/goals" },
  { key: "decisions", label: "Решения", path: "/decisions" },
  { key: "management-decisions", label: "Упр. решения", path: "/management-decisions" },
  { key: "actions", label: "Задачи", path: "/actions" },
  { key: "matrix", label: "Матрица", path: "/matrix" },
  { key: "rfis", label: "RFI", path: "/rfis" },
  { key: "agents", label: "Агенты", path: "/agents" },
  { key: "documents", label: "Документы", path: "/documents" },
  { key: "norms", label: "Нормы", path: "/norms" },
  { key: "stages", label: "Этапы", path: "", activePath: "/stages" },
  { key: "timeline", label: "Время", path: "/timeline" },
  { key: "cde", label: "CDE-tracker", path: "/cde" },
  { key: "entity-types", label: "Сущности", path: "/entity-types" },
  { key: "import", label: "Импорт", path: "/import" },
]

function isSectionActive(
  pathname: string,
  base: string,
  section: ProjectSection,
): boolean {
  if (section.key === "overview") {
    return pathname === base || pathname === `${base}/`
  }
  const sectionPath = `${base}${section.activePath ?? section.path}`
  return pathname === sectionPath || pathname.startsWith(`${sectionPath}/`)
}

const ITEM_CLASS =
  "inline-flex h-7 shrink-0 items-center whitespace-nowrap rounded-md px-2 text-[13px] focus-visible:outline-none focus-visible:shadow-ring"
const ACTIVE_ITEM_CLASS = "bg-secondary font-medium text-secondary-foreground"
const IDLE_ITEM_CLASS =
  "text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"

export function ProjectSectionNav() {
  const location = useLocation()

  const match = location.pathname.match(/^\/projects\/([^/]+)(?:\/|$)/)
  const projectId = match?.[1]
  const base = projectId ? `/projects/${projectId}` : ""

  // Интеграция К7 выключена (meta.enabled=false) → вкладка «Агенты» скрыта.
  // Пока флаг неизвестен (undefined), вкладка остаётся видимой.
  const agentBuilderAvailability = useSyncExternalStore(
    subscribeAgentBuilderAvailability,
    () => (projectId ? getAgentBuilderAvailability(projectId) : undefined),
    () => undefined,
  )
  const sections = PROJECT_SECTIONS.filter(
    (section) => !(section.key === "agents" && agentBuilderAvailability === false),
  )

  const activeKey = projectId
    ? (PROJECT_SECTIONS.find((section) =>
        isSectionActive(location.pathname, base, section),
      )?.key ?? null)
    : null

  if (!projectId) return null

  return (
    <nav
      aria-label="Разделы проекта"
      className="sticky top-row-comfort z-40 border-b border-hairline bg-card"
    >
      <div className="container mx-auto px-4">
        {/* Без overflow-x: на узкой ширине пункты переносятся на вторую строку. */}
        <div
          data-testid="project-sections"
          className="flex min-h-row-comfort flex-wrap items-center gap-0.5 py-1.5"
        >
          {sections.map((section) => {
            const isActive = section.key === activeKey
            return (
              <Link
                key={section.key}
                to={`${base}${section.path}`}
                aria-current={isActive ? "page" : undefined}
                className={`${ITEM_CLASS} ${isActive ? ACTIVE_ITEM_CLASS : IDLE_ITEM_CLASS}`}
              >
                {section.label}
              </Link>
            )
          })}
        </div>
      </div>
    </nav>
  )
}
