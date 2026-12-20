import { type FormEvent, type ReactNode, useState } from "react"
import {
  CircleCheck,
  CircleDashed,
  CircleX,
  RefreshCw,
  TriangleAlert,
} from "lucide-react"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import {
  Table,
  TableBody,
  TableCaption,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { EmptyState } from "@/components/EmptyState"
import { RegistrySkeleton } from "@/components/RegistrySkeleton"
import { StatusBadge } from "@/components/StatusBadge"
import {
  type LLMCallLogRead,
  type LLMCallOutcome,
} from "@/api/adminLlmApi"
import { useLlmCallLog } from "@/hooks/useAdminLlm"
import { toApiError } from "@/lib/apiError"
import {
  LLM_CALL_LOG_LIMIT,
  LLM_CALL_OUTCOME_LABELS,
  callLogRangeLabel,
  canGoNext,
  canGoPrev,
  formatCallTime,
  isValidUuid,
  modelLabel,
  nextCallLogOffset,
  outcomeBadgeVariant,
  outcomeLabel,
  prevCallLogOffset,
  providerLabel,
  reasonLabel,
  sensitivityLabel,
  sensitivityTone,
  shortProjectId,
} from "@/lib/llmCallLog"

type OutcomeFilter = "all" | LLMCallOutcome

const OUTCOME_FILTERS: { value: OutcomeFilter; label: string }[] = [
  { value: "all", label: "Все исходы" },
  { value: "ok", label: LLM_CALL_OUTCOME_LABELS.ok },
  { value: "refused", label: LLM_CALL_OUTCOME_LABELS.refused },
  { value: "error", label: LLM_CALL_OUTCOME_LABELS.error },
]

function isOutcomeFilter(value: string): value is OutcomeFilter {
  return value === "all" || value === "ok" || value === "refused" || value === "error"
}

/** Уровень чувствительности: StatusBadge с иконкой и текстом, null → «—». */
function SensitivityCell({ value }: { value: string | null }) {
  if (value == null || value.trim() === "") {
    return <span className="text-muted-foreground">—</span>
  }
  const tone = sensitivityTone(value)
  const icon =
    tone === "done" ? (
      <CircleCheck />
    ) : tone === "review" ? (
      <TriangleAlert />
    ) : tone === "attention" ? (
      <CircleX />
    ) : (
      <CircleDashed />
    )
  return (
    <StatusBadge tone={tone} icon={icon} label={sensitivityLabel(value)} />
  )
}

/** Исход вызова: ok — обычный, refused — заметный, error — destructive. */
function OutcomeCell({ value }: { value: string }) {
  const icon =
    value === "ok" ? (
      <CircleCheck aria-hidden="true" />
    ) : value === "refused" ? (
      <CircleX aria-hidden="true" />
    ) : value === "error" ? (
      <TriangleAlert aria-hidden="true" />
    ) : null
  return (
    <Badge variant={outcomeBadgeVariant(value)}>
      {icon}
      {outcomeLabel(value)}
    </Badge>
  )
}

function CallsTable({ rows }: { rows: LLMCallLogRead[] }) {
  return (
    <Table>
      <TableCaption className="sr-only">Журнал вызовов LLM</TableCaption>
      <TableHeader>
        <TableRow className="bg-surface-sunken hover:bg-surface-sunken">
          <TableHead scope="col">Время</TableHead>
          <TableHead scope="col">Проект</TableHead>
          <TableHead scope="col">Провайдер</TableHead>
          <TableHead scope="col">Модель</TableHead>
          <TableHead scope="col">Уровень</TableHead>
          <TableHead scope="col">Исход</TableHead>
          <TableHead scope="col">Причина</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((row) => (
          <TableRow key={row.id}>
            <TableCell className="text-muted-foreground tabular-nums">
              {formatCallTime(row.created_at)}
            </TableCell>
            <TableCell>
              {row.project_id ? (
                <span
                  className="font-mono text-caption"
                  title={row.project_id}
                >
                  {shortProjectId(row.project_id)}
                </span>
              ) : (
                <span className="text-muted-foreground">—</span>
              )}
            </TableCell>
            <TableCell>{providerLabel(row.provider)}</TableCell>
            <TableCell className="whitespace-normal">
              <code className="block max-w-48 break-all font-mono text-caption">
                {modelLabel(row.model_name)}
              </code>
            </TableCell>
            <TableCell>
              <SensitivityCell value={row.sensitivity} />
            </TableCell>
            <TableCell>
              <OutcomeCell value={row.outcome} />
            </TableCell>
            <TableCell className="max-w-72 whitespace-normal break-words">
              {reasonLabel(row.reason)}
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}

/**
 * Секция «Журнал вызовов LLM» на странице админки LLM (Спека T16 §9).
 *
 * Только метаданные вызовов: время, проект, провайдер, модель, уровень,
 * исход и причина. Фильтры `outcome` и `project_id`, пагинация limit=50.
 * Состояния: загрузка (skeleton), ошибка (Alert + «Повторить»), пусто
 * (EmptyState без демо-строк), 401 — молча (разбирает apiClient/guard).
 */
export function LlmCallLogSection() {
  const [outcomeFilter, setOutcomeFilter] = useState<OutcomeFilter>("all")
  const [projectDraft, setProjectDraft] = useState("")
  const [projectId, setProjectId] = useState<string | null>(null)
  const [projectError, setProjectError] = useState<string | null>(null)
  const [offset, setOffset] = useState(0)

  const params = {
    project_id: projectId ?? undefined,
    outcome: outcomeFilter === "all" ? undefined : outcomeFilter,
    limit: LLM_CALL_LOG_LIMIT,
    offset,
  }
  const { data, isPending, isError, error, isFetching, refetch } =
    useLlmCallLog(params)

  // 401 разбирает apiClient (refresh); экран его не показывает (как StatusCard).
  if (isError && toApiError(error).status === 401) return null

  const applyProject = (next: string | null) => {
    setProjectId(next)
    setOffset(0)
  }

  const handleOutcomeChange = (value: string) => {
    setOutcomeFilter(isOutcomeFilter(value) ? value : "all")
    setOffset(0)
  }

  const handleProjectSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const value = projectDraft.trim()
    if (!value) {
      setProjectError(null)
      applyProject(null)
      return
    }
    if (!isValidUuid(value)) {
      setProjectError("Укажите UUID проекта в формате 8-4-4-4-12")
      return
    }
    setProjectError(null)
    applyProject(value.toLowerCase())
  }

  const resetFilters = () => {
    setOutcomeFilter("all")
    setProjectId(null)
    setProjectDraft("")
    setProjectError(null)
    setOffset(0)
  }

  const hasFilters = outcomeFilter !== "all" || projectId !== null

  let body: ReactNode
  if (isPending) {
    body = (
      <div role="status" aria-busy="true" aria-label="Загрузка журнала">
        <span className="sr-only">Загрузка журнала...</span>
        <RegistrySkeleton rows={4} cols={7} />
      </div>
    )
  } else if (isError) {
    const apiErr = toApiError(error)
    const forbidden = apiErr.status === 403
    body = (
      <Alert variant="destructive">
        <TriangleAlert aria-hidden="true" />
        <AlertTitle>
          {forbidden ? "Нет доступа" : "Ошибка загрузки журнала"}
        </AlertTitle>
        <AlertDescription className="space-y-3">
          <p>
            {apiErr.detail ??
              (forbidden
                ? "Недостаточно прав для просмотра журнала"
                : "Не удалось загрузить журнал вызовов. Попробуйте ещё раз.")}
          </p>
          {forbidden ? null : (
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={isFetching}
              onClick={() => {
                void refetch()
              }}
            >
              Повторить
            </Button>
          )}
        </AlertDescription>
      </Alert>
    )
  } else if (data && data.items.length === 0 && data.total > 0 && data.offset > 0) {
    // Записи на странице закончились (например, после обновления журнала),
    // хотя всего по фильтру они есть — предлагаем вернуться на первую.
    body = (
      <EmptyState
        title="На этой странице записей нет"
        hint="По выбранным фильтрам записи есть, но их меньше, чем начинается эта страница."
        action={
          <Button variant="outline" size="sm" onClick={() => setOffset(0)}>
            На первую страницу
          </Button>
        }
      />
    )
  } else if (!data || data.items.length === 0) {
    body = (
      <EmptyState
        title={
          hasFilters ? "По выбранным фильтрам записей нет" : "Записей нет"
        }
        hint="Журнал пополняется, когда LLM-провайдер вызывается в проекте."
        action={
          hasFilters ? (
            <Button variant="outline" size="sm" onClick={resetFilters}>
              Сбросить фильтры
            </Button>
          ) : undefined
        }
      />
    )
  } else {
    body = (
      <>
        <CallsTable rows={data.items} />
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p
            className="text-second text-muted-foreground tabular-nums"
            aria-live="polite"
          >
            {callLogRangeLabel(data.items.length, data.total)}
          </p>
          <div className="flex gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={!canGoPrev(data.offset) || isFetching}
              onClick={() => {
                setOffset(prevCallLogOffset(data.offset, data.limit))
              }}
            >
              Назад
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={!canGoNext(data.offset, data.limit, data.total) || isFetching}
              onClick={() => {
                setOffset(nextCallLogOffset(data.offset, data.limit))
              }}
            >
              Вперёд
            </Button>
          </div>
        </div>
        {isFetching ? (
          <p role="status" className="sr-only">
            Обновление журнала...
          </p>
        ) : null}
      </>
    )
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Журнал вызовов LLM</CardTitle>
        <CardDescription>
          Метаданные вызовов: без текстов запросов, ответов и ключей. Новые
          записи — сверху.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="flex flex-wrap items-end gap-3">
          <div className="space-y-1">
            <Label
              htmlFor="llm-call-outcome"
              className="text-second font-normal text-muted-foreground"
            >
              Исход
            </Label>
            <Select value={outcomeFilter} onValueChange={handleOutcomeChange}>
              <SelectTrigger id="llm-call-outcome" className="w-44">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {OUTCOME_FILTERS.map((option) => (
                  <SelectItem key={option.value} value={option.value}>
                    {option.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          <form
            className="space-y-1"
            onSubmit={handleProjectSubmit}
            noValidate
          >
            <Label
              htmlFor="llm-call-project"
              className="text-second font-normal text-muted-foreground"
            >
              ID проекта (UUID)
            </Label>
            <div className="flex items-center gap-2">
              <Input
                id="llm-call-project"
                value={projectDraft}
                onChange={(event) => {
                  setProjectDraft(event.target.value)
                  if (projectError) setProjectError(null)
                }}
                placeholder="8-4-4-4-12"
                className="w-64 font-mono"
                aria-invalid={projectError !== null}
                aria-describedby={
                  projectError ? "llm-call-project-error" : undefined
                }
              />
              <Button type="submit" variant="outline" size="sm">
                Применить
              </Button>
              {projectId ? (
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => {
                    setProjectDraft("")
                    setProjectError(null)
                    applyProject(null)
                  }}
                >
                  Сбросить
                </Button>
              ) : null}
            </div>
            {projectError ? (
              <p
                id="llm-call-project-error"
                className="text-caption text-destructive"
              >
                {projectError}
              </p>
            ) : null}
          </form>

          <Button
            type="button"
            variant="outline"
            size="sm"
            className="ml-auto"
            disabled={isFetching}
            onClick={() => {
              void refetch()
            }}
          >
            <RefreshCw
              aria-hidden="true"
              className={
                isFetching ? "animate-spin motion-reduce:animate-none" : undefined
              }
            />
            {isFetching ? "Обновление…" : "Обновить"}
          </Button>
        </div>

        {body}
      </CardContent>
    </Card>
  )
}
