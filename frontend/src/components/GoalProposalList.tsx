import { Check, ExternalLink, Pencil, RefreshCw, Sparkles, X } from "lucide-react"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import { StatusBadge } from "@/components/StatusBadge"
import { ProposalAiContext } from "@/components/AiSecurity"
import type { DataSecurityLevel } from "@/api/projectsApi"
import { EvidenceCitationCard } from "@/components/EvidenceCitationCard"
import {
  type GoalProposal,
  type GoalProposalApprove,
} from "@/api/goalApi"
import { formatActor, formatDecisionTimestamp } from "@/lib/decisionTrace"
import {
  PROPOSAL_POLICY_HINTS,
  type ProposalScreenVisibility,
} from "@/lib/proposalPolicy"

const RULE_LABELS: Record<string, string> = {
  договор_срок: "Договор + срок",
  тз_требование: "ТЗ + требование",
  требование_заказчика: "Требование заказчика",
  просроченный_ид: "Просроченные ИД",
}

interface GoalProposalListProps {
  proposals: GoalProposal[]
  premiseNames: Map<string, string>
  onApprove: (data: GoalProposalApprove) => void
  onReject: (proposalId: string) => void
  onEdit: (proposal: GoalProposal) => void
  onRefresh: () => void
  /**
   * Ролевой гейт (G-F08/P2-05): видимость «Утвердить»/«Править»/«Отклонить»
   * по фактической матрице backend — `proposalScreenVisibility("goals", role)`.
   * OBSERVER и неизвестная роль не видят ни одного действия.
   */
  gates: ProposalScreenVisibility
  /** Идёт утверждение — блокируем повторные действия. */
  approving?: boolean
  /** Идёт отклонение — блокируем повторные действия. */
  rejecting?: boolean
  /** Идёт обновление списка предложений. */
  refreshing?: boolean
  /**
   * G-F03: уровень данных проекта (`Project.data_security_level`).
   * `undefined` — проект ещё грузится; `null` — уровень не задан.
   */
  dataSecurityLevel?: DataSecurityLevel | null
}

interface EvidenceEntry {
  field: string
  value: string
  owner: string | null
}

function formatEvidenceValue(value: unknown): string {
  if (value === null || value === undefined || value === "") return "нет данных"
  if (typeof value === "string") return value
  if (typeof value === "number" || typeof value === "boolean") return String(value)
  try {
    return JSON.stringify(value)
  } catch {
    return String(value)
  }
}

function readEvidence(data: Record<string, unknown> | null | undefined): EvidenceEntry[] {
  return Object.entries(data ?? {}).map(([field, raw]) => {
    if (raw !== null && typeof raw === "object" && !Array.isArray(raw)) {
      const record = raw as Record<string, unknown>
      const owner =
        typeof record.owner === "string" && record.owner.trim()
          ? record.owner
          : null
      const value =
        "value" in record
          ? formatEvidenceValue(record.value)
          : formatEvidenceValue(record)
      return { field, value, owner }
    }
    return { field, value: formatEvidenceValue(raw), owner: null }
  })
}

export function GoalProposalList({
  proposals,
  premiseNames,
  onApprove,
  onReject,
  onEdit,
  onRefresh,
  gates,
  approving = false,
  rejecting = false,
  refreshing = false,
  dataSecurityLevel,
}: GoalProposalListProps) {
  // Статус — серверный (G-B06): отклонённое возвращается со status="rejected"
  // и следом; активные — всё остальное.
  const active = proposals.filter((proposal) => proposal.status !== "rejected")
  const rejected = proposals.filter((proposal) => proposal.status === "rejected")
  const busy = approving || rejecting
  const canApprove = gates.approveProposal
  const canEdit = gates.editProposal
  const canReject = gates.rejectProposal

  return (
    <Card>
      <CardHeader className="flex flex-row items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-heading">Предложено системой</h2>
            <Badge variant="outline">{active.length}</Badge>
          </div>
          <p className="text-caption text-muted-foreground">
            {PROPOSAL_POLICY_HINTS.goal}
          </p>
          <ProposalAiContext dataSecurityLevel={dataSecurityLevel} />
        </div>
        <Button
          variant="outline"
          size="sm"
          onClick={onRefresh}
          disabled={refreshing}
        >
          <RefreshCw aria-hidden="true" />
          {refreshing ? "Обновляю…" : "Обновить"}
        </Button>
      </CardHeader>

      <CardContent className="space-y-3">
        {active.length === 0 && rejected.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            Предложений нет — система не нашла вводных, по которым можно
            предложить цель.
          </p>
        ) : null}

        {active.length > 0 ? (
          <ul className="space-y-3">
            {active.map((proposal) => {
              const {
                id,
                premise,
                formulation,
                deadline,
                priority,
                rule,
                premise_ids,
              } = proposal
              // Backend GoalProposalRead не объявляет вложенную `premise`:
              // читаем её только если она реально пришла, иначе — честный текст.
              const evidence = premise ? readEvidence(premise.data) : []

              return (
                <li key={id}>
                  <article
                    aria-label={`Предложение системы: ${formulation}`}
                    className="space-y-3 rounded-lg border border-line bg-surface p-4"
                  >
                    <div className="flex flex-wrap items-center gap-2">
                      <StatusBadge
                        tone="review"
                        icon={<Sparkles />}
                        label="Предложено системой"
                      />
                      <Badge variant="outline">
                        {RULE_LABELS[rule] ?? rule}
                      </Badge>
                      {deadline ? (
                        <Badge variant="outline">Срок: {deadline}</Badge>
                      ) : null}
                      {priority !== null ? (
                        <Badge variant="outline">Приоритет: {priority}</Badge>
                      ) : null}
                    </div>

                    <h3 className="text-base font-medium">{formulation}</h3>

                    {/* muted на sunken даёт 4,27:1 — ниже 4,5:1 (ТЗ §8.1.1). */}
                    <div className="space-y-1.5 rounded-md bg-surface-sunken px-3 py-2 text-caption text-foreground">
                      <p className="font-medium text-foreground">
                        Основание предложения
                      </p>
                      {premise ? (
                        <>
                          <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
                            <dt>Вводная</dt>
                            <dd className="text-foreground">{premise.name}</dd>
                            <dt>Источник</dt>
                            <dd>{premise.source || "нет данных"}</dd>
                            <dt>Документ</dt>
                            <dd>
                              {premise.link ? (
                                <a
                                  href={premise.link}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="inline-flex items-center gap-1 rounded-sm text-primary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:shadow-ring"
                                >
                                  <ExternalLink
                                    aria-hidden="true"
                                    className="size-3.5"
                                  />
                                  Ссылка на источник
                                </a>
                              ) : (
                                "нет данных"
                              )}
                            </dd>
                          </dl>

                          {evidence.length > 0 ? (
                            <div className="space-y-1">
                              <p className="font-medium text-foreground">
                                Данные вводной
                              </p>
                              {evidence.map((entry) => (
                                <div
                                  key={entry.field}
                                  className="flex flex-wrap items-center gap-2"
                                >
                                  <span className="font-medium">
                                    {entry.field}:
                                  </span>
                                  <span className="break-words">
                                    {entry.value}
                                  </span>
                                  <Badge variant="secondary">
                                    {entry.owner
                                      ? `владелец: ${entry.owner}`
                                      : "владелец: нет данных"}
                                  </Badge>
                                </div>
                              ))}
                            </div>
                          ) : (
                            <p>Данные вводной не заполнены — «нет данных».</p>
                          )}
                        </>
                      ) : (
                        <p>
                          Детали вводной не переданы в ответе API — проверьте
                          вводные по её идентификаторам ниже.
                        </p>
                      )}

                      {premise_ids.length > 0 ? (
                        <div className="flex flex-wrap gap-1 pt-1">
                          {premise_ids.map((pid) => (
                            <Badge key={pid} variant="outline" className="text-xs">
                              {premiseNames.get(pid) ?? "Вводная"}
                            </Badge>
                          ))}
                        </div>
                      ) : null}
                    </div>

                    <EvidenceCitationCard source={proposal} />

                    {canApprove || canEdit || canReject ? (
                      <div className="flex flex-wrap items-center gap-2">
                        {canApprove ? (
                          <Button
                            size="sm"
                            disabled={busy}
                            onClick={() =>
                              onApprove({
                                formulation,
                                deadline: deadline || null,
                                priority: priority ?? null,
                                premise_ids,
                                proposal_id: id,
                              })
                            }
                          >
                            <Check aria-hidden="true" />
                            {approving ? "Утверждаю…" : "Утвердить"}
                          </Button>
                        ) : null}
                        {canEdit ? (
                          <Button
                            variant="outline"
                            size="sm"
                            disabled={busy}
                            onClick={() => onEdit(proposal)}
                          >
                            <Pencil aria-hidden="true" /> Править
                          </Button>
                        ) : null}
                        {canReject ? (
                          <Button
                            variant="ghost"
                            size="sm"
                            disabled={busy}
                            onClick={() => onReject(id)}
                          >
                            <X aria-hidden="true" /> Отклонить
                          </Button>
                        ) : null}
                      </div>
                    ) : null}
                  </article>
                </li>
              )
            })}
          </ul>
        ) : null}

        {rejected.length > 0 ? (
          <section
            aria-label="Отклонённые предложения"
            className="space-y-2"
          >
            <h3 className="text-caption font-medium text-muted-foreground">
              Отклонено ({rejected.length}) — цель не создана; отклонение
              сохранено на сервере
            </h3>
            <ul className="space-y-2">
              {rejected.map((proposal) => (
                <li key={proposal.id}>
                  <article
                    aria-label={`Отклонённое предложение: ${proposal.formulation}`}
                    className="space-y-1 rounded-lg border border-line bg-surface-sunken px-4 py-3"
                  >
                    <div className="flex flex-wrap items-center gap-2">
                      <StatusBadge
                        tone="closed"
                        icon={<X />}
                        label="Отклонено"
                      />
                      <span className="text-caption text-status-closed-on">
                        {RULE_LABELS[proposal.rule] ?? proposal.rule}
                      </span>
                    </div>
                    <p className="text-sm text-status-closed-on">
                      {proposal.formulation}
                    </p>
                    <p className="text-caption text-status-closed-on">
                      Цель из предложения не будет создана.
                    </p>
                    <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-caption text-status-closed-on">
                      <dt>Кто отклонил</dt>
                      <dd className="break-all">
                        {formatActor(proposal.rejected_by)}
                      </dd>
                      <dt>Когда</dt>
                      <dd>{formatDecisionTimestamp(proposal.rejected_at)}</dd>
                      <dt>Причина</dt>
                      <dd className="break-words">
                        {proposal.rejection_reason || "причина не указана"}
                      </dd>
                    </dl>
                  </article>
                </li>
              ))}
            </ul>
          </section>
        ) : null}
      </CardContent>
    </Card>
  )
}
