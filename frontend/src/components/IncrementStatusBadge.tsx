import { Badge } from "@/components/ui/badge"
import { cn } from "@/lib/utils"
import type { IncrementStatus } from "@/api/releaseStageApi"
import {
  INCREMENT_STATUS_LABELS,
  INCREMENT_STATUS_TONE,
  STATUS_TONE,
  toneClass,
} from "@/api/spineDictionary"

interface IncrementStatusBadgeProps {
  status?: IncrementStatus | null
  className?: string
}

/** Статус комплекта из К3 по словарю (Т1/Т4). */
export function IncrementStatusBadge({
  status,
  className,
}: IncrementStatusBadgeProps) {
  if (!status) {
    return <span className="text-muted-foreground">—</span>
  }
  const tone = INCREMENT_STATUS_TONE[status]
  return (
    <Badge
      className={cn(
        tone ? STATUS_TONE[tone] : toneClass("neutral"),
        "border-transparent",
        className,
      )}
    >
      {INCREMENT_STATUS_LABELS[status] ?? status}
    </Badge>
  )
}
