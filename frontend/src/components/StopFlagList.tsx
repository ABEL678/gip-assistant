import { useState } from "react"
import { AlertCircle } from "lucide-react"
import { type StopFlagCreate } from "@/api/revisionApi"
import { Card, CardHeader, CardContent, CardTitle } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Label } from "@/components/ui/label"
import { Textarea } from "@/components/ui/textarea"

interface StopFlagListProps {
  onStopFlag: (payload: StopFlagCreate) => void
  isPending?: boolean
}

/**
 * Форма стоп-сигнала ревизии (ТЗ §6.7). Список стоп-флагов API не отдаёт —
 * показываем только создание; право записи проверяет страница.
 */
export function StopFlagList({
  onStopFlag,
  isPending = false,
}: StopFlagListProps) {
  const [reason, setReason] = useState("")

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    if (!reason.trim() || isPending) return
    onStopFlag({ reason: reason.trim() })
    setReason("")
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <AlertCircle aria-hidden="true" className="size-5 text-status-attention" />
          Стоп-сигналы
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        <form onSubmit={handleSubmit} className="space-y-3">
          <div className="grid gap-2">
            <Label htmlFor="stop-flag-reason">Причина стоп-сигнала</Label>
            <Textarea
              id="stop-flag-reason"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              placeholder="Опишите, что остановило разбор ревизии"
              rows={3}
              disabled={isPending}
            />
          </div>
          <Button type="submit" disabled={isPending || !reason.trim()}>
            {isPending ? "Добавление…" : "Добавить стоп-сигнал"}
          </Button>
        </form>
      </CardContent>
    </Card>
  )
}
