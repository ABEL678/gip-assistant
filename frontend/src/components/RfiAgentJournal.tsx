import type { ReactNode } from "react"
import {
  Bot,
  CircleCheck,
  CircleDashed,
  CircleMinus,
  CircleX,
  FileCheck2,
  Sparkles,
  TriangleAlert,
} from "lucide-react"
import { Badge } from "@/components/ui/badge"
import { StatusBadge, type StatusTone } from "@/components/StatusBadge"
import {
  AGENT_ACTION_LABELS,
  AGENT_NAME_LABELS,
  AGENT_RESULT_LABELS,
  ESCALATION_RESULT_LABELS,
  JOURNAL_ACTION_LABELS,
  formatLogTimestamp,
  type AgentLogEntry,
  type DecisionJournalEntry,
} from "@/api/rfiAgentApi"
import { formatActor } from "@/lib/decisionTrace"

const RESULT_TONES: Record<string, StatusTone> = {
  success: "done",
  proposed: "review",
  partial: "review",
  failed: "attention",
  skipped: "closed",
}

const RESULT_ICONS: Record<string, ReactNode> = {
  success: <CircleCheck />,
  proposed: <Sparkles />,
  partial: <CircleDashed />,
  failed: <TriangleAlert />,
  skipped: <CircleMinus />,
}

const JOURNAL_TONES: Record<string, StatusTone> = {
  propose_escalation: "review",
  confirm_escalation: "done",
  reject_escalation: "closed",
  manual_escalation: "done",
  reject_proposal: "closed",
  approve_from_proposal: "done",
  status_transition: "progress",
}

const JOURNAL_ICONS: Record<string, ReactNode> = {
  propose_escalation: <Sparkles />,
  confirm_escalation: <CircleCheck />,
  reject_escalation: <CircleX />,
  manual_escalation: <TriangleAlert />,
  reject_proposal: <CircleX />,
  approve_from_proposal: <FileCheck2 />,
  status_transition: <CircleDashed />,
}

function asRecord(value: unknown): Record<string, unknown> | null {
  if (value !== null && typeof value === "object" && !Array.isArray(value)) {
    return value as Record<string, unknown>
  }
  return null
}

function asString(value: unknown): string | null {
  if (typeof value === "string" && value.trim()) return value
  if (typeof value === "number" || typeof value === "boolean") return String(value)
  return null
}

function asArray(value: unknown): unknown[] {
  return Array.isArray(value) ? value : []
}

const ENTITY_LABELS: Record<string, string> = {
  rfi: "RFI",
  project: "Проект",
  rfi_escalation_proposal: "Предложение эскалации",
}

/** Человекочитаемая сводка `evidence` записи AgentLog (без выдуманных полей). */
function evidenceLines(evidence: Record<string, unknown> | null): string[] {
  if (!evidence) return []
  const lines: string[] = []
  for (const [key, raw] of Object.entries(evidence)) {
    if (raw === null || raw === undefined || raw === "") continue
    if (key === "basis") {
      lines.push(`Основание: ${String(raw)}`)
    } else if (key === "previous_state" || key === "new_state") {
      // Статусы до/после сводим в одну строку ниже.
      continue
    } else if (key === "checked") {
      lines.push(`Проверено просроченных: ${String(raw)}`)
    } else if (key === "proposed") {
      lines.push(`Предложено к эскалации: ${String(raw)}`)
    } else if (key === "mutated") {
      lines.push(raw === false ? "Статусы RFI не изменены" : "Статусы RFI изменены")
    } else if (key === "reused") {
      lines.push(raw === true ? "Открытое предложение переиспользовано" : "Создано новое предложение")
    } else if (key === "proposal_id") {
      lines.push(`Предложение: ${String(raw)}`)
    } else if (key === "days_overdue") {
      lines.push(`Просрочено, дней: ${String(raw)}`)
    } else if (key === "rfi_due_date") {
      lines.push(`Срок ответа: ${String(raw)}`)
    } else if (key === "rfi_state") {
      lines.push(`Статус на момент анализа: ${String(raw)}`)
    } else {
      lines.push(`${key}: ${asString(raw) ?? JSON.stringify(raw)}`)
    }
  }
  const previous = asString(evidence.previous_state)
  const next = asString(evidence.new_state)
  if (previous || next) {
    lines.unshift(`Статус RFI: ${previous ?? "—"} → ${next ?? "—"}`)
  }
  return lines
}

/** Строка журнала агента (AgentLog): действие, объект, evidence, результат, кто/когда. */
export function AgentLogRow({ entry }: { entry: AgentLogEntry }) {
  const evidence = evidenceLines(entry.evidence)
  const entityLabel = entry.entity_type
    ? (ENTITY_LABELS[entry.entity_type] ?? entry.entity_type)
    : null

  return (
    <article className="space-y-1.5 rounded-md border border-line px-3 py-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="flex flex-wrap items-center gap-2 text-sm">
          <Badge variant="secondary">
            {AGENT_NAME_LABELS[entry.agent_name] ?? entry.agent_name}
          </Badge>
          <span className="font-medium">
            {AGENT_ACTION_LABELS[entry.action] ?? entry.action}
          </span>
          {entry.error ? (
            <span className="text-caption text-destructive">{entry.error}</span>
          ) : null}
        </span>
        <span className="flex flex-wrap items-center gap-2 text-caption text-muted-foreground">
          <span>{formatLogTimestamp(entry.created_at)}</span>
          <StatusBadge
            tone={RESULT_TONES[entry.result] ?? "closed"}
            icon={RESULT_ICONS[entry.result] ?? <CircleMinus />}
            label={AGENT_RESULT_LABELS[entry.result] ?? entry.result}
          />
        </span>
      </div>
      {entityLabel || entry.actor_user_id ? (
        <p className="text-caption text-muted-foreground">
          {entityLabel ? (
            <>
              Объект: {entityLabel}
              {entry.entity_id ? (
                <span className="break-all"> {entry.entity_id}</span>
              ) : null}
              .{" "}
            </>
          ) : null}
          {entry.actor_user_id ? (
            <>Инициатор: {entry.actor_user_id}</>
          ) : null}
        </p>
      ) : null}
      {evidence.length > 0 ? (
        <ul className="space-y-0.5 text-caption text-muted-foreground">
          {evidence.map((line, index) => (
            <li key={index} className="break-words">
              {line}
            </li>
          ))}
        </ul>
      ) : null}
    </article>
  )
}

/** Пункты снимка `details.items` (propose_escalation / reject_escalation). */
function DetailItems({ items }: { items: unknown[] }) {
  const rows = items
    .map(asRecord)
    .filter((item): item is Record<string, unknown> => item !== null)
  if (rows.length === 0) return null
  return (
    <ul className="space-y-1">
      {rows.map((item, index) => {
        const rfiId = asString(item.rfi_id)
        const title = asString(item.title)
        const basis = asString(item.basis)
        return (
          <li key={`${rfiId ?? "item"}-${index}`} className="break-words">
            <span className="font-medium text-foreground">
              {title ?? "RFI"}
              {rfiId ? <span className="font-normal"> ({rfiId})</span> : null}
            </span>
            {basis ? <> — {basis}</> : null}
          </li>
        )
      })}
    </ul>
  )
}

/** Основание и итог подтверждения из `details` записи confirm_escalation. */
function ConfirmDetails({ details }: { details: Record<string, unknown> }) {
  const basisMap = asRecord(details.basis)
  const outcome = asRecord(details.outcome)
  const escalated = asArray(outcome?.escalated)
    .map(asRecord)
    .filter((row): row is Record<string, unknown> => row !== null)
  const count = asString(outcome?.escalated_count)
  return (
    <div className="space-y-1">
      {basisMap ? (
        <ul className="space-y-0.5">
          {Object.entries(basisMap).map(([rfiId, basis]) => (
            <li key={rfiId} className="break-words">
              <span className="font-medium text-foreground">RFI {rfiId}</span>
              {" — "}
              {asString(basis) ?? "основание не указано"}
            </li>
          ))}
        </ul>
      ) : null}
      {escalated.length > 0 ? (
        <ul className="space-y-0.5">
          {escalated.map((row, index) => {
            const rfiId = asString(row.rfi_id) ?? `#${index + 1}`
            const previous = asString(row.previous_state) ?? "—"
            const next = asString(row.new_state) ?? "—"
            const result = asString(row.result) ?? "—"
            return (
              <li key={`${rfiId}-${index}`} className="break-all">
                Результат по RFI {rfiId}: {previous} → {next} (
                {ESCALATION_RESULT_LABELS[result] ?? result})
              </li>
            )
          })}
        </ul>
      ) : null}
      {count ? (
        <p className="text-foreground">Эскалировано RFI: {count}</p>
      ) : null}
    </div>
  )
}

/**
 * Строка журнала решений (decision_journal) по эскалации RFI:
 * действие, объект-предложение, основание/итог, причина, кто (роль + UUID)
 * и когда. Поля — только из DecisionJournalRead.
 */
export function DecisionJournalRow({ entry }: { entry: DecisionJournalEntry }) {
  const details = asRecord(entry.details) ?? {}
  const items = asArray(details.items)
  const isConfirm = entry.action === "confirm_escalation"
  const isReject = entry.action === "reject_escalation"
  const isProposal = entry.action === "propose_escalation"
  const objectId = entry.entity_id ?? entry.proposal_id

  return (
    <article className="space-y-1.5 rounded-md border border-line px-3 py-2 text-caption">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="flex flex-wrap items-center gap-2">
          <StatusBadge
            tone={JOURNAL_TONES[entry.action] ?? "wait"}
            icon={JOURNAL_ICONS[entry.action] ?? <CircleDashed />}
            label={JOURNAL_ACTION_LABELS[entry.action] ?? entry.action}
          />
          {entry.from_status || entry.to_status ? (
            <span className="text-muted-foreground">
              {entry.from_status ?? "—"} → {entry.to_status ?? "—"}
            </span>
          ) : null}
        </span>
        <span className="text-muted-foreground">
          {formatLogTimestamp(entry.created_at)}
        </span>
      </div>

      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5">
        <dt className="text-muted-foreground">Объект</dt>
        <dd className="break-all">
          {ENTITY_LABELS[entry.entity_type] ?? entry.entity_type}
          {objectId ? <> {objectId}</> : null}
        </dd>
        <dt className="text-muted-foreground">Кто</dt>
        <dd className="break-all">
          <span className="inline-flex items-center gap-1">
            <Bot aria-hidden="true" className="size-3.5" />
            {formatActor(entry.actor_user_id, entry.actor_role)}
          </span>
        </dd>
        <dt className="text-muted-foreground">Когда</dt>
        <dd>{formatLogTimestamp(entry.created_at)}</dd>
        {entry.reason ? (
          <>
            <dt className="text-muted-foreground">Причина</dt>
            <dd className="break-words text-foreground">{entry.reason}</dd>
          </>
        ) : null}
        <dt className="text-muted-foreground">Основание и итог</dt>
        <dd className="space-y-1 text-foreground">
          {isConfirm ? <ConfirmDetails details={details} /> : null}
          {isProposal || isReject ? <DetailItems items={items} /> : null}
          {isReject ? (
            <p>
              {details.mutated === false
                ? "Отказ сохранён; статусы RFI не изменены."
                : "Отказ сохранён."}
            </p>
          ) : null}
          {!isConfirm && !isProposal && !isReject ? (
            <span>См. журнал проекта</span>
          ) : null}
        </dd>
      </dl>
    </article>
  )
}
