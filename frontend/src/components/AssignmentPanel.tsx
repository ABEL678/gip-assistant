import { useState, type ReactNode } from "react"
import { StatusBadge, type StatusTone } from "@/components/StatusBadge"
import { Button } from "@/components/ui/button"
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Textarea } from "@/components/ui/textarea"
import {
  ASSIGNMENT_OUTCOME_LABELS,
  ASSIGNMENT_OUTCOME_TONE,
  OBJECT_TYPE_OPTIONS,
  describeAssignmentError,
  type AssignmentKind,
  type AssignmentResult,
  type AssignmentTone,
} from "@/api/assignmentApi"
import { useSendAssignment } from "@/hooks/useAssignment"
import { useAuth } from "@/auth/AuthContext"
import { getRoleLabel } from "@/api/authDictionary"
import { CircleCheck, CircleDashed, CircleX, TriangleAlert } from "lucide-react"

interface AssignmentPanelProps {
  /** Код проекта — периметр задания; UUID проекта наружу не уходит (§1.1). */
  projectCode: string
  /** Внутренний id нужен только для инвалидации кэша проекта. */
  projectId?: string
}

const MAX_SECTION_CODE = 20
const MAX_NAME = 255
const MAX_REASON = 500

/**
 * Тон исхода задания в семь смысловых статусов (Спека §2.3, §4.5).
 *
 * Словарь `ASSIGNMENT_OUTCOME_TONE` (api/assignmentApi) хранит четыре
 * примитивных тона; здесь они переводятся в палитру StatusBadge:
 * успех — done, расхождение/непонятный ответ — review (требует проверки),
 * отказ — attention, «уже задано»/«не отправлено» — closed.
 */
const OUTCOME_TONE: Record<AssignmentTone, StatusTone> = {
  success: "done",
  warning: "review",
  danger: "attention",
  muted: "closed",
}

const OUTCOME_ICONS: Record<AssignmentTone, ReactNode> = {
  success: <CircleCheck />,
  warning: <TriangleAlert />,
  danger: <CircleX />,
  muted: <CircleDashed />,
}

/**
 * «Задать в СОД» — разовое исключение из штатного режима (Г11, §1.4/§3.7).
 *
 * Панель намеренно говорит прямо, что она **не** штатный поток:
 * - штатно состав разделов и тип объекта живут в СОД и приходят pull'ом;
 * - задание — одно решение с основанием, один объект за отправку;
 * - ГИП ничего не ждёт от СОД: после применения значение вернётся обычной
 *   синхронизацией, и панель не подставляет его себе сама.
 *
 * Ответ показывается человеческим текстом: расхождение с СОД
 * (`409 value_already_set`) — предупреждение «разберите расхождение», а не
 * «сбой сети»; `409 idempotency_conflict` — «это задание уже уходило, сверьте
 * состав проекта» (другой смысл того же кода); отказ по праву (403) — «нет
 * scope project:assign».
 *
 * Право на задание — только ГИП и администратор (`require_gip_or_admin` на
 * роуте). Остальным ролям форма не показывается: раньше человек заполнял
 * значение, основание и подтверждение, а получал 403 (аудит Г11, S5).
 */
export function AssignmentPanel({ projectCode, projectId }: AssignmentPanelProps) {
  const { user, isAdmin } = useAuth()
  const send = useSendAssignment(projectCode, projectId)

  const [kind, setKind] = useState<AssignmentKind>("object_type")
  const [objectType, setObjectType] = useState(OBJECT_TYPE_OPTIONS[0].value)
  const [sectionCode, setSectionCode] = useState("")
  const [sectionName, setSectionName] = useState("")
  const [reason, setReason] = useState("")
  const [confirmed, setConfirmed] = useState(false)
  const [result, setResult] = useState<AssignmentResult | null>(null)
  const [error, setError] = useState<string | null>(null)

  const value = kind === "object_type" ? objectType : sectionCode.trim()
  const name = kind === "section" ? sectionName.trim() : null
  const canSubmit =
    !send.isPending &&
    confirmed &&
    reason.trim().length > 0 &&
    value.length > 0 &&
    (kind !== "section" || (name ?? "").length > 0)

  const handleSubmit = () => {
    setError(null)
    setResult(null)
    send.mutate(
      { kind, value, name, reason: reason.trim() },
      {
        onSuccess: (data) => {
          setResult(data)
          setConfirmed(false)
          if (data.ok) {
            setSectionCode("")
            setSectionName("")
            setReason("")
          }
        },
        onError: (err) => setError(describeAssignmentError(err)),
      },
    )
  }

  const tone = result ? ASSIGNMENT_OUTCOME_TONE[result.outcome] : "muted"
  const canAssign = isAdmin || user?.role === "GIP"

  if (!canAssign) {
    return (
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Задать в СОД (исключение)</CardTitle>
          <CardDescription>
            Действие доступно ГИПу и администратору: задание меняет данные
            проекта в СОД, поэтому право на него отдельное (scope
            «project:assign»). Ваша роль — {getRoleLabel(user?.role)}; состав
            проекта приходит штатной синхронизацией, и форма вам не нужна.
          </CardDescription>
        </CardHeader>
      </Card>
    )
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Задать в СОД (исключение)</CardTitle>
        <CardDescription>
          Штатно состав разделов и тип объекта живут в СОД: ГИП получает их
          синхронизацией. Задание — <strong>разовое исключение</strong>: один
          объект за отправку, с основанием. ГИП ничего не ждёт от СОД — после
          применения значение вернётся обычной синхронизацией.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <Alert>
          <AlertDescription>
            Заданием нельзя: расширить справочник разделов, переименовать
            раздел, изменить пресет, задать стадию проекта или поменять состав
            пачкой. Если в СОД уже задано другое значение, СОД ответит
            расхождением — его разбирает человек.
          </AlertDescription>
        </Alert>

        <div className="flex flex-wrap gap-2">
          <Button
            type="button"
            size="sm"
            variant={kind === "object_type" ? "default" : "outline"}
            onClick={() => setKind("object_type")}
          >
            Тип объекта
          </Button>
          <Button
            type="button"
            size="sm"
            variant={kind === "section" ? "default" : "outline"}
            onClick={() => setKind("section")}
          >
            Раздел / марка
          </Button>
        </div>

        {kind === "object_type" ? (
          <div className="space-y-2">
            <Label htmlFor="assignment-object-type">Тип объекта</Label>
            <select
              id="assignment-object-type"
              className="h-8 w-full rounded-lg border border-input bg-transparent px-2.5 py-1 text-sm"
              value={objectType}
              onChange={(event) => setObjectType(event.target.value)}
            >
              {OBJECT_TYPE_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label} ({option.value})
                </option>
              ))}
            </select>
            <p className="text-xs text-muted-foreground">
              Задаётся только когда в СОД тип объекта ещё не задан.
            </p>
          </div>
        ) : (
          <div className="grid gap-3 md:grid-cols-2">
            <div className="space-y-2">
              <Label htmlFor="assignment-code">Код раздела / марки</Label>
              <Input
                id="assignment-code"
                value={sectionCode}
                maxLength={MAX_SECTION_CODE}
                placeholder="например, ТХ"
                onChange={(event) => setSectionCode(event.target.value)}
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="assignment-name">Наименование по нормативу</Label>
              <Input
                id="assignment-name"
                value={sectionName}
                maxLength={MAX_NAME}
                placeholder="Технологические решения"
                onChange={(event) => setSectionName(event.target.value)}
              />
            </div>
          </div>
        )}

        <div className="space-y-2">
          <Label htmlFor="assignment-reason">
            Основание задания <span className="text-destructive">*</span>
          </Label>
          <Textarea
            id="assignment-reason"
            value={reason}
            maxLength={MAX_REASON}
            placeholder="например: раздел отсутствует в справочнике, требуется по заданию на проектирование"
            onChange={(event) => setReason(event.target.value)}
          />
          <p className="text-xs text-muted-foreground">
            Основание обязательно: без него задание неотличимо от штатной
            синхронизации. {reason.trim().length}/{MAX_REASON}
          </p>
        </div>

        <label className="flex items-start gap-2 text-sm">
          <input
            type="checkbox"
            className="mt-1 h-4 w-4"
            checked={confirmed}
            onChange={(event) => setConfirmed(event.target.checked)}
          />
          <span>
            Подтверждаю: это разовое исключение, значение задаётся в СОД от
            имени ГИПа и будет видно там с пометкой «задано ГИП».
          </span>
        </label>

        <div className="flex items-center gap-3">
          <Button onClick={handleSubmit} disabled={!canSubmit}>
            Задать в СОД
          </Button>
          {send.isPending && (
            <span className="text-sm text-muted-foreground">Отправка...</span>
          )}
          {!canSubmit && !send.isPending && (
            <span className="text-xs text-muted-foreground">
              Нужны значение, основание и подтверждение
            </span>
          )}
        </div>

        {error && (
          <Alert variant="destructive">
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        )}

        {result && (
          <Alert variant={result.ok ? "default" : "destructive"}>
            <AlertDescription className="space-y-2">
              <div className="flex flex-wrap items-center gap-2">
                <StatusBadge
                  tone={OUTCOME_TONE[tone]}
                  icon={OUTCOME_ICONS[tone]}
                  label={ASSIGNMENT_OUTCOME_LABELS[result.outcome] ?? result.outcome}
                />
                <span>{result.message}</span>
              </div>
              <div className="text-xs text-muted-foreground">
                {result.sent ? "Запрос ушёл в СОД" : "Запрос в СОД не уходил"}
                {result.external_id ? ` • задание ${result.external_id}` : ""}
                {result.http_status ? ` • HTTP ${result.http_status}` : ""}
              </div>
            </AlertDescription>
          </Alert>
        )}
      </CardContent>
    </Card>
  )
}
