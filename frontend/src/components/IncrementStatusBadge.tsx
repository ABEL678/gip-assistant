import { Badge } from "@/components/ui/badge"
import { cn } from "@/lib/utils"
import type { IncrementStatus } from "@/api/releaseStageApi"
import {
  INCREMENT_STATUS_LABELS,
  INCREMENT_STATUS_TONE,
  LEGACY_SPINE_STATUS_CLASSES,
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
        tone ? LEGACY_SPINE_STATUS_CLASSES[tone] : toneClass("neutral"),
        "border-transparent",
        className,
      )}
    >
      {INCREMENT_STATUS_LABELS[status] ?? status}
    </Badge>
  )
}
