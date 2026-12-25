import { Link } from "react-router-dom"

/**
 * Вкладки раздела «Агенты» (волна 2.5): «Запуски и история» и «Конструктор
 * графов». Обе живут под `/projects/:projectId/agents`, поэтому пункт ленты
 * разделов проекта «Агенты» активен на обеих.
 */
export interface AgentWorkspaceTabsProps {
  projectId: string
  active: "editor" | "runs"
}

const TAB_CLASS =
  "inline-flex h-8 items-center rounded-md px-2.5 text-body transition-colors focus-visible:outline-none focus-visible:shadow-ring"
const ACTIVE_CLASS = "bg-secondary font-medium text-secondary-foreground"
const IDLE_CLASS = "text-muted-foreground hover:bg-muted hover:text-foreground"

export function AgentWorkspaceTabs({ projectId, active }: AgentWorkspaceTabsProps) {
  const base = `/projects/${encodeURIComponent(projectId)}/agents`
  const tabs: { key: "editor" | "runs"; label: string; to: string; testId: string }[] = [
    { key: "runs", label: "Запуски и история", to: `${base}/runs`, testId: "agent-workspace-tab-runs" },
    { key: "editor", label: "Конструктор графов", to: base, testId: "agent-workspace-tab-editor" },
  ]
  return (
    <nav aria-label="Разделы рабочего места агентов" className="flex flex-wrap items-center gap-1">
      {tabs.map((tab) => {
        const isActive = tab.key === active
        return (
          <Link
            key={tab.key}
            to={tab.to}
            data-testid={tab.testId}
            aria-current={isActive ? "page" : undefined}
            className={`${TAB_CLASS} ${isActive ? ACTIVE_CLASS : IDLE_CLASS}`}
          >
            {tab.label}
          </Link>
        )
      })}
    </nav>
  )
}
