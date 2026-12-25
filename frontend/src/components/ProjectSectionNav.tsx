import { useEffect, useRef, useSyncExternalStore } from "react"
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
  {
    key: "management-decisions",
    label: "Управленческие решения",
    path: "/management-decisions",
  },
  { key: "actions", label: "Задачи и действия", path: "/actions" },
  { key: "matrix", label: "Матрица", path: "/matrix" },
  { key: "rfis", label: "RFI", path: "/rfis" },
  { key: "agents", label: "Агенты", path: "/agents" },
  { key: "documents", label: "Документы", path: "/documents" },
  { key: "norms", label: "Нормы", path: "/norms" },
  { key: "stages", label: "Этапы", path: "", activePath: "/stages" },
  { key: "timeline", label: "Время", path: "/timeline" },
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

export function ProjectSectionNav() {
  const location = useLocation()
  const activeRef = useRef<HTMLAnchorElement | null>(null)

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

  useEffect(() => {
    activeRef.current?.scrollIntoView({ block: "nearest", inline: "center" })
  }, [location.pathname])

  if (!projectId) return null

  return (
    <nav
      aria-label="Разделы проекта"
      className="sticky top-row-comfort z-40 border-b border-hairline bg-card"
    >
      <div className="container mx-auto px-4">
        <div className="flex min-h-row-comfort items-center gap-1 overflow-x-auto overflow-y-hidden py-2">
          {sections.map((section) => {
            const isActive = section.key === activeKey
            return (
              <Link
                key={section.key}
                ref={isActive ? activeRef : undefined}
                to={`${base}${section.path}`}
                aria-current={isActive ? "page" : undefined}
                className={
                  isActive
                    ? "inline-flex h-8 shrink-0 items-center whitespace-nowrap rounded-md bg-secondary px-2.5 text-body font-medium text-secondary-foreground focus-visible:outline-none focus-visible:shadow-ring"
                    : "inline-flex h-8 shrink-0 items-center whitespace-nowrap rounded-md px-2.5 text-body text-muted-foreground transition-colors hover:bg-muted hover:text-foreground focus-visible:outline-none focus-visible:shadow-ring"
                }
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
