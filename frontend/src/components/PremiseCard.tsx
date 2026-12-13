import { type Premise } from "@/api/premiseApi"
import { Card, CardHeader, CardContent, CardFooter, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Check, Pencil, Trash2 } from "lucide-react"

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

const CATEGORY_BADGE: Record<string, "default" | "secondary" | "outline"> = {
  contract: "default",
  tz: "default",
  customer_requirement: "secondary",
  source_data: "secondary",
  norm: "outline",
  npa: "outline",
  bureaucracy: "outline",
  internal: "default",
}

interface PremiseCardProps {
  premise: Premise
  onEdit: (premise: Premise) => void
  onDelete: (id: string) => void
  onAcknowledge?: (id: string) => void
}

export function PremiseCard({ premise, onEdit, onDelete, onAcknowledge }: PremiseCardProps) {
  const { id, name, category, source, date, link, valid_until, actual, mandatory, notified } = premise

  return (
    <Card className="hover:shadow-md transition-shadow">
      <CardHeader className="flex flex-row items-start justify-between gap-3">
        <CardTitle className="text-base flex-1">{name}</CardTitle>
        <Badge variant={CATEGORY_BADGE[category] ?? "secondary"}>
          {CATEGORY_LABELS[category] ?? category}
        </Badge>
      </CardHeader>

      <CardContent className="space-y-2 text-sm">
        {source && (
          <p className="text-muted-foreground">Источник: {source}</p>
        )}
        {date && (
          <p className="text-muted-foreground">Вступила: {date}</p>
        )}
        {valid_until && (
          <p className="text-muted-foreground">Действует до: {valid_until}</p>
        )}
        {link && (
          <a
            href={link}
            target="_blank"
            rel="noopener noreferrer"
            className="text-blue-500 hover:underline text-sm"
          >
            Ссылка на документ
          </a>
        )}
        <div className="flex gap-2 pt-1 flex-wrap">
          {!actual && <Badge variant="destructive">Не актуальна</Badge>}
          {!mandatory && <Badge variant="outline">Не обязательна</Badge>}
          {!notified && (
            <Badge variant="destructive">Изменено без уведомления</Badge>
          )}
        </div>
      </CardContent>

      {Object.keys(premise.data || {}).length > 0 && (
        <div className="px-6 pb-2 space-y-1">
          <p className="text-xs font-semibold text-muted-foreground">Данные:</p>
          {Object.entries(premise.data).map(([key, value]) => {
            const owner =
              typeof value === "object" && value !== null && "owner" in value
                ? (value as Record<string, unknown>).owner as string
                : null
            return (
              <div key={key} className="flex items-center gap-2 text-xs">
                <span className="font-medium">{key}:</span>
                <span className="text-muted-foreground">{String(value)}</span>
                {owner ? (
                  <Badge variant="secondary" className="text-[10px]">
                    владелец: {owner}
                  </Badge>
                ) : (
                  <Badge variant="secondary" className="text-[10px]">
                    нет данных
                  </Badge>
                )}
              </div>
            )
          })}
        </div>
      )}

      <CardFooter className="gap-2">
        {!notified && onAcknowledge && (
          <Button
            variant="default"
            size="sm"
            title="Изменение доведено до исполнителя: снять «изменено молча» с целей"
            onClick={(e) => {
              e.stopPropagation()
              onAcknowledge(id)
            }}
          >
            <Check className="h-4 w-4 mr-1" /> Ознакомлен
          </Button>
        )}
        <Button
          variant="outline"
          size="sm"
          onClick={(e) => {
            e.stopPropagation()
            onEdit(premise)
          }}
        >
          <Pencil className="h-4 w-4 mr-1" /> Изменить
        </Button>
        <Button
          variant="destructive"
          size="sm"
          onClick={(e) => {
            e.stopPropagation()
            onDelete(id)
          }}
        >
          <Trash2 className="h-4 w-4 mr-1" /> Удалить
        </Button>
      </CardFooter>
    </Card>
  )
}
