import type { ReactNode } from "react"
import {
  CircleCheck,
  CircleDashed,
  LoaderCircle,
  Send,
  ShieldCheck,
} from "lucide-react"
import { StatusBadge } from "@/components/StatusBadge"
import type { ManagementDecisionStatus } from "@/api/releaseStageApi"
import { MANAGEMENT_DECISION_STATUS_LABELS } from "@/api/spineDictionary"
import { MANAGEMENT_DECISION_STATUS_TONE } from "@/lib/statusTones"

/** Иконки пяти шагов: «иконка + текст» (ТЗ §8.1.2, Спека §4.5). */
const STATUS_ICONS: Record<ManagementDecisionStatus, ReactNode> = {
  proposed: <CircleDashed />,
  approved: <CircleCheck />,
  sent: <Send />,
  implemented: <ShieldCheck />,
  verified: <CircleCheck />,
}

/**
 * Бейдж статуса ManagementDecision: иконка + текст (статус не только цветом).
 * Общий для карточки решения этапа и проектного списка решений (G-B08).
 */
export function DecisionStatusBadge({
  status,
}: {
  status: ManagementDecisionStatus
}) {
  return (
    <StatusBadge
      tone={MANAGEMENT_DECISION_STATUS_TONE[status] ?? "wait"}
      icon={STATUS_ICONS[status] ?? <LoaderCircle />}
      label={MANAGEMENT_DECISION_STATUS_LABELS[status] ?? status}
    />
  )
}
