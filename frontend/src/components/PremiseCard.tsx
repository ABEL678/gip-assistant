import { useState } from "react"
import { type Premise, premiseApi } from "@/api/premiseApi"
import {
  Card,
  CardHeader,
  CardContent,
  CardFooter,
  CardTitle,
} from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { StatusBadge } from "@/components/StatusBadge"
import { useToast } from "@/components/ToastHost"
import { toApiError } from "@/lib/apiError"
import { cn } from "@/lib/utils"
import {
  BellOff,
  Check,
  CircleCheck,
  CircleMinus,
  CircleSlash,
  Download,
  ExternalLink,
  FileText,
  Pencil,
  Trash2,
} from "lucide-react"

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

interface PremiseCardProps {
  premise: Premise
  onEdit: (premise: Premise) => void
  onDelete: (id: string) => void
  onAcknowledge?: (id: string) => void
  /** Ролевой гейт: OBSERVER не видит действий записи (ТЗ §5.4, §8.6). */
  canWrite?: boolean
  /** Идёт подтверждение изменения этой вводной. */
  acknowledging?: boolean
  /** Идёт удаление этой вводной. */
  deleting?: boolean
}

interface DataEntry {
  key: string
  value: string
  owner: string | null
}

function formatDataValue(value: unknown): string {
  if (value === null || value === undefined || value === "") return "нет данных"
  if (typeof value === "string") return value
  if (typeof value === "number" || typeof value === "boolean") return String(value)
  try {
    return JSON.stringify(value)
  } catch {
    return String(value)
  }
}

/** Данные вводной: значение + владелец (`{value, owner}`) с «нет данных» при пустоте. */
function readDataEntries(data: Record<string, unknown> | null | undefined): DataEntry[] {
  return Object.entries(data ?? {}).map(([key, raw]) => {
    if (raw !== null && typeof raw === "object" && !Array.isArray(raw)) {
      const record = raw as Record<string, unknown>
      const owner =
        typeof record.owner === "string" && record.owner.trim()
          ? record.owner
          : null
      const value =
        "value" in record
          ? formatDataValue(record.value)
          : formatDataValue(record)
      return { key, value, owner }
    }
    return { key, value: formatDataValue(raw), owner: null }
  })
}

export function PremiseCard({
  premise,
  onEdit,
  onDelete,
  onAcknowledge,
  canWrite = true,
  acknowledging = false,
  deleting = false,
}: PremiseCardProps) {
  const { id, name, category, source, date, link, valid_until, actual, mandatory, notified } = premise
  const toast = useToast()
  const [downloading, setDownloading] = useState(false)

  const data = premise.data ?? {}
  const entries = readDataEntries(data)
  const fileName = typeof data.file_name === "string" ? data.file_name : null
  const fileSizeKb =
    typeof data.file_size === "number" ? Math.round(data.file_size / 1024) : null

  // Валидационные предупреждения: не блокируют работу с вводной (ТЗ §6.4).
  const warnings: string[] = []
  if (!source) warnings.push("Не указан источник вводной")
  if (!date) warnings.push("Не указана дата вступления")
  if (entries.some((entry) => !entry.owner)) {
    warnings.push("У части значений не указан владелец — показано «нет данных»")
  }

  const handleDownload = async () => {
    if (downloading) return
    setDownloading(true)
    try {
      const blob = await premiseApi.downloadPremiseFile(id)
      const url = URL.createObjectURL(blob)
      const anchor = document.createElement("a")
      anchor.href = url
      anchor.download = fileName ?? "file"
      anchor.click()
      URL.revokeObjectURL(url)
    } catch (err) {
      const apiErr = toApiError(err)
      toast.error(
        "Не удалось скачать файл",
        apiErr.detail ?? "Повторите попытку позже",
      )
    } finally {
      setDownloading(false)
    }
  }

  return (
    <Card className="transition-shadow hover:shadow-2 focus-within:shadow-ring">
      <CardHeader className="flex flex-row items-start justify-between gap-3">
        <CardTitle className="flex-1 text-base">{name}</CardTitle>
        <Badge variant="secondary">
          {CATEGORY_LABELS[category] ?? category}
        </Badge>
      </CardHeader>

      <CardContent className="space-y-3 text-sm">
        <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
          <dt className="text-muted-foreground">Источник</dt>
          <dd className={cn(!source && "text-muted-foreground")}>
            {source || "нет данных"}
          </dd>
          <dt className="text-muted-foreground">Вступила</dt>
          <dd className={cn(!date && "text-muted-foreground")}>
            {date || "нет данных"}
          </dd>
          <dt className="text-muted-foreground">Действует до</dt>
          <dd className={cn(!valid_until && "text-muted-foreground")}>
            {valid_until || "нет данных"}
          </dd>
        </dl>

        {link ? (
          <a
            href={link}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 rounded-sm text-sm text-primary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:shadow-ring"
          >
            <ExternalLink aria-hidden="true" className="size-4" />
            Ссылка на документ
          </a>
        ) : null}

        <div className="flex flex-wrap gap-2">
          {actual ? (
            <StatusBadge tone="done" icon={<CircleCheck />} label="Актуальна" />
          ) : (
            <StatusBadge tone="canceled" icon={<CircleSlash />} label="Не актуальна" />
          )}
          {!mandatory ? (
            <StatusBadge
              tone="closed"
              icon={<CircleMinus />}
              label="Не обязательна"
            />
          ) : null}
          {!notified ? (
            <StatusBadge
              tone="attention"
              icon={<BellOff />}
              label="Изменено без уведомления"
              title="Изменение доказательства не доведено до исполнителя"
            />
          ) : null}
        </div>

        {warnings.length > 0 ? (
          <div
            role="note"
            className="space-y-1 rounded-md bg-status-review-subtle px-3 py-2 text-caption text-status-review-on"
          >
            <p className="font-medium">Предупреждения — проверьте данные вводной</p>
            <ul className="list-disc space-y-0.5 pl-4">
              {warnings.map((warning) => (
                <li key={warning}>{warning}</li>
              ))}
            </ul>
          </div>
        ) : null}

        <div className="space-y-1">
          <p className="text-caption font-medium text-muted-foreground">Данные</p>
          {entries.length === 0 ? (
            <p className="text-caption text-muted-foreground">нет данных</p>
          ) : (
            entries.map((entry) => (
              <div key={entry.key} className="flex flex-wrap items-center gap-2 text-caption">
                <span className="font-medium">{entry.key}:</span>
                <span className="break-words text-muted-foreground">
                  {entry.value}
                </span>
                <Badge variant="secondary">
                  {entry.owner ? `владелец: ${entry.owner}` : "владелец: нет данных"}
                </Badge>
              </div>
            ))
          )}
        </div>

        {fileName ? (
          <div className="flex flex-wrap items-center gap-2 rounded-md border border-line bg-surface p-2 text-caption">
            <FileText aria-hidden="true" className="size-4 text-muted-foreground" />
            <span className="break-all font-medium">{fileName}</span>
            {fileSizeKb !== null ? (
              <span className="text-muted-foreground">{fileSizeKb} КБ</span>
            ) : null}
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={handleDownload}
              disabled={downloading}
            >
              <Download aria-hidden="true" />
              {downloading ? "Скачивание…" : "Скачать"}
            </Button>
          </div>
        ) : null}
      </CardContent>

      {canWrite ? (
        <CardFooter className="flex-wrap gap-2">
          {!notified && onAcknowledge ? (
            <Button
              size="sm"
              title="Подтвердить, что изменение доведено до исполнителя: снимает признак «изменено молча» с зависимых целей"
              onClick={() => onAcknowledge(id)}
              disabled={acknowledging}
            >
              <Check aria-hidden="true" />
              {acknowledging ? "Подтверждаю…" : "Подтвердить изменение"}
            </Button>
          ) : null}
          <Button
            variant="outline"
            size="sm"
            onClick={() => onEdit(premise)}
            disabled={deleting}
          >
            <Pencil aria-hidden="true" /> Изменить
          </Button>
          <Button
            variant="destructive"
            size="sm"
            onClick={() => onDelete(id)}
            disabled={deleting}
          >
            <Trash2 aria-hidden="true" /> {deleting ? "Удаление…" : "Удалить"}
          </Button>
        </CardFooter>
      ) : null}
    </Card>
  )
}
