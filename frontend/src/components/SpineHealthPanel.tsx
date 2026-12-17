import { Badge } from "@/components/ui/badge"
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import { Alert, AlertDescription } from "@/components/ui/alert"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { formatIsoDate } from "@/api/rfiApi"
import { type SpineCallLog } from "@/api/releaseStageApi"
import {
  SPINE_CALL_STATUS_LABELS,
  SPINE_CALL_STATUS_TONE,
  SPINE_CONTRACT_LABELS,
  LEGACY_SPINE_STATUS_CLASSES,
  dictionaryLabel,
} from "@/api/spineDictionary"
import { useSpineHealth } from "@/hooks/useReleaseStage"

const DIRECTION_LABELS: Record<string, string> = {
  to_sod: "→ СОД",
  from_sod: "← СОД",
}

function formatDateTime(value: string | null | undefined): string {
  if (!value) return "—"
  const datePart = formatIsoDate(value.slice(0, 10))
  const timePart = value.slice(11, 16)
  return timePart ? `${datePart} ${timePart}` : datePart
}

function CallRow({ call }: { call: SpineCallLog }) {
  return (
    <TableRow>
      <TableCell className="whitespace-nowrap">
        {SPINE_CONTRACT_LABELS[call.contract] ?? call.contract}
      </TableCell>
      <TableCell className="whitespace-nowrap">
        {DIRECTION_LABELS[call.direction] ?? call.direction}
      </TableCell>
      <TableCell>
        <Badge
          className={
            LEGACY_SPINE_STATUS_CLASSES[
              SPINE_CALL_STATUS_TONE[call.status] ?? "neutral"
            ]
          }
        >
          {dictionaryLabel(SPINE_CALL_STATUS_LABELS, call.status)}
        </Badge>
      </TableCell>
      <TableCell className="whitespace-nowrap">
        {formatDateTime(call.created_at)}
      </TableCell>
      <TableCell className="whitespace-nowrap text-muted-foreground">
        {call.duration_ms === null ? "—" : `${call.duration_ms} мс`}
      </TableCell>
      <TableCell className="max-w-[24rem] truncate text-muted-foreground">
        {call.error ?? "—"}
      </TableCell>
    </TableRow>
  )
}

/** Health-панель спайна: очередь, последние вызовы, ошибки. */
export function SpineHealthPanel() {
  const { data: health, isLoading, isError } = useSpineHealth()

  return (
    <Card>
      <CardHeader>
        <CardTitle>Состояние обмена с СОД</CardTitle>
        <CardDescription>
          Очередь недоставленного и последние вызовы спайна
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        {isLoading && <p className="text-muted-foreground">Загрузка состояния...</p>}
        {isError && (
          <Alert variant="destructive">
            <AlertDescription>Не удалось загрузить состояние спайна</AlertDescription>
          </Alert>
        )}

        {health && (
          <>
            <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
              {(
                [
                  ["Ожидают", health.outbox.pending],
                  ["В полёте", health.outbox.in_flight],
                  ["Доставлено", health.outbox.sent],
                  ["Сбой", health.outbox.dead],
                ] as const
              ).map(([label, value]) => (
                <div key={label} className="rounded-lg border p-3">
                  <p className="text-xs text-muted-foreground">{label}</p>
                  <p className="text-xl font-semibold">{value}</p>
                </div>
              ))}
            </div>

            {health.errors.length > 0 && (
              <Alert variant="destructive">
                <AlertDescription>
                  <ul className="list-disc pl-4">
                    {health.errors.map((item, index) => (
                      <li key={`${index}-${item}`}>{item}</li>
                    ))}
                  </ul>
                </AlertDescription>
              </Alert>
            )}

            {health.last_calls.length === 0 ? (
              <p className="py-4 text-center text-sm text-muted-foreground">
                Вызовов спайна пока не было
              </p>
            ) : (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Контракт</TableHead>
                    <TableHead>Направление</TableHead>
                    <TableHead>Статус</TableHead>
                    <TableHead>Время</TableHead>
                    <TableHead>Длительность</TableHead>
                    <TableHead>Ошибка</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {health.last_calls.map((call) => (
                    <CallRow key={call.id} call={call} />
                  ))}
                </TableBody>
              </Table>
            )}
          </>
        )}
      </CardContent>
    </Card>
  )
}
