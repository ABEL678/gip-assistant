import { useState, type FormEvent } from "react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import { MANAGEMENT_DECISION_BASIS_LABELS } from "@/lib/managementActions"
import { useDecisionProposals } from "@/hooks/useDecisions"
import {
  DECISION_BASIS_REF_MAX,
  DECISION_FORMULATION_MAX,
  DECISION_RATIONALE_MAX,
  DECISION_REASON_MAX,
  MANUAL_PROPOSAL_OPTION,
  PROPOSAL_ID_MAX,
  proposalOptionLabel,
  proposalSelectValue,
  type DecisionDraftInput,
} from "@/lib/gipDecisionForms"

const BASIS_OPTIONS = ["bi_slice", "rule", "llm_proposal"] as const
const FIELD_CLASS =
  "h-ctl-sm rounded-md border border-input bg-background px-2 text-foreground focus-visible:outline-none focus-visible:shadow-ring disabled:opacity-50"

interface DecisionDraftFormProps {
  /** Проект черновика — источник фактических предложений (`GET .../decisions/proposals`). */
  projectId: string
  mode: "create" | "edit"
  initial: DecisionDraftInput
  pending: boolean
  /** Возвращает `true`, если форма должна закрыться (успех/нет изменений). */
  onSubmit: (values: DecisionDraftInput) => Promise<boolean>
  onCancel: () => void
}

/**
 * G-B08: форма черновика ManagementDecision (`proposed`).
 *
 * Создание: `POST /projects/{project_id}/management-decisions` — поля
 * `release_stage_id` (этап карточки), `formulation`, `basis`, `basis_ref?`,
 * `rationale?`, `reason?`, `proposal_id?`. Предложение-источник выбирается из
 * фактического списка `GET /projects/{project_id}/decisions/proposals` либо
 * вводится вручную (UUID); формулировка/обоснование вручную не подменяются.
 * `proposal_id` уходит только когда выбран/введён; статус не передаётся.
 * Правка: `PATCH .../management-decisions/{decision_id}` — только изменённые
 * поля (`ManagementDecisionUpdateIn` не принимает `proposal_id`). Проверку и
 * сборку тела делает `gipDecisionForms.ts`, сервер — правда по правам/статусу
 * (403/404/409 показываются в панели).
 */
export function DecisionDraftForm({
  projectId,
  mode,
  initial,
  pending,
  onSubmit,
  onCancel,
}: DecisionDraftFormProps) {
  const [values, setValues] = useState<DecisionDraftInput>(initial)
  const [manualProposal, setManualProposal] = useState(false)
  const proposalsQuery = useDecisionProposals(projectId, mode === "create")
  const proposals = proposalsQuery.data ?? []
  const activeProposals = proposals.filter(
    (proposal) => proposal.status === "active",
  )
  const rejectedProposals = proposals.filter(
    (proposal) => proposal.status !== "active",
  )
  const proposalSelect = proposalSelectValue(values.proposal_id, activeProposals)
  const showManualProposal =
    manualProposal || proposalSelect === MANUAL_PROPOSAL_OPTION
  const idPrefix = `decision-draft-${mode}`

  const update = (field: keyof DecisionDraftInput, value: string) => {
    setValues((previous) => ({ ...previous, [field]: value }))
  }

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (pending) return
    await onSubmit(values)
  }

  return (
    <form
      aria-label={
        mode === "create"
          ? "Новый черновик решения"
          : "Редактирование черновика решения"
      }
      className="space-y-2 rounded-md border border-line bg-surface-sunken p-2.5 text-caption text-foreground"
      onSubmit={(event) => {
        void handleSubmit(event)
      }}
    >
      <p className="font-medium">
        {mode === "create"
          ? "Новый черновик решения"
          : "Редактирование черновика решения"}
      </p>

      <div className="space-y-1">
        <label htmlFor={`${idPrefix}-formulation`} className="block font-medium">
          Формулировка решения
        </label>
        <Textarea
          id={`${idPrefix}-formulation`}
          name="formulation"
          value={values.formulation}
          onChange={(event) => update("formulation", event.target.value)}
          maxLength={DECISION_FORMULATION_MAX}
          rows={2}
          required
          disabled={pending}
          aria-describedby={`${idPrefix}-formulation-hint`}
        />
        <p
          id={`${idPrefix}-formulation-hint`}
          className="text-muted-foreground"
        >
          От 10 до {DECISION_FORMULATION_MAX} символов.
        </p>
      </div>

      <div className="grid gap-2 sm:grid-cols-2">
        <label className="flex flex-col gap-1">
          <span>Основание решения</span>
          <select
            name="basis"
            value={values.basis}
            onChange={(event) => update("basis", event.target.value)}
            required
            disabled={pending}
            className={FIELD_CLASS}
          >
            <option value="">— выберите —</option>
            {BASIS_OPTIONS.map((basis) => (
              <option key={basis} value={basis}>
                {MANAGEMENT_DECISION_BASIS_LABELS[basis]}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1">
          <span>Ссылка на основание (необязательно)</span>
          <Input
            name="basis_ref"
            value={values.basis_ref}
            onChange={(event) => update("basis_ref", event.target.value)}
            maxLength={DECISION_BASIS_REF_MAX}
            disabled={pending}
          />
        </label>
      </div>

      {mode === "create" ? (
        <div className="space-y-1 rounded-md border border-line bg-surface p-2">
          <label
            htmlFor={`${idPrefix}-proposal`}
            className="block font-medium"
          >
            Предложение-источник (необязательно)
          </label>
          <select
            id={`${idPrefix}-proposal`}
            name="proposal_source"
            value={manualProposal ? MANUAL_PROPOSAL_OPTION : proposalSelect}
            onChange={(event) => {
              const next = event.target.value
              if (next === MANUAL_PROPOSAL_OPTION) {
                // Ручной ввод: прежний выбранный id сбрасывается, текст
                // формулировки и обоснования не подменяется.
                setManualProposal(true)
                update("proposal_id", "")
              } else {
                setManualProposal(false)
                update("proposal_id", next)
              }
            }}
            disabled={pending}
            aria-describedby={`${idPrefix}-proposal-note`}
            className={FIELD_CLASS}
          >
            <option value="">— не выбрано —</option>
            {activeProposals.map((proposal) => (
              <option key={proposal.id} value={proposal.id}>
                {proposalOptionLabel(proposal)}
              </option>
            ))}
            {rejectedProposals.map((proposal) => (
              <option key={proposal.id} value={proposal.id} disabled>
                {proposalOptionLabel(proposal)} (отклонено)
              </option>
            ))}
            <option value={MANUAL_PROPOSAL_OPTION}>
              Указать ID вручную…
            </option>
          </select>
          {proposalsQuery.isPending ? (
            <p role="status" className="text-muted-foreground">
              Загружаю предложения проекта…
            </p>
          ) : null}
          {proposalsQuery.isError ? (
            <p role="alert" className="text-status-attention-on">
              Не удалось загрузить предложения проекта — можно указать ID
              вручную.{" "}
              <button
                type="button"
                className="underline underline-offset-2 disabled:opacity-50"
                disabled={proposalsQuery.isFetching}
                onClick={() => {
                  void proposalsQuery.refetch()
                }}
              >
                Повторить
              </button>
            </p>
          ) : null}
          {showManualProposal ? (
            <div className="space-y-1">
              <label
                htmlFor={`${idPrefix}-proposal-id`}
                className="block font-medium"
              >
                ID предложения (UUID)
              </label>
              <Input
                id={`${idPrefix}-proposal-id`}
                name="proposal_id"
                value={values.proposal_id}
                onChange={(event) =>
                  update("proposal_id", event.target.value)
                }
                maxLength={PROPOSAL_ID_MAX}
                placeholder="например, 3f2c1a9e-…"
                autoComplete="off"
                spellCheck={false}
                disabled={pending}
                aria-describedby={`${idPrefix}-proposal-id-hint`}
              />
              <p
                id={`${idPrefix}-proposal-id-hint`}
                className="text-muted-foreground"
              >
                UUID предложения этого проекта. Чужое или несуществующее
                предложение сервер отклонит (404) — черновик не будет создан.
              </p>
            </div>
          ) : null}
          <p
            id={`${idPrefix}-proposal-note`}
            className="text-muted-foreground"
          >
            Необязательно: черновик сохранит след «из предложения». Список —
            фактические предложения проекта; формулировка и обоснование
            заполняются только вручную и выбором не подменяются.
          </p>
        </div>
      ) : (
        <p className="text-caption text-muted-foreground">
          Предложение-источник фиксируется только при создании черновика —
          правка черновика связь с предложением не меняет.
        </p>
      )}

      <div className="space-y-1">
        <label htmlFor={`${idPrefix}-rationale`} className="block font-medium">
          Обоснование (необязательно)
        </label>
        <Textarea
          id={`${idPrefix}-rationale`}
          name="rationale"
          value={values.rationale}
          onChange={(event) => update("rationale", event.target.value)}
          maxLength={DECISION_RATIONALE_MAX}
          rows={3}
          disabled={pending}
        />
        <p className="text-muted-foreground">
          До {DECISION_RATIONALE_MAX} символов.
        </p>
      </div>

      <div className="space-y-1">
        <label htmlFor={`${idPrefix}-reason`} className="block font-medium">
          {mode === "create"
            ? "Основание создания (необязательно)"
            : "Комментарий к изменению (необязательно)"}
        </label>
        <Textarea
          id={`${idPrefix}-reason`}
          name="reason"
          value={values.reason}
          onChange={(event) => update("reason", event.target.value)}
          maxLength={DECISION_REASON_MAX}
          rows={2}
          disabled={pending}
        />
        <p className="text-muted-foreground">
          До {DECISION_REASON_MAX} символов. Попадает в журнал решений.
        </p>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <Button type="submit" size="sm" disabled={pending}>
          {pending
            ? "Сохраняю…"
            : mode === "create"
              ? "Создать черновик"
              : "Сохранить черновик"}
        </Button>
        <Button
          type="button"
          size="sm"
          variant="outline"
          disabled={pending}
          onClick={onCancel}
        >
          Отмена
        </Button>
      </div>
    </form>
  )
}
