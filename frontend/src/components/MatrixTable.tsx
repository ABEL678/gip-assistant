import { useMemo } from "react"
import { Grid3x3 } from "lucide-react"
import type { CrossTask } from "@/api/matrixApi"
import { EmptyState } from "@/components/EmptyState"
import { MatrixCell } from "./MatrixCell"

interface MatrixTableProps {
  crossTasks: CrossTask[]
  onCellClick: (
    crossTask: CrossTask | null,
    fromSection: string,
    toSection: string,
  ) => void
}

export function MatrixTable({ crossTasks, onCellClick }: MatrixTableProps) {
  // Собираем все разделы из cross_tasks
  const sections = useMemo(() => {
    const set = new Set<string>()
    crossTasks.forEach((ct) => {
      set.add(ct.from_section_code)
      set.add(ct.to_section_code)
    })
    return Array.from(set).sort()
  }, [crossTasks])

  // Индексируем по (from, to)
  const matrixMap = useMemo(() => {
    const map = new Map<string, CrossTask>()
    crossTasks.forEach((ct) => {
      map.set(`${ct.from_section_code}|${ct.to_section_code}`, ct)
    })
    return map
  }, [crossTasks])

  if (sections.length === 0) {
    return (
      <EmptyState
        icon={<Grid3x3 />}
        title="Матрица пуста"
        hint="Импортируйте задачи с заполненными полями «Раздел (от кого)» и «Получатель (кому)», затем нажмите «Сгенерировать матрицу»."
      />
    )
  }

  return (
    <div className="overflow-x-auto">
      <table className="border-collapse">
        <caption className="sr-only">
          Матрица смежников: {sections.length} разделов,{" "}
          {crossTasks.length} пар с задачами
        </caption>
        <thead>
          <tr>
            <th
              scope="col"
              className="sticky left-0 z-10 min-w-[80px] border-r border-b bg-background p-2 text-left text-caption font-medium text-muted-foreground"
            >
              от кого ↓ / кому →
            </th>
            {sections.map((to) => (
              <th
                key={to}
                scope="col"
                className="min-w-[80px] border-r border-b bg-muted/30 p-2 text-center text-caption font-semibold"
              >
                {to}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {sections.map((from) => (
            <tr key={from}>
              <th
                scope="row"
                className="sticky left-0 z-10 min-w-[80px] border-r border-b bg-muted/30 p-2 text-left text-caption font-semibold"
              >
                {from}
              </th>
              {sections.map((to) => {
                const ct = matrixMap.get(`${from}|${to}`) || null
                const isDiagonal = from === to
                if (isDiagonal) {
                  return (
                    <td
                      key={to}
                      className="w-20 border-r border-b bg-muted/50"
                      title="Диагональ — направление совпадает"
                    >
                      <span className="sr-only">
                        {from} → {to}: направление совпадает
                      </span>
                    </td>
                  )
                }
                return (
                  <td key={to} className="w-20 p-0">
                    <MatrixCell
                      crossTask={ct}
                      fromSection={from}
                      toSection={to}
                      onClick={onCellClick}
                    />
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
