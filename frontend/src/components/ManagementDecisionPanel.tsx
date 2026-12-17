import { useState } from "react"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import { Alert, AlertDescription } from "@/components/ui/alert"
import {
  describeApiError,
  sectionScopeRefusal,
  type ManagementDecision,
  type ManagementDecisionStatus,
} from "@/api/releaseStageApi"
import {
  MANAGEMENT_DECISION_STATUS_LABELS,
  MANAGEMENT_DECISION_STATUS_ORDER,
  MANAGEMENT_DECISION_STATUS_TONE,
  LEGACY_SPINE_STATUS_CLASSES,
} from "@/api/spineDictionary"
import {
  useApproveDecision,
  useSendDecision,
  useStageDecisions,
  useUpdateDecisionStatus,
} from "@/hooks/useManagementDecision"

interface ManagementDecisionPanelProps {
  stageId: string
}

function DecisionStatusBadge({ status }: { status: ManagementDecisionStatus }) {
  return (
    <Badge
      className={
        LEGACY_SPINE_STATUS_CLASSES[MANAGEMENT_DECISION_STATUS_TONE[status]]
      }
    >
      {MANAGEMENT_DECISION_STATUS_LABELS[status] ?? status}
    </Badge>
  )
}

/**
 * Панель «Решения»: пять статусов ManagementDecision и переходы 5.2.
 * Кнопки видны всем (UI-авторизация — веха 6), отказ 403 — inline Alert.
 */
export function ManagementDecisionPanel({ stageId }: ManagementDecisionPanelProps) {
  const { data: decisions, isLoading, isError } = useStageDecisions(stageId)
  const approve = useApproveDecision(stageId)
  const send = useSendDecision(stageId)
  const updateStatus = useUpdateDecisionStatus(stageId)

  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  // Отказ СОД по К2 (второй путь отправки): отдельный канал, не «успех».
  const [refusal, setRefusal] = useState<string | null>(null)

  const pending = approve.isPending || send.isPending || updateStatus.isPending

  const handleApprove = (decision: ManagementDecision) => {
    setError(null)
    setNotice(null)
    approve.mutate(decision.id, {
      onSuccess: () => setNotice("Решение утверждено"),
      onError: (err) => setError(describeApiError(err)),
    })
  }

  const handleSend = (decision: ManagementDecision) => {
    setError(null)
    setNotice(null)
    setRefusal(null)
    send.mutate(decision.id, {
      onSuccess: (result) => {
        // `failed` при пустой очереди — не «передано»: событие не ушло и
        // повторять его из очереди нечего (аудит Г9, M2).
        if (result.status === "failed") {
          setRefusal(
            "Решение не передано: СОД отклонил вызов, повтор в очереди не создан — " +
              (result.diagnostics.length > 0
                ? `диагностика: ${result.diagnostics.join("; ")}`
                : "причина в ответе СОД"),
          )
          return
        }
        setNotice(
          result.status === "queued"
            ? "Решение передано, часть вызовов в очереди на повтор"
            : "Решение передано в СОД",
        )
      },
      onError: (err) => {
        // Отказ СОД по К2 приходит `409` с разобранным исходом: показываем
        // текст ответа, а не «ошибка запроса» (тот же разбор, что у sync).
        const scopeRefusal = sectionScopeRefusal(err)
        if (scopeRefusal) {
          setRefusal(scopeRefusal.message)
          return
        }
        setError(describeApiError(err))
      },
    })
  }

  const handleStatus = (
    decision: ManagementDecision,
    status: "implemented" | "verified",
  ) => {
    setError(null)
    setNotice(null)
    updateStatus.mutate(
      { decisionId: decision.id, status },
      {
        onSuccess: () =>
          setNotice(
            status === "implemented"
              ? "Отмечено как реализованное"
              : "Отмечено как проверенное",
          ),
        onError: (err) => setError(describeApiError(err)),
      },
    )
  }

  const renderAction = (decision: ManagementDecision) => {
    switch (decision.status) {
      case "proposed":
        return (
          <Button size="sm" disabled={pending} onClick={() => handleApprove(decision)}>
            Утвердить
          </Button>
        )
      case "approved":
        return (
          <Button size="sm" disabled={pending} onClick={() => handleSend(decision)}>
            Передать
          </Button>
        )
      case "sent":
        return (
          <Button
            size="sm"
            variant="outline"
            disabled={pending}
            onClick={() => handleStatus(decision, "implemented")}
          >
            Реализовано
          </Button>
        )
      case "implemented":
        return (
          <Button
            size="sm"
            variant="outline"
            disabled={pending}
            onClick={() => handleStatus(decision, "verified")}
          >
            Проверено
          </Button>
        )
      default:
        return null
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Решения</CardTitle>
        <CardDescription>
          Предложено → Утверждено → Передано → Реализовано → Проверено
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        {error && (
          <Alert variant="destructive">
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        )}
        {refusal && (
          <Alert variant="destructive">
            <AlertDescription>{refusal}</AlertDescription>
          </Alert>
        )}
        {notice && (
          <Alert>
            <AlertDescription>{notice}</AlertDescription>
          </Alert>
        )}

        {isLoading && <p className="text-muted-foreground">Загрузка решений...</p>}
        {isError && (
          <Alert variant="destructive">
            <AlertDescription>Не удалось загрузить решения этапа</AlertDescription>
          </Alert>
        )}

        {!isLoading && !isError && (!decisions || decisions.length === 0) && (
          <p className="py-4 text-center text-sm text-muted-foreground">
            Решений по этапу пока нет
          </p>
        )}

        {MANAGEMENT_DECISION_STATUS_ORDER.map((status) => {
          const group = (decisions ?? []).filter((d) => d.status === status)
          if (group.length === 0) return null
          return (
            <div key={status} className="space-y-2">
              <div className="flex items-center gap-2">
                <DecisionStatusBadge status={status} />
                <span className="text-sm text-muted-foreground">
                  {group.length}
                </span>
              </div>
              <div className="space-y-2">
                {group.map((decision) => (
                  <div
                    key={decision.id}
                    className="flex flex-wrap items-start justify-between gap-3 rounded-lg border p-3"
                  >
                    <div className="min-w-0 flex-1 space-y-1">
                      <p className="font-medium">{decision.formulation}</p>
                      {decision.rationale && (
                        <p className="text-sm text-muted-foreground">
                          {decision.rationale}
                        </p>
                      )}
                      {decision.basis_ref && (
                        <p className="text-xs text-muted-foreground">
                          Основание: {decision.basis_ref}
                        </p>
                      )}
                    </div>
                    <div className="flex items-center gap-2">
                      <DecisionStatusBadge status={decision.status} />
                      {renderAction(decision)}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )
        })}
      </CardContent>
    </Card>
  )
}
