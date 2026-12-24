import { History } from "lucide-react"
import { useDecisionTransitions } from "@/hooks/useManagementDecision"
import { buildDecisionHistory } from "@/lib/managementActions"

/**
 * G-F04: история переходов ManagementDecision в карточке.
 *
 * Источник — `GET /api/management-decisions/{id}/transitions`
 * (`ManagementDecisionTransitionRead`): кто, когда, из какого статуса в
 * какой, основание и результат. Раздел показывается всегда, в том числе
 * для пустой истории и при ошибке загрузки.
 */
export function DecisionTransitionHistory({ decisionId }: { decisionId: string }) {
  const { data, isPending, isError, refetch, isFetching } =
    useDecisionTransitions(decisionId)
  const rows = buildDecisionHistory(data ?? [])

  return (
    <section
      aria-label="История переходов решения"
      className="space-y-1.5 rounded-md border border-line bg-surface-sunken px-3 py-2 text-caption text-foreground"
    >
      <h4 className="flex items-center gap-1.5 font-medium">
        <History aria-hidden="true" className="size-3.5" />
        История переходов
      </h4>

      {isPending ? (
        <p>Загрузка истории…</p>
      ) : isError ? (
        <div role="alert" className="flex flex-wrap items-center gap-2">
          <span>Не удалось загрузить историю переходов.</span>
          <button
            type="button"
            className="rounded-sm text-primary underline underline-offset-4 hover:no-underline focus-visible:outline-none focus-visible:shadow-ring disabled:opacity-50"
            disabled={isFetching}
            onClick={() => {
              void refetch()
            }}
          >
            {isFetching ? "Загружаю…" : "Повторить"}
          </button>
        </div>
      ) : rows.length === 0 ? (
        <p>История переходов пока пуста — переходов ещё не было.</p>
      ) : (
        <ol className="space-y-2">
          {rows.map((row) => (
            <li
              key={row.id}
              className="rounded-md border border-line bg-surface px-2.5 py-2"
            >
              <p className="font-medium">
                {row.fromLabel} → {row.toLabel}
              </p>
              <dl className="mt-1 grid grid-cols-[auto_1fr] gap-x-2 gap-y-0.5">
                <dt>Когда</dt>
                <dd>{row.when}</dd>
                <dt>Кто</dt>
                <dd className="break-all">{row.actor}</dd>
                <dt>Результат</dt>
                <dd className="break-words">{row.result}</dd>
                <dt>Основание</dt>
                <dd className="break-words">{row.reason}</dd>
                {row.proposalId ? (
                  <>
                    <dt>Источник</dt>
                    <dd className="break-all">
                      предложение {row.proposalId}
                    </dd>
                  </>
                ) : null}
              </dl>
            </li>
          ))}
        </ol>
      )}
    </section>
  )
}
