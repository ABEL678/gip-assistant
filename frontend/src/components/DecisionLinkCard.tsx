import { type DecisionLink, DECISION_LINK_TYPE_LABELS } from "@/api/decisionLinkApi"
import { formatIsoDate } from "@/api/rfiApi"
import { Card, CardHeader, CardContent, CardFooter, CardTitle } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import { Trash2, ArrowRight } from "lucide-react"

interface DecisionLinkCardProps {
  link: DecisionLink
  fromFormulation?: string
  toFormulation?: string
  onDelete: (id: string) => void
  /** Ролевой гейт: OBSERVER не видит действий записи (ТЗ §5.4, §6.6, §8.6). */
  canWrite?: boolean
  /** Идёт удаление этой связи. */
  deleting?: boolean
}

export function DecisionLinkCard({
  link,
  fromFormulation,
  toFormulation,
  onDelete,
  canWrite = true,
  deleting = false,
}: DecisionLinkCardProps) {
  const { id, link_type } = link

  return (
    <Card className="transition-shadow hover:shadow-2 focus-within:shadow-ring">
      <CardHeader className="flex flex-row items-start justify-between gap-3">
        <CardTitle className="text-base flex-1">
          <div className="flex items-center gap-2">
            <span className="line-clamp-1">
              {fromFormulation ?? link.from_decision_id.slice(0, 8)}
            </span>
            <ArrowRight aria-hidden="true" className="size-4 shrink-0" />
            <span className="line-clamp-1">
              {toFormulation ?? link.to_decision_id.slice(0, 8)}
            </span>
          </div>
        </CardTitle>
        {/* Тип связи — не статус, поэтому нейтральный бейдж, без статусных тонов. */}
        <Badge variant="outline">{DECISION_LINK_TYPE_LABELS[link_type] ?? link_type}</Badge>
      </CardHeader>

      <CardContent>
        <p className="text-caption text-muted-foreground">
          Связь создана:{" "}
          {formatIsoDate(link.created_at ? link.created_at.slice(0, 10) : null)}
        </p>
      </CardContent>

      {canWrite ? (
        <CardFooter>
          <Button
            variant="destructive"
            size="sm"
            onClick={(e) => {
              e.stopPropagation()
              onDelete(id)
            }}
            disabled={deleting}
          >
            <Trash2 aria-hidden="true" /> {deleting ? "Удаление…" : "Удалить"}
          </Button>
        </CardFooter>
      ) : null}
    </Card>
  )
}
