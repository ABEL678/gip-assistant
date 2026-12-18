import type { ReactNode } from "react"
import { type Change } from "@/api/revisionApi"
import { StatusBadge, type StatusTone } from "@/components/StatusBadge"
import { Button } from "@/components/ui/button"
import { TableCell, TableRow } from "@/components/ui/table"
import { Check, CircleDashed, CircleMinus, CirclePlus, PencilLine } from "lucide-react"

/**
 * Статус изменения → смысловой тон StatusBadge (Спека §2.3, §4.5):
 * добавлено — done, удалено — attention, изменено — review, без изменений — wait.
 * Иконка + текст: статус не передаётся одним цветом (ТЗ §8.1.2).
 */
const STATUS_CONFIG: Record<
  Change["status"],
  { tone: StatusTone; label: string; icon: ReactNode }
> = {
  added: { tone: "done", label: "Добавлено", icon: <CirclePlus /> },
  removed: { tone: "attention", label: "Удалено", icon: <CircleMinus /> },
  changed: { tone: "review", label: "Изменено", icon: <PencilLine /> },
  unchanged: { tone: "wait", label: "Без изменений", icon: <CircleDashed /> },
}

// Неизвестный код статуса не должен ронять экран (ТЗ §8.7).
const UNKNOWN_STATUS = {
  tone: "wait" as StatusTone,
  label: "Неизвестный статус",
  icon: <CircleDashed />,
}

interface ChangeRowProps {
  change: Change
  onDecide?: (change: Change) => void
}

export function ChangeRow({ change, onDecide }: ChangeRowProps) {
  const statusConfig = STATUS_CONFIG[change.status] ?? {
    ...UNKNOWN_STATUS,
    label: change.status || UNKNOWN_STATUS.label,
  }
  const showDecideButton = change.status !== "unchanged" && !!onDecide

  return (
    <TableRow>
      <TableCell className="py-3 font-medium whitespace-normal text-body">
        {change.field}
      </TableCell>
      <TableCell
        className="max-w-[220px] truncate py-3 text-body text-muted-foreground"
        title={change.old_value ?? undefined}
      >
        {change.old_value ?? "—"}
      </TableCell>
      <TableCell
        className="max-w-[220px] truncate py-3 text-body"
        title={change.new_value ?? undefined}
      >
        {change.new_value ?? "—"}
      </TableCell>
      <TableCell className="py-3">
        <StatusBadge
          tone={statusConfig.tone}
          icon={statusConfig.icon}
          label={statusConfig.label}
        />
      </TableCell>
      <TableCell className="py-3">
        {showDecideButton ? (
          <Button
            variant="ghost"
            size="sm"
            onClick={(e) => {
              e.stopPropagation()
              onDecide?.(change)
            }}
          >
            <Check aria-hidden="true" />
            Принять решение
          </Button>
        ) : (
          <span className="text-caption text-muted-foreground">—</span>
        )}
      </TableCell>
    </TableRow>
  )
}
