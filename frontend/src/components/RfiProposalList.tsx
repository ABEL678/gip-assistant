import {
  ArrowUp,
  Check,
  ExternalLink,
  Pencil,
  RefreshCw,
  Sparkles,
  X,
} from "lucide-react"
import { Link } from "react-router-dom"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import { StatusBadge } from "@/components/StatusBadge"
import { ProposalAiContext } from "@/components/AiSecurity"
import type { DataSecurityLevel } from "@/api/projectsApi"
import { EvidenceCitationCard } from "@/components/EvidenceCitationCard"
import { type RfiProposal, proposalKey } from "@/api/rfiApi"
import { formatActor, formatDecisionTimestamp } from "@/lib/decisionTrace"
import {
  PROPOSAL_POLICY_HINTS,
  type ProposalScreenVisibility,
} from "@/lib/proposalPolicy"

const RULE_LABELS: Record<string, string> = {
  decision_без_ид: "Решение без ИД",
  rfi_просрочен: "RFI просрочен",
  goal_без_данных: "Цель без данных",
}

interface RfiProposalListProps {
  projectId: string
  proposals: RfiProposal[]
  decisionLabels: Map<string, string>
  goalLabels: Map<string, string>
  onCreateFromProposal: (proposal: RfiProposal) => void
  onEscalate: (proposal: RfiProposal) => void
  onRefresh: () => void
  /** «Отклонить»: серверное сохранение отказа (G-B06), запись остаётся с пометкой. */
  onReject: (proposal: RfiProposal) => void
  /** «Править»: открывает форму с подставленными полями предложения. */
  onEdit: (proposal: RfiProposal) => void
  /**
   * Ролевой гейт (G-F08/P2-05): видимость действий по предложению по
   * фактической матрице backend — `proposalScreenVisibility("rfi", role)`.
   * «Утвердить» (from-proposal), «Править» и «Отклонить» — роли записи;
   * «Эскалировать» существующий RFI — только ГИП/ADMIN (`require_gip_or_admin`),
   * GROUP_LEAD/ORG_HEAD этой кнопки не видят (сервер ответит 403).
   */
  gates: ProposalScreenVisibility
  /** Идёт утверждение/эскалация — блокируем повторные действия. */
  approving: boolean
  /** Идёт отклонение предложения — блокируем повторные действия. */
  rejecting?: boolean
  /** Идёт обновление списка предложений. */
  refreshing?: boolean
  /**
   * G-F03: уровень данных проекта (`Project.data_security_level`).
   * `undefined` — проект ещё грузится; `null` — уровень не задан.
   */
  dataSecurityLevel?: DataSecurityLevel | null
}

export function RfiProposalList({
  projectId,
  proposals,
  decisionLabels,
  goalLabels,
  onCreateFromProposal,
  onEscalate,
  onRefresh,
  onReject,
  onEdit,
  gates,
  approving,
  rejecting = false,
  refreshing = false,
  dataSecurityLevel,
}: RfiProposalListProps) {
  // Статус — серверный (G-B06): отклонённое возвращается со status="rejected"
  // и следом; в активных не показываем.
  const active = proposals.filter((proposal) => proposal.status !== "rejected")
  const rejected = proposals.filter((proposal) => proposal.status === "rejected")
  const busy = approving || rejecting
  const canApprove = gates.approveProposal
  const canManualEscalate = gates.manualEscalateRfi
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
            {PROPOSAL_POLICY_HINTS.rfi}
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
            Предложений нет — система не нашла оснований предложить RFI.
          </p>
        ) : null}

        {active.length > 0 ? (
          <ul className="space-y-3">
            {active.map((proposal) => {
              const key = proposalKey(proposal)
              const hasDecision = Boolean(proposal.reason_decision_id)
              const hasGoal = Boolean(proposal.reason_goal_id)
              const hasCause = hasDecision || hasGoal
              const isCreate = proposal.action === "create"
              const cannotCreate = !hasCause || !proposal.rfi_due_date
              const cannotEscalate = !proposal.existing_rfi_id
              const canAct =
                (isCreate ? canApprove : canManualEscalate) ||
                canEdit ||
                canReject

              const decisionLabel = proposal.reason_decision_id
                ? (decisionLabels.get(proposal.reason_decision_id) ??
                  proposal.reason_decision_id)
                : null
              const goalLabel = proposal.reason_goal_id
                ? (goalLabels.get(proposal.reason_goal_id) ??
                  proposal.reason_goal_id)
                : null

              return (
                <li key={key}>
                  <article
                    aria-label={`Предложение системы: ${proposal.formulation}`}
                    className="space-y-3 rounded-lg border border-line bg-surface p-4"
                  >
                    <div className="flex flex-wrap items-center gap-2">
                      <StatusBadge
                        tone="review"
                        icon={<Sparkles />}
                        label="Предложено системой"
                      />
                      <Badge variant={isCreate ? "default" : "destructive"}>
                        {isCreate ? "Создать RFI" : "Эскалировать"}
                      </Badge>
                      <Badge variant="outline">
                        {RULE_LABELS[proposal.rule] ?? proposal.rule}
                      </Badge>
                      {proposal.rfi_due_date ? (
                        <Badge variant="outline">
                          Срок: {proposal.rfi_due_date}
                        </Badge>
                      ) : null}
                    </div>

                    <h3 className="text-base font-medium">
                      {proposal.formulation}
                    </h3>

                    {/* muted на sunken даёт 4,27:1 — ниже 4,5:1 (ТЗ §8.1.1). */}
                    <div className="space-y-1.5 rounded-md bg-surface-sunken px-3 py-2 text-caption text-foreground">
                      <p className="font-medium text-foreground">
                        Основание предложения
                      </p>
                      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
                        <dt>Правило</dt>
                        <dd className="text-foreground">
                          {RULE_LABELS[proposal.rule] ?? proposal.rule}
                        </dd>
                        <dt>Причина</dt>
                        <dd>
                          {decisionLabel ? (
                            <Link
                              to={`/projects/${projectId}/decisions`}
                              className="inline-flex items-center gap-1 rounded-sm text-primary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:shadow-ring"
                            >
                              <ExternalLink
                                aria-hidden="true"
                                className="size-3.5"
                              />
                              Решение: {decisionLabel}
                            </Link>
                          ) : goalLabel ? (
                            <Link
                              to={`/projects/${projectId}/goals?goal=${proposal.reason_goal_id}`}
                              className="inline-flex items-center gap-1 rounded-sm text-primary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:shadow-ring"
                            >
                              <ExternalLink
                                aria-hidden="true"
                                className="size-3.5"
                              />
                              Цель: {goalLabel}
                            </Link>
                          ) : (
                            "нет данных"
                          )}
                        </dd>
                        <dt>Обоснование</dt>
                        <dd className="break-words">
                          {proposal.rationale || "нет данных"}
                        </dd>
                        {proposal.existing_rfi_id ? (
                          <>
                            <dt>Существующий RFI</dt>
                            <dd className="break-all">
                              {proposal.existing_rfi_id}
                            </dd>
                          </>
                        ) : null}
                      </dl>

                      {proposal.reason_goal_id ? (
                        <Link
                          to={`/projects/${projectId}/goals?goal=${proposal.reason_goal_id}`}
                          className="inline-flex items-center gap-1 rounded-sm text-primary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:shadow-ring"
                        >
                          <ExternalLink
                            aria-hidden="true"
                            className="size-3.5"
                          />
                          Проверить вердикт цели
                        </Link>
                      ) : null}
                    </div>

                    {/* G-F10: доказательство/цитаты — до утверждения; DTO RFI
                        не содержит references[]/citations[]/evidence,
                        поэтому карточка честно показывает «не подтверждено». */}
                    <EvidenceCitationCard source={proposal} />

                    {canAct ? (
                      <div className="flex flex-wrap items-center gap-2">
                        {isCreate ? (
                          canApprove ? (
                            <Button
                              size="sm"
                              onClick={() => onCreateFromProposal(proposal)}
                              disabled={busy || cannotCreate}
                            >
                              <Check aria-hidden="true" />
                              {approving ? "Утверждаю…" : "Утвердить"}
                            </Button>
                          ) : null
                        ) : canManualEscalate ? (
                          <Button
                            size="sm"
                            onClick={() => onEscalate(proposal)}
                            disabled={busy || cannotEscalate}
                          >
                            <ArrowUp aria-hidden="true" />
                            {approving ? "Эскалирую…" : "Эскалировать"}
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
                            onClick={() => onReject(proposal)}
                          >
                            <X aria-hidden="true" /> Отклонить
                          </Button>
                        ) : null}
                      </div>
                    ) : null}

                    {isCreate && cannotCreate ? (
                      <p className="text-caption text-status-attention-on">
                        <span className="inline-flex items-center gap-1">
                          <X aria-hidden="true" className="size-3.5" />
                          У предложения нет причины или срока — утвердить
                          нельзя; поправьте предложение через «Править».
                        </span>
                      </p>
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
              Отклонено ({rejected.length}) — RFI не создан; отклонение
              сохранено на сервере
            </h3>
            <ul className="space-y-2">
              {rejected.map((proposal) => (
                <li key={proposalKey(proposal)}>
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
                      {proposal.action === "create"
                        ? "RFI из предложения не будет создан."
                        : "Эскалация по предложению не применена."}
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
