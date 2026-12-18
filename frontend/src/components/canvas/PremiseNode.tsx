import { Handle, Position } from "@xyflow/react"
import { Trash2, TriangleAlert } from "lucide-react"
import type { Premise } from "@/api/premiseApi"
import { Badge } from "@/components/ui/badge"

const CATEGORY_LABELS: Record<string, string> = {
  contract: "Договор",
  tz: "ТЗ",
  customer_requirement: "Требование заказчика",
  source_data: "Исходные данные",
  norm: "Нормативные",
  npa: "НПА",
  bureaucracy: "Бюрократия",
  internal: "Внутренние",
}

/**
 * Узел вводной на канвасе (Спека §4.8).
 *
 * Карточка узла — на токенах (`surface`, `line`), категория — Badge-токен без
 * самодельных палитр. Кнопка удаления приходит только при праве записи:
 * OBSERVER её не видит (onDelete не передаётся).
 */
export function PremiseNode({
  data,
}: {
  data: { premise: Premise; onDelete?: (premiseId: string) => void }
}) {
  const p = data.premise
  const onDelete = data.onDelete

  return (
    <div className="relative min-w-[200px] max-w-[280px] rounded-lg border border-line bg-surface p-3 shadow-1">
      {onDelete && (
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation()
            onDelete(p.id)
          }}
          className="absolute right-1 top-1 rounded-sm p-1 text-muted-foreground transition-colors hover:bg-status-attention-subtle hover:text-status-attention focus-visible:outline-none focus-visible:shadow-ring"
          title="Удалить вводную"
          aria-label={`Удалить вводную «${p.name}»`}
        >
          <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      )}
      <div className="mb-1">
        <Badge variant="secondary">
          {CATEGORY_LABELS[p.category] ?? p.category}
        </Badge>
      </div>
      <div className="text-body font-medium">{p.name}</div>
      {p.source && (
        <div className="mt-1 text-caption text-muted-foreground">{p.source}</div>
      )}
      {p.valid_until && (
        <div className="mt-1 flex items-center gap-1 text-caption text-status-attention-on">
          <TriangleAlert className="size-3" aria-hidden="true" />
          до {p.valid_until}
        </div>
      )}
      <Handle type="source" position={Position.Right} />
    </div>
  )
}
