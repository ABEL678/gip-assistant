/**
 * Памятка «Как создать агента: 5 шагов» на вкладке «Агенты» (рабочее место,
 * `/projects/:projectId/agents/runs`). Сворачиваемый блок на нативном
 * `<details>`: раскрыт по умолчанию, доступен с клавиатуры, без новых
 * зависимостей.
 */
const STEPS = [
  "Выберите шаблон или создайте граф.",
  "Отредактируйте узлы и связи в редакторе и сохраните.",
  "Заполните вход и нажмите «Запустить».",
  "При паузе HITL одобрите, отклоните или отредактируйте решение.",
  "Смотрите статус, трассу и replay.",
] as const

export function AgentBuilderGuide() {
  return (
    <details
      open
      data-testid="agent-builder-guide"
      className="group rounded-lg border border-border bg-card px-3 py-2 text-body"
    >
      <summary className="flex cursor-pointer list-none items-center gap-1.5 rounded-md py-1 font-medium text-foreground focus-visible:outline-none focus-visible:shadow-ring [&::-webkit-details-marker]:hidden">
        <span
          aria-hidden="true"
          className="inline-block w-4 text-center text-muted-foreground transition-transform group-open:rotate-90"
        >
          ▸
        </span>
        Как создать агента: 5 шагов
      </summary>
      <ol className="ml-5 mt-1 list-decimal space-y-1 text-muted-foreground">
        {STEPS.map((step) => (
          <li key={step}>{step}</li>
        ))}
      </ol>
      <p className="ml-5 mt-2 text-muted-foreground">
        Графы и запуски хранятся в СОД: созданное в СОД видно здесь, а созданное здесь — в СОД.
      </p>
    </details>
  )
}
