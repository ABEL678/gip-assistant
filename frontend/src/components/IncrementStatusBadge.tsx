import type { ReactNode } from "react"
import {
  CircleCheck,
  CircleDashed,
  CircleX,
  Clock,
  LoaderCircle,
  TriangleAlert,
} from "lucide-react"
import { StatusBadge } from "@/components/StatusBadge"
import type { IncrementStatus } from "@/api/releaseStageApi"
import { INCREMENT_STATUS_LABELS } from "@/api/spineDictionary"
import { INCREMENT_STATUS_TONE } from "@/lib/statusTones"

const STATUS_ICONS: Record<IncrementStatus, ReactNode> = {
  draft: <CircleDashed />,
  ready: <LoaderCircle />,
  presented: <Clock />,
  accepted: <CircleCheck />,
  accepted_with_remarks: <TriangleAlert />,
  rejected: <CircleX />,
}

interface IncrementStatusBadgeProps {
  status?: IncrementStatus | null
  className?: string
}

/**
 * Статус комплекта из К3 по словарю (Т1/Т4, Спека §4.5).
 *
 * Бейдж — StatusBadge на токенах: «иконка + текст», статус не передаётся
 * одним цветом. Неизвестный код статуса не роняет экран (ТЗ §8.7).
 */
export function IncrementStatusBadge({
  status,
  className,
}: IncrementStatusBadgeProps) {
  if (!status) {
    return <span className="text-muted-foreground">—</span>
  }
  return (
    <StatusBadge
      className={className}
      tone={INCREMENT_STATUS_TONE[status] ?? "wait"}
      icon={STATUS_ICONS[status] ?? <CircleDashed />}
      label={INCREMENT_STATUS_LABELS[status] ?? status}
    />
  )
}
