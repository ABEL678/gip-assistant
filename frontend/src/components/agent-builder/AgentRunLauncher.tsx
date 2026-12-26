import { useMemo, useRef, useState, type FormEvent } from "react"
import { useMutation, useQueryClient } from "@tanstack/react-query"
import type { RunSummary } from "@sod/agent-builder-editor"
import type { AgentBuilderGraphCard, AgentBuilderTemplate } from "@/api/agentBuilderApi"
import { agentBuilderApi } from "@/api/agentBuilderApi"
import {
  describeAgentServiceError,
  deterministicIdempotencyKey,
  normalizeRun,
  parseRunInput,
  type AgentServiceErrorView,
} from "@/lib/agentRuns"
import { templateOptionLabel } from "@/lib/agentTemplates"
import { Button } from "@/components/ui/button"
import { ErrorState } from "@/components/ErrorState"

/**
 * Форма запуска агента (волна 2.5, задача 6.1).
 *
 * Цель — сохранённый граф (id + текущая версия) или встроенный шаблон СОД.
 * Шаблон не запускается напрямую (контракт СОД: `POST runs` принимает
 * `{graph, version}` или `{graph_version}`): сначала `POST .../graphs`
 * создаёт из него граф компании, затем запускается версия этого графа.
 * Созданный из шаблона граф запоминается по ключу черновика — повтор не
 * создаёт второй граф.
 *
 * `Idempotency-Key` детерминирован по черновику (проект + цель + версия +
 * канонический JSON входа): повторная отправка того же черновика несёт тот же
 * ключ, а кнопка блокируется на время запроса (плюс синхронный ref-замок от
 * двойного клика в одном тике).
 */
export interface AgentRunLauncherProps {
  projectId: string
  graphs: AgentBuilderGraphCard[]
  templates: AgentBuilderTemplate[]
  targetsLoading: boolean
  canWrite: boolean
  userRole: string
  onStarted: (run: RunSummary) => void
}

interface TargetOption {
  value: string
  kind: "graph" | "template"
  label: string
  graphId?: number
  version?: number
  template?: AgentBuilderTemplate
}

interface LaunchVars {
  option: TargetOption
  input: Record<string, unknown>
  key: string
}

function buildOptions(
  graphs: AgentBuilderGraphCard[],
  templates: AgentBuilderTemplate[],
): TargetOption[] {
  const options: TargetOption[] = []
  for (const graph of graphs) {
    if (typeof graph.current_version !== "number" || graph.current_version < 1) continue
    const id = Number(graph.id)
    if (!Number.isInteger(id) || id < 1) continue
    options.push({
      value: `graph:${id}`,
      kind: "graph",
      graphId: id,
      version: graph.current_version,
      label: `Граф: ${graph.name} (v${graph.current_version})`,
    })
  }
  for (const template of templates) {
    options.push({
      value: `template:${template.id}`,
      kind: "template",
      template,
      label: templateOptionLabel(template),
    })
  }
  return options
}

export function AgentRunLauncher({
  projectId,
  graphs,
  templates,
  targetsLoading,
  canWrite,
  userRole,
  onStarted,
}: AgentRunLauncherProps) {
  const queryClient = useQueryClient()
  const options = useMemo(() => buildOptions(graphs, templates), [graphs, templates])
  const [target, setTarget] = useState("")
  const [inputText, setInputText] = useState("{}")
  const [inputError, setInputError] = useState<string | null>(null)
  const [launchError, setLaunchError] = useState<AgentServiceErrorView | null>(null)
  const inFlightRef = useRef(false)
  const createdGraphsRef = useRef(new Map<string, { graphId: number; version: number }>())

  const effectiveTarget =
    options.find((option) => option.value === target)?.value ?? options[0]?.value ?? ""
  const selectedOption = options.find((option) => option.value === effectiveTarget) ?? null
  const graphOptions = options.filter((option) => option.kind === "graph")
  const templateOptions = options.filter((option) => option.kind === "template")

  const mutation = useMutation({
    mutationFn: async ({ option, input, key }: LaunchVars) => {
      let graphId: number
      let version: number
      if (option.kind === "graph") {
        if (!option.graphId || !option.version) throw new Error("У графа нет сохранённой версии")
        graphId = option.graphId
        version = option.version
      } else {
        let created = createdGraphsRef.current.get(key)
        if (!created) {
          const template = option.template!
          const res = await agentBuilderApi.createGraph(projectId, {
            name: template.name,
            description: template.description ?? null,
            mode: template.mode ?? null,
            graph: template.graph_json,
          })
          const graphRaw = res.graph as { id?: unknown; current_version?: unknown } | undefined
          const createdId = graphRaw?.id
          const createdVersion =
            typeof res.version === "number"
              ? res.version
              : typeof graphRaw?.current_version === "number"
                ? graphRaw.current_version
                : 1
          if (createdId === undefined || createdId === null) {
            throw new Error("Сервер не вернул идентификатор созданного из шаблона графа")
          }
          const createdIdNumber = Number(createdId)
          if (!Number.isInteger(createdIdNumber) || createdIdNumber < 1) {
            throw new Error("Сервер вернул некорректный идентификатор созданного из шаблона графа")
          }
          created = { graphId: createdIdNumber, version: createdVersion }
          createdGraphsRef.current.set(key, created)
        }
        graphId = created.graphId
        version = created.version
      }
      const res = await agentBuilderApi.createRun(
        projectId,
        { graph: graphId, version, input },
        key,
      )
      return { run: normalizeRun(res.run), usedTemplate: option.kind === "template" }
    },
    onSuccess: ({ run, usedTemplate }) => {
      setLaunchError(null)
      if (usedTemplate) {
        void queryClient.invalidateQueries({ queryKey: ["agent-builder", "graphs", projectId] })
      }
      void queryClient.invalidateQueries({ queryKey: ["agent-builder", "runs", projectId] })
      onStarted(run)
    },
    onError: (error) => {
      setLaunchError(describeAgentServiceError(error, "Не удалось запустить агента"))
    },
  })

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!canWrite || inFlightRef.current || mutation.isPending) return
    if (!selectedOption) {
      setLaunchError({
        title: "Нет доступного графа или шаблона",
        hint: "Создайте граф в конструкторе или дождитесь загрузки списка.",
        canRetry: false,
        status: null,
      })
      return
    }
    const parsed = parseRunInput(inputText)
    if (!parsed.ok) {
      setInputError(parsed.message)
      return
    }
    setInputError(null)
    const key = deterministicIdempotencyKey({
      projectId,
      target: selectedOption.value,
      version: selectedOption.kind === "graph" ? selectedOption.version : 1,
      input: parsed.value,
    })
    inFlightRef.current = true
    mutation.mutate(
      { option: selectedOption, input: parsed.value, key },
      {
        onSettled: () => {
          inFlightRef.current = false
        },
      },
    )
  }

  const pending = mutation.isPending
  const disabled = !canWrite || pending || targetsLoading || !selectedOption

  return (
    <section
      className="space-y-3 rounded-lg border border-border bg-card p-4"
      aria-labelledby="agent-run-launcher-title"
      data-testid="agent-run-launcher"
    >
      <div className="space-y-1">
        <h2 id="agent-run-launcher-title" className="text-subhead">
          Запуск агента
        </h2>
        <p className="text-body text-muted-foreground">
          Граф или встроенный шаблон СОД, входные данные (JSON-объект). Повторная отправка
          того же черновика не создаёт второй запуск.
        </p>
      </div>

      {!canWrite ? (
        <p
          className="rounded-md border border-border bg-muted px-3 py-2 text-body text-muted-foreground"
          data-testid="agent-launcher-readonly"
        >
          Роль «{userRole}» — только просмотр: запуск агентов недоступен.
        </p>
      ) : null}

      <form className="space-y-3" onSubmit={handleSubmit} noValidate>
        <div className="space-y-1">
          <label className="block text-body font-medium" htmlFor="agent-run-target">
            Граф или шаблон
          </label>
          <select
            id="agent-run-target"
            data-testid="agent-run-target"
            className="h-9 w-full rounded-md border border-input bg-background px-3 text-body focus-visible:outline-none focus-visible:shadow-ring"
            value={effectiveTarget}
            disabled={!canWrite || pending || targetsLoading || options.length === 0}
            onChange={(event) => {
              setTarget(event.target.value)
              setLaunchError(null)
            }}
          >
            {options.length === 0 ? (
              <option value="">{targetsLoading ? "Загрузка…" : "Нет доступных графов и шаблонов"}</option>
            ) : null}
            {graphOptions.length > 0 ? (
              <optgroup label="Графы проекта">
                {graphOptions.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </optgroup>
            ) : null}
            {templateOptions.length > 0 ? (
              <optgroup label="Встроенные шаблоны СОД">
                {templateOptions.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </optgroup>
            ) : null}
          </select>
          {selectedOption?.kind === "template" ? (
            <p className="text-caption text-muted-foreground">
              Шаблон станет новым графом компании, после чего запустится его первая версия.
            </p>
          ) : null}
        </div>

        <div className="space-y-1">
          <label className="block text-body font-medium" htmlFor="agent-run-input">
            Входные данные (JSON)
          </label>
          <textarea
            id="agent-run-input"
            data-testid="agent-run-input"
            className="min-h-28 w-full rounded-md border border-input bg-background px-3 py-2 font-mono text-caption focus-visible:outline-none focus-visible:shadow-ring"
            value={inputText}
            spellCheck={false}
            disabled={!canWrite || pending}
            onChange={(event) => {
              setInputText(event.target.value)
              setInputError(null)
            }}
          />
          {inputError ? (
            <p className="text-caption text-destructive" role="alert" data-testid="agent-run-input-error">
              {inputError}
            </p>
          ) : null}
        </div>

        {launchError ? (
          <div data-testid="agent-run-error">
            <ErrorState
              message={launchError.title}
              hint={launchError.hint}
              detail={launchError.detail}
            />
          </div>
        ) : null}

        <Button
          type="submit"
          data-testid="agent-run-submit"
          disabled={disabled}
          title={!canWrite ? "Недостаточно прав для запуска" : undefined}
        >
          {pending ? "Запуск…" : "Запустить"}
        </Button>
      </form>
    </section>
  )
}
