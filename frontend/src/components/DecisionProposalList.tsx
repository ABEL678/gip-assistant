import { Check, Pencil, RefreshCw, Sparkles, X } from "lucide-react"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import { StatusBadge } from "@/components/StatusBadge"
import { ProposalAiContext } from "@/components/AiSecurity"
import type { DataSecurityLevel } from "@/api/projectsApi"
import { EvidenceCitationCard } from "@/components/EvidenceCitationCard"
import {
  type DecisionProposal,
  type DecisionProposalApprove,
} from "@/api/decisionApi"
import { formatActor, formatDecisionTimestamp } from "@/lib/decisionTrace"
import {
  PROPOSAL_POLICY_HINTS,
  type ProposalScreenVisibility,
} from "@/lib/proposalPolicy"

const RULE_LABELS: Record<string, string> = {
  goal_без_решения: "Цель без решения",
  срок_из_вводных: "Срок из вводных",
}

const EMPTY_NAMES: ReadonlyMap<string, string> = new Map()

interface DecisionProposalListProps {
  proposals: DecisionProposal[]
  onApprove: (data: DecisionProposalApprove) => void
  onReject: (proposalId: string) => void
  onEdit: (proposal: DecisionProposal) => void
  onRefresh: () => void
  /** Имена вводных по ID — для доказательства «на что опирается предложение». */
  premiseNames?: ReadonlyMap<string, string>
  /** Формулировки целей по ID — для доказательства предложения. */
  goalNames?: ReadonlyMap<string, string>
  /**
   * Ролевой гейт (G-F08/P2-05): видимость «Утвердить»/«Править»/«Отклонить»
   * по фактической матрице backend — `proposalScreenVisibility("decisions", role)`.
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

export function DecisionProposalList({
  proposals,
  onApprove,
  onReject,
  onEdit,
  onRefresh,
  premiseNames = EMPTY_NAMES,
  goalNames = EMPTY_NAMES,
  gates,
  approving = false,
  rejecting = false,
  refreshing = false,
  dataSecurityLevel,
}: DecisionProposalListProps) {
  // Статус — серверный (G-B06): отклонённое возвращается со status="rejected".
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
            {PROPOSAL_POLICY_HINTS.decision}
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
            Предложений нет — система не нашла целей или вводных, по которым
            можно предложить решение.
          </p>
        ) : null}

        {active.length > 0 ? (
          <ul className="space-y-3">
            {active.map((proposal) => {
              const { id, formulation, rationale, rule, premise_ids, goal_ids } =
                proposal
              const ruleLabel = RULE_LABELS[rule] ?? rule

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
                      <Badge variant="outline">{ruleLabel}</Badge>
                    </div>

                    <h3 className="text-base font-medium">{formulation}</h3>

                    {/* muted на sunken даёт 4,27:1 — ниже 4,5:1 (ТЗ §8.1.1). */}
                    <div className="space-y-1.5 rounded-md bg-surface-sunken px-3 py-2 text-caption text-foreground">
                      <p className="font-medium text-foreground">
                        Основание предложения
                      </p>
                      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
                        <dt>Правило</dt>
                        <dd>{ruleLabel}</dd>
                        <dt>Обоснование</dt>
                        {/* muted на sunken ниже 4,5:1 — текст остаётся foreground. */}
                        <dd>{rationale || "нет данных"}</dd>
                        <dt>Вводные</dt>
                        <dd>
                          {premise_ids.length > 0
                            ? premise_ids
                                .map(
                                  (pid) =>
                                    premiseNames.get(pid) ?? "Вводная (нет в списке)",
                                )
                                .join(", ")
                            : "нет данных"}
                        </dd>
                        <dt>Цели</dt>
                        <dd>
                          {goal_ids.length > 0
                            ? goal_ids
                                .map(
                                  (gid) =>
                                    goalNames.get(gid) ?? "Цель (нет в списке)",
                                )
                                .join(", ")
                            : "нет данных"}
                        </dd>
                      </dl>
                    </div>

                    {/* G-F10: доказательство/цитаты — до утверждения; DTO
                        решений не содержит references[]/citations[]/evidence,
                        поэтому карточка честно показывает «не подтверждено». */}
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
                                rationale: rationale || null,
                                premise_ids,
                                goal_ids,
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
              Отклонено ({rejected.length}) — решение не создано; отклонение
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
                      Решение из предложения не будет создано.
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
