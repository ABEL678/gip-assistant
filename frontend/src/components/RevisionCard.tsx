import { Link } from "react-router-dom"
import { BellRing, Eye, Trash2, TriangleAlert } from "lucide-react"
import { type Revision } from "@/api/revisionApi"
import { formatIsoDate } from "@/api/rfiApi"
import { Card, CardHeader, CardContent, CardFooter, CardTitle } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { StatusBadge } from "@/components/StatusBadge"

/** ISO-дата/время → «ДД.ММ.ГГГГ» без TZ-сдвигов (ТЗ §8.5). */
function formatDate(value: string | null): string {
  if (!value) return "—"
  return formatIsoDate(value.slice(0, 10))
}

interface RevisionCardProps {
  revision: Revision
  /** Маршрут ревизии для «Открыть»; без него ссылка не показывается. */
  openTo?: string
  /** Удаление; без него кнопка скрыта (OBSERVER, страница разбора diff). */
  onDelete?: (id: string) => void
  /** Идёт удаление — кнопка заблокирована. */
  deleting?: boolean
}

export function RevisionCard({
  revision,
  openTo,
  onDelete,
  deleting = false,
}: RevisionCardProps) {
  const { id, version, date, source, notified, stop_flag, created_at } = revision

  return (
    <Card className="transition-shadow hover:shadow-2 focus-within:shadow-ring">
      <CardHeader className="pb-3">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <CardTitle className="text-base leading-tight tabular-nums">
            Ревизия v{version}
          </CardTitle>
          <div className="flex flex-wrap items-center gap-1.5">
            {notified ? (
              <StatusBadge
                tone="done"
                icon={<BellRing />}
                label="Уведомил"
                title="Уведомление о ревизии отправлено"
              />
            ) : null}
            {stop_flag ? (
              <StatusBadge
                tone="attention"
                icon={<TriangleAlert />}
                label="Стоп-флаг"
                title="Ревизия помечена стоп-флагом"
              />
            ) : null}
          </div>
        </div>
      </CardHeader>

      <CardContent className="space-y-2 text-body text-muted-foreground">
        {date ? (
          <p>
            Дата:{" "}
            <span className="tabular-nums text-foreground">
              {formatDate(date)}
            </span>
          </p>
        ) : null}
        {source ? (
          <p>
            Источник: <span className="text-foreground">{source}</span>
          </p>
        ) : null}
        <p className="text-caption tabular-nums">
          Создана: {formatDate(created_at)}
        </p>
      </CardContent>

      {openTo || onDelete ? (
        <CardFooter className="gap-2 pt-2">
          {openTo ? (
            <Button asChild variant="outline" size="sm">
              <Link to={openTo}>
                <Eye aria-hidden="true" />
                Открыть
              </Link>
            </Button>
          ) : null}
          {onDelete ? (
            <Button
              variant="destructive"
              size="sm"
              disabled={deleting}
              onClick={() => onDelete(id)}
            >
              <Trash2 aria-hidden="true" />
              Удалить
            </Button>
          ) : null}
        </CardFooter>
      ) : null}
    </Card>
  )
}
