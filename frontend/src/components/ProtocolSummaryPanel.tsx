import type { ReactNode } from "react"
import {
  CircleCheck,
  CircleDashed,
  CircleX,
  Clock,
  Play,
  TriangleAlert,
} from "lucide-react"
import { useRun3Times } from "@/hooks/useGoals"
import { type VerificationStatus } from "@/api/goalApi"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { StatusBadge, type StatusTone } from "@/components/StatusBadge"
import { useToast } from "@/components/ToastHost"
import { toApiError } from "@/lib/apiError"
import { VERIFICATION_STATUS_TONE } from "@/lib/statusTones"

interface ProtocolSummaryPanelProps {
  projectId: string
  /** Право записи: OBSERVER не запускает прогоны (ТЗ §5.4, §6.4, §8.6). */
  canWrite?: boolean
}

const VERIFICATION_LABELS: Record<VerificationStatus, string> = {
  confirmed: "Подтверждена",
  requires_check: "Требуется проверка",
  no_data: "Нет данных",
  not_confirmed: "Не подтверждена",
  changed_silently: "Изменено молча",
}

const VERIFICATION_ICONS: Record<VerificationStatus, ReactNode> = {
  confirmed: <CircleCheck />,
  requires_check: <Clock />,
  no_data: <CircleDashed />,
  not_confirmed: <CircleX />,
  changed_silently: <TriangleAlert />,
}

function FrequencySection({
  tone,
  icon,
  frequency,
  label,
  statuses,
}: {
  tone: StatusTone
  icon: ReactNode
  frequency: string
  label: string
  statuses: Record<string, VerificationStatus>
}) {
  const entries = Object.entries(statuses ?? {})

  return (
    <div className="space-y-1">
      <div className="flex flex-wrap items-center gap-2">
        <StatusBadge tone={tone} icon={icon} label={frequency} />
        <h3 className="text-sm font-semibold">{label}</h3>
        <span className="text-caption text-muted-foreground">
          {entries.length}
        </span>
      </div>
      {entries.length === 0 ? (
        <p className="text-caption text-muted-foreground">Пусто</p>
      ) : (
        entries.map(([goalId, status]) => (
          <div key={goalId} className="flex flex-wrap items-center gap-2 text-sm">
            <span className="font-mono text-xs">{goalId}</span>
            <StatusBadge
              tone={VERIFICATION_STATUS_TONE[status] ?? "wait"}
              icon={VERIFICATION_ICONS[status] ?? <CircleDashed />}
              label={VERIFICATION_LABELS[status] ?? status}
            />
          </div>
        ))
      )}
    </div>
  )
}

export function ProtocolSummaryPanel({
  projectId,
  canWrite = true,
}: ProtocolSummaryPanelProps) {
  const { data: protocol, isPending, mutate: run3Times } = useRun3Times(projectId)
  const toast = useToast()

  const handleRun = () => {
    if (isPending) return
    run3Times(undefined, {
      onSuccess: (result) => {
        toast.success("Протокол 3 прогонов готов", `Всего целей: ${result.total}`)
      },
      onError: (err) => {
        const apiErr = toApiError(err)
        toast.error(
          "Не удалось запустить 3 прогона",
          apiErr.detail ?? "Повторите попытку позже",
        )
      },
    })
  }

  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between gap-3 space-y-0">
        <CardTitle className="text-heading">Протокол 3 прогонов</CardTitle>
        {canWrite ? (
          <Button onClick={handleRun} disabled={isPending} size="sm">
            <Play aria-hidden="true" />
            {isPending ? "Запуск…" : "Запустить 3 прогона"}
          </Button>
        ) : null}
      </CardHeader>
      <CardContent className="space-y-4">
        {protocol ? (
          <>
            <FrequencySection
              tone="done"
              icon={<CircleCheck />}
              frequency="3/3"
              label="Единогласно"
              statuses={protocol.unanimous}
            />
            <FrequencySection
              tone="review"
              icon={<Clock />}
              frequency="2/3"
              label="Большинство"
              statuses={protocol.majority}
            />

            <div className="space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <StatusBadge
                  tone="attention"
                  icon={<TriangleAlert />}
                  label="1/3"
                />
                <h3 className="text-sm font-semibold">
                  Разделены — проверить вручную
                </h3>
                <span className="text-caption text-muted-foreground">
                  {protocol.split.length}
                </span>
              </div>
              {protocol.split.length === 0 ? (
                <p className="text-caption text-muted-foreground">Пусто</p>
              ) : (
                protocol.split.map((goalId) => (
                  <div
                    key={goalId}
                    className="flex flex-wrap items-center gap-2 text-sm"
                  >
                    <span className="font-mono text-xs">{goalId}</span>
                    <StatusBadge
                      tone="attention"
                      icon={<TriangleAlert />}
                      label="Проверить вручную"
                    />
                  </div>
                ))
              )}
            </div>

            <div className="border-t pt-2 text-caption text-muted-foreground">
              Всего целей: {protocol.total}
            </div>
          </>
        ) : null}
        {!protocol && !isPending ? (
          <p className="text-sm text-muted-foreground">
            {canWrite
              ? "Нажмите «Запустить 3 прогона» для анализа целей"
              : "Протокол ещё не запускался."}
          </p>
        ) : null}
      </CardContent>
    </Card>
  )
}
