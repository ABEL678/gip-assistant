import { useState } from "react"
import { Link, useParams, useSearchParams } from "react-router-dom"
import { useQuery } from "@tanstack/react-query"
import { ArrowLeft, Gavel, Plus } from "lucide-react"
import { projectsApi } from "@/api/projectsApi"
import {
  MANAGEMENT_DECISION_STATUS_LABELS,
  MANAGEMENT_DECISION_STATUS_ORDER,
} from "@/api/spineDictionary"
import { useAuth } from "@/auth/AuthContext"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { Button, buttonVariants } from "@/components/ui/button"
import { CardSkeleton } from "@/components/CardSkeleton"
import { DecisionDraftForm } from "@/components/DecisionDraftForm"
import { DecisionStatusBadge } from "@/components/ManagementDecisionStatusBadge"
import { EmptyState } from "@/components/EmptyState"
import { RegistryError } from "@/components/RegistryError"
import {
  useCreateDecisionDraft,
  useProjectDecisions,
} from "@/hooks/useManagementDecision"
import { useReleaseStages } from "@/hooks/useReleaseStage"
import { toApiError } from "@/lib/apiError"
import {
  EMPTY_DECISION_DRAFT_INPUT,
  buildDecisionDraftCreate,
  formatDecisionDraftFailure,
  type DecisionDraftInput,
} from "@/lib/gipDecisionForms"
import {
  MANAGEMENT_DECISION_BASIS_LABELS,
  canEditDecisionDraft,
  type ActionFailure,
} from "@/lib/managementActions"
import {
  buildProjectDecisionFilters,
  decisionCardPath,
  hasActiveDecisionFilters,
} from "@/lib/managementDecisionsList"

const FIELD_CLASS =
  "h-ctl-sm rounded-md border border-input bg-background px-2 text-foreground focus-visible:outline-none focus-visible:shadow-ring disabled:opacity-50"

/**
 * G-B08: отдельный экран проектного списка управленческих решений
 * (`ManagementDecision`) — `/projects/:id/management-decisions`.
 *
 * Не заменяет `DecisionLinkPage` (связи между core Decision) и `DecisionsPage`
 * (реестр core Decision): читает `GET /projects/{id}/management-decisions` с
 * серверными фильтрами `status` / `release_stage_id`, показывает пять
 * статусов, пустые/загрузочные/ошибочные состояния. Переход к карточке ведёт
 * на этап с `?decision=<id>` (история, ConfirmDialog, план — там же).
 * Черновик создаётся здесь же ролями записи (`canEditDecisionDraft`), этап
 * выбирается из `GET /release-stages?project_id=`; предложение-источник —
 * из `GET /projects/{id}/decisions/proposals` (внутри формы).
 */
export function ManagementDecisionsPage() {
  const { id: projectIdParam } = useParams<{ id: string }>()
  const projectId = projectIdParam ?? ""
  const { user } = useAuth()
  const canEditDraft = canEditDecisionDraft(user?.role)

  const [searchParams, setSearchParams] = useSearchParams()
  const filters = buildProjectDecisionFilters(
    searchParams.get("status"),
    searchParams.get("stage"),
  )
  const statusFilter = filters.status ?? ""
  const stageFilter = filters.release_stage_id ?? ""

  const [creating, setCreating] = useState(false)
  const [selectedStageId, setSelectedStageId] = useState("")
  const [actionError, setActionError] = useState<ActionFailure | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const { data: project } = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => projectsApi.getById(projectId),
    enabled: !!projectId,
  })
  const {
    data: stages,
    isPending: stagesPending,
    isError: stagesError,
    isFetching: stagesFetching,
    refetch: refetchStages,
  } = useReleaseStages(projectId)
  const {
    data: decisions,
    isPending,
    isError,
    error,
    isFetching,
    refetch,
  } = useProjectDecisions(projectId, filters)
  // Выбранный этап для черновика: явный выбор пользователя или первый этап
  // проекта (как только список загрузился). Производное значение — без эффекта.
  const stageId =
    selectedStageId &&
    (stages ?? []).some((stage) => stage.id === selectedStageId)
      ? selectedStageId
      : (stages?.[0]?.id ?? "")
  const createDraft = useCreateDecisionDraft(projectId, stageId)

  const rows = decisions ?? []
  const count = rows.length
  const stageNames = new Map(
    (stages ?? []).map((stage) => [stage.id, stage.name]),
  )
  const filtersActive = hasActiveDecisionFilters(filters)

  const setFilter = (key: "status" | "stage", value: string) => {
    const next = new URLSearchParams(searchParams)
    if (value) next.set(key, value)
    else next.delete(key)
    setSearchParams(next, { replace: true })
  }

  const resetFilters = () => {
    const next = new URLSearchParams(searchParams)
    next.delete("status")
    next.delete("stage")
    setSearchParams(next, { replace: true })
  }

  const openCreate = () => {
    if (!canEditDraft || createDraft.isPending) return
    setActionError(null)
    setNotice(null)
    if (stagesError) {
      setActionError({
        message:
          "Не удалось загрузить релиз-этапы проекта — повторите попытку и выберите этап для черновика.",
        conflict: false,
      })
      setCreating(true)
      return
    }
    if (!stagesPending && stages && stages.length === 0) {
      setActionError({
        message:
          "В проекте нет релиз-этапов — сначала создайте этап, затем вернитесь к черновику решения.",
        conflict: false,
      })
      return
    }
    setCreating(true)
  }

  const handleCreate = async (values: DecisionDraftInput): Promise<boolean> => {
    if (!canEditDraft || createDraft.isPending) return false
    setActionError(null)
    setNotice(null)
    const built = buildDecisionDraftCreate(stageId, values)
    if (!built.ok) {
      setActionError({ message: built.error, conflict: false })
      return false
    }
    const proposalSelected = Boolean(built.payload.proposal_id)
    try {
      await createDraft.mutateAsync(built.payload)
      setCreating(false)
      setNotice("Черновик решения создан")
      return true
    } catch (err) {
      const apiErr = toApiError(err)
      setActionError(
        formatDecisionDraftFailure(
          apiErr.status,
          apiErr.detail,
          "Не удалось создать черновик решения",
          proposalSelected,
        ),
      )
      return false
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <Link
            to={`/projects/${projectId}`}
            aria-label="Назад к проекту"
            className={buttonVariants({ variant: "ghost", size: "icon" })}
          >
            <ArrowLeft aria-hidden="true" />
          </Link>
          <div className="flex flex-wrap items-baseline gap-2">
            <h1 className="text-display">
              Управленческие решения
              {project ? ` — ${project.name}` : ""}
            </h1>
            {!isPending && !isError ? (
              <span
                className="text-body tabular-nums text-muted-foreground"
                aria-label={`Всего решений: ${count}`}
              >
                {count}
              </span>
            ) : null}
          </div>
        </div>
        {canEditDraft ? (
          <Button
            onClick={openCreate}
            disabled={createDraft.isPending || stagesPending}
          >
            <Plus aria-hidden="true" />
            {createDraft.isPending
              ? "Создаю черновик…"
              : "Создать черновик решения"}
          </Button>
        ) : (
          <p className="text-caption text-muted-foreground">
            Экран доступен для чтения: создание черновика — только ролям записи.
          </p>
        )}
      </div>

      <p className="text-body text-muted-foreground">
        Решения проекта по всем релиз-этапам: предложено → утверждено →
        передано → реализовано → проверено. Откройте карточку, чтобы увидеть
        историю переходов, подтвердить действие или работать с планом
        реализации.
      </p>

      {actionError ? (
        <Alert variant="destructive">
          <AlertDescription>{actionError.message}</AlertDescription>
        </Alert>
      ) : null}
      {notice ? (
        <Alert>
          <AlertDescription>{notice}</AlertDescription>
        </Alert>
      ) : null}

      {creating && canEditDraft ? (
        <section
          aria-label="Создание черновика решения"
          className="space-y-3 rounded-lg border border-line bg-surface p-4"
        >
          <div className="space-y-1">
            <label
              htmlFor="management-decisions-create-stage"
              className="block text-caption font-medium text-foreground"
            >
              Релиз-этап черновика
            </label>
            {stagesError ? (
              <p role="alert" className="text-caption text-status-attention-on">
                Не удалось загрузить релиз-этапы проекта.{" "}
                <button
                  type="button"
                  className="underline underline-offset-2 disabled:opacity-50"
                  disabled={stagesFetching}
                  onClick={() => {
                    void refetchStages()
                  }}
                >
                  Повторить
                </button>
              </p>
            ) : (
              <select
                id="management-decisions-create-stage"
                name="release_stage_id"
                value={stageId}
                onChange={(event) => setSelectedStageId(event.target.value)}
                required
                disabled={createDraft.isPending || stagesPending}
                className={FIELD_CLASS}
              >
                {(stages ?? []).length === 0 ? (
                  <option value="">
                    {stagesPending
                      ? "Загружаю этапы…"
                      : "В проекте нет релиз-этапов"}
                  </option>
                ) : null}
                {(stages ?? []).map((stage) => (
                  <option key={stage.id} value={stage.id}>
                    {stage.name}
                  </option>
                ))}
              </select>
            )}
            <p className="text-caption text-muted-foreground">
              Черновик всегда создаётся в статусе «Предложено» и привязывается к
              выбранному этапу.
            </p>
          </div>
          <DecisionDraftForm
            key="management-decisions-create-draft"
            projectId={projectId}
            mode="create"
            initial={EMPTY_DECISION_DRAFT_INPUT}
            pending={createDraft.isPending}
            onSubmit={handleCreate}
            onCancel={() => {
              if (createDraft.isPending) return
              setCreating(false)
            }}
          />
        </section>
      ) : null}

      <section
        aria-label="Фильтры решений"
        className="flex flex-wrap items-end gap-3 rounded-lg border border-line bg-surface p-3"
      >
        <label className="flex flex-col gap-1 text-caption text-foreground">
          <span className="font-medium">Статус</span>
          <select
            name="status_filter"
            value={statusFilter}
            onChange={(event) => setFilter("status", event.target.value)}
            className={FIELD_CLASS}
          >
            <option value="">Все статусы</option>
            {MANAGEMENT_DECISION_STATUS_ORDER.map((status) => (
              <option key={status} value={status}>
                {MANAGEMENT_DECISION_STATUS_LABELS[status] ?? status}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-caption text-foreground">
          <span className="font-medium">Релиз-этап</span>
          <select
            name="stage_filter"
            value={stageFilter}
            onChange={(event) => setFilter("stage", event.target.value)}
            className={FIELD_CLASS}
          >
            <option value="">Все этапы</option>
            {(stages ?? []).map((stage) => (
              <option key={stage.id} value={stage.id}>
                {stage.name}
              </option>
            ))}
          </select>
        </label>
        {filtersActive ? (
          <Button type="button" variant="outline" size="sm" onClick={resetFilters}>
            Сбросить фильтры
          </Button>
        ) : null}
        {isFetching && !isPending ? (
          <span
            role="status"
            className="text-caption text-muted-foreground"
          >
            Обновляю список…
          </span>
        ) : null}
      </section>

      <section aria-label="Список управленческих решений" aria-busy={isFetching}>
        {isPending ? (
          <CardSkeleton count={6} />
        ) : isError ? (
          <RegistryError
            error={error}
            fallbackTitle="Не удалось загрузить управленческие решения проекта"
            onRetry={() => {
              void refetch()
            }}
          />
        ) : count === 0 ? (
          <EmptyState
            icon={<Gavel />}
            title={filtersActive ? "Решений не найдено" : "Решений пока нет"}
            hint={
              filtersActive
                ? "По выбранным фильтрам управленческих решений нет — измените фильтр или сбросьте его."
                : "Управленческие решения проекта появятся здесь после создания черновика. Черновик всегда начинается со статуса «Предложено»."
            }
            action={
              filtersActive ? (
                <Button variant="outline" onClick={resetFilters}>
                  Сбросить фильтры
                </Button>
              ) : canEditDraft ? (
                <Button onClick={openCreate}>
                  <Plus aria-hidden="true" />
                  Создать черновик решения
                </Button>
              ) : undefined
            }
          />
        ) : (
          <ul className="space-y-3">
            {rows.map((decision) => (
              <li key={decision.id}>
                <article className="space-y-1 rounded-lg border border-line bg-card p-4">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0 flex-1 space-y-1">
                      <h2 className="break-words text-heading">
                        {decision.formulation}
                      </h2>
                      {decision.rationale ? (
                        <p className="break-words text-body text-muted-foreground">
                          {decision.rationale}
                        </p>
                      ) : null}
                      <p className="text-caption text-muted-foreground">
                        Этап:{" "}
                        {stageNames.get(decision.release_stage_id) ??
                          decision.release_stage_id}
                        ; основание:{" "}
                        {MANAGEMENT_DECISION_BASIS_LABELS[decision.basis] ??
                          decision.basis}
                        {decision.basis_ref
                          ? `; ссылка: ${decision.basis_ref}`
                          : ""}
                      </p>
                    </div>
                    <DecisionStatusBadge status={decision.status} />
                  </div>
                  <div className="flex flex-wrap items-center gap-2 pt-1">
                    <Link
                      to={decisionCardPath(projectId, decision)}
                      className={buttonVariants({
                        variant: "outline",
                        size: "sm",
                      })}
                    >
                      Открыть карточку
                    </Link>
                    {canEditDraft && decision.status === "proposed" ? (
                      <Link
                        to={decisionCardPath(projectId, decision)}
                        className={buttonVariants({
                          variant: "ghost",
                          size: "sm",
                        })}
                      >
                        Редактировать черновик
                      </Link>
                    ) : null}
                  </div>
                </article>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  )
}
