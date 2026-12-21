import type { ReactNode } from "react"
import { Link } from "react-router-dom"
import {
  type Rfi,
  type RfiState,
  RFI_STATE_LABELS,
  formatIsoDate,
} from "@/api/rfiApi"
import { Card, CardHeader, CardContent, CardFooter, CardTitle } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import { StatusBadge } from "@/components/StatusBadge"
import { RFI_STATE_TONE } from "@/lib/statusTones"
import { formatActor, formatDecisionTimestamp } from "@/lib/decisionTrace"
import {
  CircleCheck,
  CircleDashed,
  CircleX,
  ExternalLink,
  MessageSquare,
  Pencil,
  Send,
  Trash2,
  TriangleAlert,
} from "lucide-react"

const STATE_ICONS: Record<RfiState, ReactNode> = {
  open: <CircleDashed />,
  sent: <Send />,
  answered: <MessageSquare />,
  registered: <CircleCheck />,
  closed: <CircleX />,
  escalated: <TriangleAlert />,
}

interface RfiCardProps {
  rfi: Rfi
  causeLabel: string | null
  /** Ссылка на причину RFI: карточку цели или реестр решений. */
  causeHref?: string | null
  premiseLabels: string[]
  onEdit: (rfi: Rfi) => void
  onDelete: (rfiId: string) => void
  /** Ролевой гейт: OBSERVER не видит действий записи (ТЗ §5.4, §8.6). */
  canWrite?: boolean
  /** Идёт удаление этого RFI. */
  deleting?: boolean
}

function todayISO(): string {
  const now = new Date()
  const month = String(now.getMonth() + 1).padStart(2, "0")
  const day = String(now.getDate()).padStart(2, "0")
  return `${now.getFullYear()}-${month}-${day}`
}

export function RfiCard({
  rfi,
  causeLabel,
  causeHref = null,
  premiseLabels,
  onEdit,
  onDelete,
  canWrite = true,
  deleting = false,
}: RfiCardProps) {
  const { id, title, rfi_due_date, rfi_state, created_at } = rfi

  // Сравнение ISO-строк YYYY-MM-DD с локальной датой — без TZ-сдвигов.
  const overdue =
    rfi_due_date !== null &&
    rfi_due_date < todayISO() &&
    !["closed", "registered"].includes(rfi_state)

  return (
    <Card className="transition-shadow hover:shadow-2 focus-within:shadow-ring">
      <CardHeader className="flex flex-row items-start justify-between gap-3">
        <CardTitle className="flex-1 text-base">{title}</CardTitle>
        <StatusBadge
          tone={RFI_STATE_TONE[rfi_state] ?? "wait"}
          icon={STATE_ICONS[rfi_state] ?? <CircleDashed />}
          label={RFI_STATE_LABELS[rfi_state] ?? rfi_state}
        />
      </CardHeader>

      <CardContent className="space-y-3 text-sm">
        <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
          <dt className="text-muted-foreground">Причина</dt>
          <dd className="min-w-0">
            {causeLabel ? (
              causeHref ? (
                <Link
                  to={causeHref}
                  className="inline-flex items-center gap-1 rounded-sm text-primary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:shadow-ring"
                >
                  <ExternalLink aria-hidden="true" className="size-3.5" />
                  {causeLabel}
                </Link>
              ) : (
                causeLabel
              )
            ) : (
              <span className="text-muted-foreground">нет данных</span>
            )}
          </dd>

          <dt className="text-muted-foreground">Срок</dt>
          <dd className="flex flex-wrap items-center gap-2">
            <span
              className={
                !rfi_due_date ? "text-muted-foreground" : undefined
              }
            >
              {formatIsoDate(rfi_due_date)}
            </span>
            {overdue ? (
              <span className="inline-flex items-center gap-1 text-caption font-medium text-status-attention-on">
                <TriangleAlert
                  aria-hidden="true"
                  className="size-3.5 text-status-attention"
                />
                просрочен
              </span>
            ) : null}
          </dd>

          <dt className="text-muted-foreground">Создан</dt>
          <dd>
            {created_at
              ? new Date(created_at).toLocaleDateString("ru-RU")
              : "нет данных"}
          </dd>
        </dl>

        <div className="flex flex-wrap items-center gap-1">
          <span className="text-muted-foreground">Связи:</span>
          {premiseLabels.length === 0 ? (
            <span className="text-muted-foreground">нет данных</span>
          ) : (
            <>
              {premiseLabels.slice(0, 3).map((label, index) => (
                <Badge key={`${label}-${index}`} variant="secondary">
                  {label}
                </Badge>
              ))}
              {premiseLabels.length > 3 && (
                <Badge variant="outline">+{premiseLabels.length - 3}</Badge>
              )}
            </>
          )}
        </div>

        {/* След «утверждено из предложения» (G-B06): только если сервер его отдал. */}
        {rfi.source_proposal_id ? (
          <section
            aria-label="След утверждения из предложения"
            className="space-y-1.5 rounded-md border border-line bg-surface-sunken px-3 py-2 text-caption text-foreground"
          >
            <StatusBadge
              tone="done"
              icon={<CircleCheck />}
              label="Утверждено из предложения"
              title="RFI создан утверждением предложения системы"
            />
            <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5">
              <dt className="text-muted-foreground">Предложение</dt>
              <dd className="break-all">{rfi.source_proposal_id}</dd>
              <dt className="text-muted-foreground">Кто утвердил</dt>
              <dd className="break-all">{formatActor(rfi.proposal_approved_by)}</dd>
              <dt className="text-muted-foreground">Когда</dt>
              <dd>{formatDecisionTimestamp(rfi.proposal_approved_at)}</dd>
            </dl>
          </section>
        ) : null}
      </CardContent>

      {canWrite ? (
        <CardFooter className="flex-wrap gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={(e) => {
              e.stopPropagation()
              onEdit(rfi)
            }}
            disabled={deleting}
          >
            <Pencil aria-hidden="true" /> Изменить
          </Button>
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
