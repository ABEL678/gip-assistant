import { Badge } from "@/components/ui/badge"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import {
  PRIORITY_QUADRANT_LABELS,
  type PriorityMatrixEntry,
  type PriorityQuadrant,
} from "@/api/matrixApi"
import { usePriorityMatrix } from "@/hooks/useMatrix"

/**
 * Проекция Эйзенхауэра «важность × срочность» (пакет 1 методик, шаг 1.4).
 *
 * Read-only: квадрант, важность и срочность вычисляет backend из существующих
 * данных (приоритет, срок, блокирующий RFI, связь с целью высокого
 * приоритета). Ручного ввода квадранта здесь нет — только показ и причина
 * (`reasons`), по которой задача попала в квадрант.
 */

const QUADRANTS: { key: PriorityQuadrant; tone: string }[] = [
  { key: "do_now", tone: "border-red-300 bg-red-50/40" },
  { key: "schedule", tone: "border-blue-300 bg-blue-50/40" },
  { key: "delegate", tone: "border-amber-300 bg-amber-50/40" },
  { key: "later", tone: "border-border bg-muted/30" },
]

function formatDeadline(deadline: string | null): string {
  if (!deadline) return "срок не задан"
  return `срок: ${new Date(deadline).toLocaleDateString("ru-RU")}`
}

function EntryRow({ entry }: { entry: PriorityMatrixEntry }) {
  return (
    <div className="rounded-md border bg-background p-2 text-xs">
      <div className="flex items-start justify-between gap-2">
        <span className="font-medium break-words">{entry.title}</span>
        {entry.priority !== null && (
          <Badge variant="outline" className="shrink-0 text-[11px]">
            приоритет {entry.priority}
          </Badge>
        )}
      </div>
      <div className="text-muted-foreground mt-0.5">{formatDeadline(entry.deadline)}</div>
      {entry.reasons.length > 0 && (
        <ul className="mt-1 space-y-0.5 text-[11px] text-muted-foreground">
          {entry.reasons.map((reason, index) => (
            <li key={index}>• {reason}</li>
          ))}
        </ul>
      )}
    </div>
  )
}

export function PriorityMatrixPanel({ projectId }: { projectId: string }) {
  const { data, isPending, isError, error } = usePriorityMatrix(projectId)

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Важность × срочность (Эйзенхауэр)</CardTitle>
        <p className="text-xs text-muted-foreground">
          Проекция по данным задач: приоритет, срок, блокирующий RFI, связь с целью.
          Ручной ввод квадранта не предусмотрен.
        </p>
      </CardHeader>
      <CardContent>
        {isPending ? (
          <p className="text-muted-foreground text-sm">Загрузка проекции...</p>
        ) : isError ? (
          <p className="text-destructive text-sm">
            Ошибка загрузки проекции: {(error as Error).message}
          </p>
        ) : !data || data.entries.length === 0 ? (
          <p className="text-muted-foreground text-sm">
            Нет данных для проекции: в проекте пока нет задач или у них не заполнены
            приоритет и срок.
          </p>
        ) : (
          <div className="space-y-3">
            <p className="text-xs text-muted-foreground">
              Срочно — просрочка, срок не дальше {data.urgent_working_days} раб. дн. или
              блокирующий RFI; важно — приоритет ≤ 2 или связь с целью высокого
              приоритета.
            </p>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {QUADRANTS.map((quadrant) => {
                const entries = data.entries.filter(
                  (entry) => entry.quadrant === quadrant.key,
                )
                return (
                  <div
                    key={quadrant.key}
                    className={`rounded-md border p-3 ${quadrant.tone}`}
                  >
                    <div className="flex items-center justify-between mb-2">
                      <h3 className="text-sm font-semibold">
                        {PRIORITY_QUADRANT_LABELS[quadrant.key]}
                      </h3>
                      <Badge variant="secondary" className="text-[11px]">
                        {entries.length}
                      </Badge>
                    </div>
                    {entries.length === 0 ? (
                      <p className="text-xs text-muted-foreground">Нет задач</p>
                    ) : (
                      <div className="space-y-2 max-h-72 overflow-y-auto">
                        {entries.map((entry) => (
                          <EntryRow key={entry.task_id} entry={entry} />
                        ))}
                      </div>
                    )}
                  </div>
                )
              })}
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  )
}
