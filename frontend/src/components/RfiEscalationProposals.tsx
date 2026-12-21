import type { ReactNode } from "react"
import {
  CircleCheck,
  CircleDashed,
  CircleX,
  Clock,
  Loader2,
  MessageSquare,
  Send,
  ShieldAlert,
  Sparkles,
  TriangleAlert,
  X,
} from "lucide-react"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { ErrorState } from "@/components/ErrorState"
import { StatusBadge, type StatusTone } from "@/components/StatusBadge"
import {
  AGENT_ACTION_LABELS,
  PROPOSAL_STATUS_LABELS,
  formatLogTimestamp,
  type RfiAgentRunResult,
  type RfiEscalationItem,
  type RfiEscalationProposal,
} from "@/api/rfiAgentApi"
import { RFI_STATE_LABELS, formatIsoDate, type RfiState } from "@/api/rfiApi"
import { formatActor } from "@/lib/decisionTrace"
import { RFI_STATE_TONE } from "@/lib/statusTones"

const PROPOSAL_TONES: Record<string, StatusTone> = {
  proposed: "review",
  confirmed: "done",
  rejected: "closed",
}

const PROPOSAL_ICONS: Record<string, ReactNode> = {
  proposed: <Sparkles />,
  confirmed: <CircleCheck />,
  rejected: <CircleX />,
}

export function RowsSkeleton({ rows = 3 }: { rows?: number }) {
  return (
    <div
      role="status"
      aria-busy="true"
      aria-label="Загрузка данных"
      className="space-y-2"
    >
      <span className="sr-only">Загрузка данных…</span>
      {Array.from({ length: rows }, (_, index) => (
        <Skeleton key={index} className="h-9 w-full" />
      ))}
    </div>
  )
}

const RFI_STATE_ICONS: Record<RfiState, ReactNode> = {
  open: <CircleDashed />,
  sent: <Send />,
  answered: <MessageSquare />,
  registered: <CircleCheck />,
  closed: <CircleX />,
  escalated: <TriangleAlert />,
}

function rfiStateLabel(state: string | null): string {
  if (!state) return "не задано"
  return RFI_STATE_LABELS[state as RfiState] ?? state
}

function rfiStateTone(state: string | null): StatusTone {
  if (!state) return "wait"
  return RFI_STATE_TONE[state as RfiState] ?? "wait"
}

/** Перечень пунктов предложения: RFI, основание, последствие. */
export function EscalationItems({ items }: { items: RfiEscalationItem[] }) {
  return (
    <ul className="space-y-2">
      {items.map((item) => (
        <li
          key={item.rfi_id}
          className="space-y-1 rounded-md border border-line bg-surface px-3 py-2"
        >
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm font-medium">{item.title}</span>
            <StatusBadge
              tone={rfiStateTone(item.rfi_state)}
              icon={
                RFI_STATE_ICONS[item.rfi_state as RfiState] ?? <CircleDashed />
              }
              label={rfiStateLabel(item.rfi_state)}
              title="Текущее состояние RFI (до подтверждения не меняется)"
            />
          </div>
          <p className="text-caption text-muted-foreground">
            RFI {item.rfi_id} · срок ответа: {formatIsoDate(item.rfi_due_date)}{" "}
            · просрочено дней: {item.days_overdue}
          </p>
          <p className="text-caption text-foreground">
            <span className="font-medium">Основание:</span> {item.basis}
          </p>
          <p className="text-caption text-foreground">
            <span className="font-medium">Последствие:</span>{" "}
            {item.consequence}
          </p>
        </li>
      ))}
    </ul>
  )
}

interface DecisionButtonsProps {
  proposal: RfiEscalationProposal
  canDecide: boolean
  anyPending: boolean
  confirming: boolean
  rejecting: boolean
  onConfirm: (proposal: RfiEscalationProposal) => void
  onReject: (proposal: RfiEscalationProposal) => void
}

export function DecisionButtons({
  proposal,
  canDecide,
  anyPending,
  confirming,
  rejecting,
  onConfirm,
  onReject,
}: DecisionButtonsProps) {
  if (!canDecide) {
    return (
      <p className="flex items-start gap-1.5 text-caption text-muted-foreground">
        <ShieldAlert aria-hidden="true" className="mt-0.5 size-3.5 shrink-0" />
        <span>
          Подтверждение и отклонение эскалации доступны только ГИП или
          администратору. Просмотр открыт всем участникам проекта; статусы RFI
          не изменены.
        </span>
      </p>
    )
  }
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Button
        size="sm"
        disabled={anyPending}
        onClick={() => {
          onConfirm(proposal)
        }}
      >
        {confirming ? (
          <Loader2 aria-hidden="true" className="animate-spin" />
        ) : (
          <CircleCheck aria-hidden="true" />
        )}
        {confirming ? "Подтверждаю…" : "Подтвердить эскалацию"}
      </Button>
      <Button
        variant="outline"
        size="sm"
        disabled={anyPending}
        onClick={() => {
          onReject(proposal)
        }}
      >
        {rejecting ? (
          <Loader2 aria-hidden="true" className="animate-spin" />
        ) : (
          <X aria-hidden="true" />
        )}
        Отклонить предложение
      </Button>
    </div>
  )
}

interface EscalationPreviewCardProps {
  preview: RfiAgentRunResult
  proposal: RfiEscalationProposal | null
  canDecide: boolean
  anyPending: boolean
  confirming: boolean
  rejecting: boolean
  onConfirm: (proposal: RfiEscalationProposal) => void
  onReject: (proposal: RfiEscalationProposal) => void
}

/** Предпросмотр последнего запуска: статусы ещё не изменены. */
export function EscalationPreviewCard({
  preview,
  proposal,
  canDecide,
  anyPending,
  confirming,
  rejecting,
  onConfirm,
  onReject,
}: EscalationPreviewCardProps) {
  return (
    <div
      aria-label="Предпросмотр эскалации"
      className="space-y-3 rounded-md border border-line bg-surface-sunken p-3"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-semibold">
          {preview.status === "proposed"
            ? "Предпросмотр: предложение эскалации"
            : "Предпросмотр: эскалировать нечего"}
        </h3>
        <Badge variant="outline">
          {AGENT_ACTION_LABELS.run}: проверено {preview.checked}
        </Badge>
      </div>

      {preview.status === "proposed" && proposal ? (
        <>
          <p className="flex items-start gap-1.5 rounded-md border border-line bg-surface px-3 py-2 text-caption text-foreground">
            <TriangleAlert
              aria-hidden="true"
              className="mt-0.5 size-4 shrink-0 text-status-attention"
            />
            <span>
              Статусы RFI пока не изменены. Подтверждение переведёт
              перечисленные RFI в состояние «Эскалирован» — это необратимо,
              откат через интерфейс не предусмотрен. Если хотя бы один RFI уже
              не требует эскалации, сервер отклонит подтверждение целиком.
            </span>
          </p>
          <p className="text-caption text-muted-foreground">
            Предложение:{" "}
            <span className="break-all">{preview.proposal_id}</span>. Повторный
            запуск по тому же набору RFI переиспользует это предложение.
          </p>
          <EscalationItems items={preview.items} />
          <DecisionButtons
            proposal={proposal}
            canDecide={canDecide}
            anyPending={anyPending}
            confirming={confirming}
            rejecting={rejecting}
            onConfirm={onConfirm}
            onReject={onReject}
          />
        </>
      ) : (
        <p className="text-sm text-muted-foreground">
          Просроченных RFI для эскалации нет — предложение не сформировано,
          статусы RFI не изменены.
        </p>
      )}
    </div>
  )
}

/** Результат только что принятого решения (ответ confirm/reject). */
export function DecisionResultCard({
  result,
  onDismiss,
}: {
  result: RfiEscalationProposal
  onDismiss: () => void
}) {
  return (
    <div
      role="status"
      className="space-y-2 rounded-md border border-line bg-surface-sunken p-3"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="flex flex-wrap items-center gap-2 text-sm font-semibold">
          Решение по предложению
          <StatusBadge
            tone={PROPOSAL_TONES[result.status] ?? "wait"}
            icon={PROPOSAL_ICONS[result.status] ?? <CircleDashed />}
            label={PROPOSAL_STATUS_LABELS[result.status] ?? result.status}
          />
        </h3>
        <Button variant="ghost" size="sm" onClick={onDismiss}>
          <X aria-hidden="true" /> Скрыть
        </Button>
      </div>
      <p className="text-caption text-muted-foreground">
        Предложение: <span className="break-all">{result.id}</span>
      </p>
      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-caption">
        <dt className="text-muted-foreground">Кто решил</dt>
        <dd className="break-all">{formatActor(result.decided_by)}</dd>
        <dt className="text-muted-foreground">Когда</dt>
        <dd>{formatLogTimestamp(result.decided_at)}</dd>
        {result.reason ? (
          <>
            <dt className="text-muted-foreground">Причина</dt>
            <dd className="break-words">{result.reason}</dd>
          </>
        ) : null}
      </dl>
      {result.status === "confirmed" ? (
        <div className="space-y-1 text-caption">
          <p className="text-status-done-on">
            <CircleCheck aria-hidden="true" className="mr-1 inline size-3.5" />
            Эскалация применена: RFI переведены в состояние «Эскалирован» (
            {result.outcome?.escalated_count ?? 0} шт.).
          </p>
          {result.outcome?.escalated.length ? (
            <ul className="space-y-0.5 text-muted-foreground">
              {result.outcome.escalated.map((row) => (
                <li key={row.rfi_id} className="break-all">
                  RFI {row.rfi_id}: {row.previous_state ?? "—"} →{" "}
                  {row.new_state ?? "—"} ({row.result})
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : (
        <p className="text-caption text-foreground">
          <CircleX aria-hidden="true" className="mr-1 inline size-3.5" />
          Отказ сохранён на сервере; статусы RFI не изменены. Подтвердить это
          предложение уже нельзя — потребуется новый запуск анализа.
        </p>
      )}
    </div>
  )
}

interface ActiveEscalationProposalsProps {
  proposals: RfiEscalationProposal[]
  isPending: boolean
  isError: boolean
  errorDetail?: string
  onRetry: () => void
  canDecide: boolean
  anyPending: boolean
  confirmingId: string | null
  rejectingId: string | null
  onConfirm: (proposal: RfiEscalationProposal) => void
  onReject: (proposal: RfiEscalationProposal) => void
}

/** Активные предложения эскалации: ждут решения уполномоченного. */
export function ActiveEscalationProposals({
  proposals,
  isPending,
  isError,
  errorDetail,
  onRetry,
  canDecide,
  anyPending,
  confirmingId,
  rejectingId,
  onConfirm,
  onReject,
}: ActiveEscalationProposalsProps) {
  return (
    <div className="space-y-2">
      <h3 className="text-sm font-semibold">
        Предложения эскалации, ожидающие решения{" "}
        <span className="text-muted-foreground">({proposals.length})</span>
      </h3>
      {isPending ? (
        <RowsSkeleton rows={2} />
      ) : isError ? (
        <ErrorState
          message="Не удалось загрузить предложения эскалации"
          detail={errorDetail}
          onRetry={onRetry}
        />
      ) : proposals.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          Активных предложений эскалации нет. Запустите анализ, чтобы проверить
          просроченные RFI.
        </p>
      ) : (
        <div className="space-y-3">
          {proposals.map((proposal) => (
            <article
              key={proposal.id}
              aria-label={`Предложение эскалации ${proposal.id}`}
              className="space-y-2 rounded-md border border-line bg-surface p-3"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="flex flex-wrap items-center gap-2">
                  <StatusBadge
                    tone={PROPOSAL_TONES[proposal.status] ?? "wait"}
                    icon={PROPOSAL_ICONS[proposal.status] ?? <CircleDashed />}
                    label={
                      PROPOSAL_STATUS_LABELS[proposal.status] ??
                      proposal.status
                    }
                  />
                  <Badge variant="outline">
                    Пунктов: {proposal.items.length}
                  </Badge>
                </span>
                <span className="inline-flex items-center gap-1 text-caption text-muted-foreground">
                  <Clock aria-hidden="true" className="size-3.5" />
                  Создано: {formatLogTimestamp(proposal.created_at)}
                </span>
              </div>
              <p className="text-caption text-muted-foreground">
                Предложение: <span className="break-all">{proposal.id}</span>
              </p>
              <EscalationItems items={proposal.items} />
              <DecisionButtons
                proposal={proposal}
                canDecide={canDecide}
                anyPending={anyPending}
                confirming={confirmingId === proposal.id}
                rejecting={rejectingId === proposal.id}
                onConfirm={onConfirm}
                onReject={onReject}
              />
            </article>
          ))}
        </div>
      )}
    </div>
  )
}

/** Решённые предложения (подтверждено/отклонено) — серверный след решения. */
export function DecidedEscalationProposals({
  proposals,
}: {
  proposals: RfiEscalationProposal[]
}) {
  if (proposals.length === 0) return null
  return (
    <div className="space-y-2">
      <h3 className="text-sm font-semibold">
        Решения по предложениям эскалации{" "}
        <span className="text-muted-foreground">({proposals.length})</span>
      </h3>
      <ul className="space-y-2">
        {proposals.map((proposal) => (
          <li
            key={proposal.id}
            className="space-y-1 rounded-md border border-line bg-surface-sunken px-3 py-2 text-caption"
          >
            <div className="flex flex-wrap items-center gap-2">
              <StatusBadge
                tone={PROPOSAL_TONES[proposal.status] ?? "wait"}
                icon={PROPOSAL_ICONS[proposal.status] ?? <CircleDashed />}
                label={
                  PROPOSAL_STATUS_LABELS[proposal.status] ?? proposal.status
                }
              />
              <span className="break-all text-muted-foreground">
                {proposal.id}
              </span>
            </div>
            <p className="break-words">
              {proposal.items.map((item) => item.title).join("; ") ||
                "Пункты не указаны"}
            </p>
            <p className="text-muted-foreground">
              Решил:{" "}
              <span className="break-all">{formatActor(proposal.decided_by)}</span>
              {" · "}Когда: {formatLogTimestamp(proposal.decided_at)}
            </p>
            {proposal.reason ? (
              <p className="break-words">Причина: {proposal.reason}</p>
            ) : null}
            {proposal.status === "confirmed" && proposal.outcome ? (
              <p>
                Эскалировано RFI: {proposal.outcome.escalated_count}
                {proposal.outcome.escalated.length > 0
                  ? ` (${proposal.outcome.escalated
                      .map(
                        (row) =>
                          `${row.previous_state ?? "—"} → ${row.new_state ?? "—"}`,
                      )
                      .join("; ")})`
                  : ""}
              </p>
            ) : null}
            {proposal.status === "rejected" ? (
              <p>Статусы RFI не изменены.</p>
            ) : null}
          </li>
        ))}
      </ul>
    </div>
  )
}
