import { useMemo, useState, type FormEvent } from "react"
import type { HumanDecision, HumanResumePayload } from "@sod/agent-builder-editor"
import {
  HUMAN_DECISION_LABELS,
  HUMAN_DECISION_ORDER,
  type HumanRequest,
} from "@/lib/agentRuns"
import { Button } from "@/components/ui/button"

/**
 * Форма HITL-решения рабочего места (волна 2.5, задача 6.4):
 * одобрить / отклонить / отредактировать + данные (JSON, для edit) и
 * комментарий → `POST .../runs/{id}/resume` (через родителя).
 *
 * Роль только для чтения (OBSERVER и т.п.): поля и кнопка недоступны,
 * обработчик не отправляет запрос (backend всё равно отвечает 403).
 */
export interface AgentHitlFormProps {
  request: HumanRequest
  canWrite: boolean
  resuming: boolean
  error: string | null
  onSubmit: (payload: HumanResumePayload) => void
}

function parseEditData(
  text: string,
): { ok: true; value: Record<string, unknown> } | { ok: false; message: string } {
  let parsed: unknown
  try {
    parsed = JSON.parse(text)
  } catch {
    return { ok: false, message: "Данные шага должны быть корректным JSON." }
  }
  if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) {
    return {
      ok: false,
      message: 'Для редактирования нужны данные шага — JSON-объект, например {"answer": "…"}.',
    }
  }
  return { ok: true, value: parsed as Record<string, unknown> }
}

export function AgentHitlForm({
  request,
  canWrite,
  resuming,
  error,
  onSubmit,
}: AgentHitlFormProps) {
  const decisions = useMemo<HumanDecision[]>(() => {
    const allowed = HUMAN_DECISION_ORDER.filter(
      (item) => request.options.length === 0 || request.options.includes(item),
    )
    return allowed.length > 0 ? allowed : [...HUMAN_DECISION_ORDER]
  }, [request.options])

  const [decision, setDecision] = useState<HumanDecision>(decisions[0])
  const [comment, setComment] = useState("")
  const [dataText, setDataText] = useState(() => JSON.stringify(request.data ?? {}, null, 2))
  const [dataError, setDataError] = useState<string | null>(null)
  const disabled = !canWrite || resuming
  const activeDecision = decisions.includes(decision) ? decision : decisions[0]

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (disabled) return
    const payload: HumanResumePayload = { decision: activeDecision }
    if (activeDecision === "edit") {
      const parsed = parseEditData(dataText)
      if (!parsed.ok) {
        setDataError(parsed.message)
        return
      }
      payload.data = parsed.value
    }
    const trimmed = comment.trim()
    if (trimmed !== "") payload.comment = trimmed
    onSubmit(payload)
  }

  const heading = request.nodeId
    ? `Требуется решение человека · узел ${request.nodeId}`
    : "Требуется решение человека"

  return (
    <form
      className="space-y-3 rounded-lg border border-border bg-card p-4"
      data-testid="agent-hitl-form"
      aria-label="Решение человека"
      onSubmit={handleSubmit}
    >
      <div className="space-y-1">
        <h3 className="text-subhead">{heading}</h3>
        {request.message ? (
          <p className="text-body text-muted-foreground" data-testid="agent-hitl-message">
            {request.message}
          </p>
        ) : null}
      </div>

      {request.data !== null && request.data !== undefined ? (
        <div className="space-y-1">
          <p className="text-caption text-muted-foreground">
            Данные для проверки (маскированы сервером)
          </p>
          <pre
            className="max-h-56 overflow-auto rounded-md bg-muted p-2 text-caption"
            data-testid="agent-hitl-data-preview"
          >
            {JSON.stringify(request.data, null, 2)}
          </pre>
        </div>
      ) : null}

      {!canWrite ? (
        <p
          className="rounded-md border border-border bg-muted px-3 py-2 text-body text-muted-foreground"
          data-testid="agent-hitl-readonly"
        >
          Только просмотр: отправка решения HITL недоступна для вашей роли.
        </p>
      ) : null}

      <fieldset className="space-y-1" disabled={disabled}>
        <legend className="text-body font-medium">Решение</legend>
        <div className="flex flex-wrap gap-4">
          {decisions.map((item) => (
            <label key={item} className="inline-flex items-center gap-2 text-body">
              <input
                type="radio"
                name="agent-hitl-decision"
                value={item}
                data-testid={`agent-hitl-decision-${item}`}
                checked={activeDecision === item}
                disabled={disabled}
                onChange={() => {
                  setDecision(item)
                  setDataError(null)
                }}
              />
              {HUMAN_DECISION_LABELS[item]}
            </label>
          ))}
        </div>
      </fieldset>

      {activeDecision === "edit" ? (
        <div className="space-y-1">
          <label className="block text-body font-medium" htmlFor="agent-hitl-data">
            Отредактированные данные (JSON)
          </label>
          <textarea
            id="agent-hitl-data"
            data-testid="agent-hitl-data"
            className="min-h-24 w-full rounded-md border border-input bg-background px-3 py-2 font-mono text-caption focus-visible:outline-none focus-visible:shadow-ring"
            value={dataText}
            disabled={disabled}
            onChange={(event) => setDataText(event.target.value)}
          />
          {dataError ? (
            <p className="text-caption text-destructive" role="alert" data-testid="agent-hitl-data-error">
              {dataError}
            </p>
          ) : null}
        </div>
      ) : null}

      <div className="space-y-1">
        <label className="block text-body font-medium" htmlFor="agent-hitl-comment">
          Комментарий (необязательно)
        </label>
        <textarea
          id="agent-hitl-comment"
          data-testid="agent-hitl-comment"
          className="min-h-16 w-full rounded-md border border-input bg-background px-3 py-2 text-body focus-visible:outline-none focus-visible:shadow-ring"
          value={comment}
          maxLength={500}
          disabled={disabled}
          onChange={(event) => setComment(event.target.value)}
        />
      </div>

      {error ? (
        <p
          className="rounded-md border border-status-attention bg-status-attention-subtle px-3 py-2 text-body text-status-attention-on"
          role="alert"
          data-testid="agent-hitl-error"
        >
          {error}
        </p>
      ) : null}

      <Button
        type="submit"
        data-testid="agent-hitl-submit"
        disabled={disabled}
        title={!canWrite ? "Недостаточно прав для отправки решения" : undefined}
      >
        {resuming ? "Отправка…" : "Отправить решение"}
      </Button>
    </form>
  )
}
