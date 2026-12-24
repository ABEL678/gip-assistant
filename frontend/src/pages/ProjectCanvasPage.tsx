import { useMemo, useCallback, useState, useEffect, useRef } from "react"
import { useParams, Link } from "react-router-dom"
import { useQuery } from "@tanstack/react-query"
import {
  ReactFlow,
  Background,
  Controls,
  MiniMap,
  addEdge,
  type Connection,
  type Node,
  type Edge,
  useNodesState,
  useEdgesState,
  MarkerType,
} from "@xyflow/react"
import "@xyflow/react/dist/style.css"
import { ArrowLeft, Check, Map as MapIcon, Sparkles } from "lucide-react"
import { useCanvas } from "@/hooks/useCanvas"
import { useApproveProposal, useUpdateGoal, useDeleteGoal } from "@/hooks/useGoals"
import { useDeletePremise } from "@/hooks/usePremises"
import { projectsApi } from "@/api/projectsApi"
import { useAuth } from "@/auth/AuthContext"
import { PremiseNode } from "@/components/canvas/PremiseNode"
import { GoalNode } from "@/components/canvas/GoalNode"
import { ConfirmDialog } from "@/components/ConfirmDialog"
import { ProposalApprovalDialog } from "@/components/ProposalApprovalDialog"
import { ChartSkeleton } from "@/components/ChartSkeleton"
import { EmptyState } from "@/components/EmptyState"
import { RegistryError } from "@/components/RegistryError"
import { StatusBadge } from "@/components/StatusBadge"
import { EvidenceCitationCard } from "@/components/EvidenceCitationCard"
import { useToast } from "@/components/ToastHost"
import { Button, buttonVariants } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import { Alert, AlertDescription } from "@/components/ui/alert"
import type { GoalProposalApprove } from "@/api/goalApi"
import { API_ERROR_MESSAGES, toApiError } from "@/lib/apiError"
import {
  CANVAS_READ_ONLY_STRUCTURE_HINT,
  proposalScreenVisibility,
} from "@/lib/proposalPolicy"
import {
  formatActionFailure,
  proposalRuleLabel,
  type KeyValueLine,
} from "@/lib/managementActions"

const nodeTypes = {
  premise: PremiseNode,
  goal: GoalNode,
}

/** Линия связи — токен `border-strong` (Спека §4.8), не жёсткий цвет. */
const EDGE_STROKE = "var(--c-border-strong)"

/** G-F04: подтверждение утверждения предложения цели на канвасе. */
interface CanvasGoalApprovalTarget {
  payload: GoalProposalApprove
  label: string
  basis: KeyValueLine[]
}

/** Человеческий текст ошибки мутации, включая разбор 422 (ТЗ §7.6). */
function errorMessage(err: unknown): string {
  const apiErr = toApiError(err)
  if (apiErr.status === 422) {
    const details = apiErr.fields
      .map((issue) => issue.message)
      .filter((message) => Boolean(message))
    return details.length > 0
      ? `${API_ERROR_MESSAGES.validation}: ${details.join("; ")}`
      : API_ERROR_MESSAGES.validation
  }
  if (apiErr.detail) return apiErr.detail
  if (apiErr.status === 403) return API_ERROR_MESSAGES.forbidden
  if (apiErr.status === 404) return API_ERROR_MESSAGES.notFound
  return API_ERROR_MESSAGES.unknown
}

export function ProjectCanvasPage() {
  const { id: projectId } = useParams<{ id: string }>()
  const toast = useToast()
  const { user } = useAuth()
  // G-F08/P2-05: видимость действий — по матрице backend для канваса.
  // Запись структуры и утверждение предложений целей — роли записи;
  // OBSERVER и неизвестная роль видят канвас только для чтения.
  const gates = proposalScreenVisibility("canvas", user?.role)
  const allowWrite = gates.createEntity

  const { data, isPending, isError, error, refetch } = useCanvas(projectId!)
  const { data: project } = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => projectsApi.getById(projectId!),
    enabled: !!projectId,
  })
  const approveProposal = useApproveProposal(projectId!)
  const updateGoal = useUpdateGoal(projectId!)
  const deleteGoal = useDeleteGoal(projectId!)
  const deletePremise = useDeletePremise(projectId!)

  const [edgeToDelete, setEdgeToDelete] = useState<Edge | null>(null)
  const [goalToDelete, setGoalToDelete] = useState<string | null>(null)
  const [premiseToDelete, setPremiseToDelete] = useState<string | null>(null)
  const [approveTarget, setApproveTarget] =
    useState<CanvasGoalApprovalTarget | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)

  const handleDeletePremise = useCallback((premiseId: string) => {
    setPremiseToDelete(premiseId)
  }, [])

  const handleDeleteGoal = useCallback((goalId: string) => {
    setGoalToDelete(goalId)
  }, [])

  const initialNodes: Node[] = useMemo(() => {
    if (!data) return []
    const premiseNodes = data.premises.map((p, i) => ({
      id: `premise-${p.id}`,
      type: "premise",
      position: { x: 50, y: 100 + i * 120 },
      // OBSERVER: кнопка удаления не передаётся — узел только для чтения.
      data: {
        premise: p,
        onDelete: allowWrite ? handleDeletePremise : undefined,
      },
    }))
    const goalNodes = data.goals.map((g, i) => ({
      id: `goal-${g.id}`,
      type: "goal",
      position: { x: 500, y: 100 + i * 150 },
      data: { goal: g, onDelete: allowWrite ? handleDeleteGoal : undefined },
    }))
    return [...premiseNodes, ...goalNodes]
  }, [data, allowWrite, handleDeletePremise, handleDeleteGoal])

  const initialEdges: Edge[] = useMemo(() => {
    if (!data) return []
    return data.goals.flatMap((g) =>
      g.premise_ids.map((pid) => ({
        id: `edge-${g.id}-${pid}`,
        source: `premise-${pid}`,
        target: `goal-${g.id}`,
        type: "smoothstep",
        markerEnd: { type: MarkerType.ArrowClosed },
        style: { stroke: EDGE_STROKE },
      })),
    )
  }, [data])

  const [nodes, setNodes, onNodesChange] = useNodesState(initialNodes)
  const [edges, setEdges, onEdgesChange] = useEdgesState(initialEdges)

  const prevGoalIdsRef = useRef<string[] | null>(null)

  useEffect(() => {
    setNodes(initialNodes)

    if (!data) {
      setEdges(initialEdges)
      prevGoalIdsRef.current = null
      return
    }

    const currentGoalIds = data.goals.map((g) => g.id).sort()
    const prevIds = prevGoalIdsRef.current

    const structureChanged =
      !prevIds ||
      prevIds.length !== currentGoalIds.length ||
      !prevIds.every((id, i) => id === currentGoalIds[i])

    if (structureChanged) {
      prevGoalIdsRef.current = currentGoalIds
      setEdges(initialEdges)
    }
    // else: структура не изменилась — не сбрасывать edges (пользователь
    // добавил локально, updateGoal в фоне сохранит)
  }, [initialNodes, initialEdges, setNodes, setEdges, data])

  const confirmPremiseDelete = useCallback(async () => {
    if (!premiseToDelete || !allowWrite || deletePremise.isPending) return
    const premise = data?.premises.find((item) => item.id === premiseToDelete)
    try {
      await deletePremise.mutateAsync(premiseToDelete)
      toast.success("Вводная удалена", premise ? `«${premise.name}»` : undefined)
      setNodes((nds) => nds.filter((n) => n.id !== `premise-${premiseToDelete}`))
      setEdges((eds) =>
        eds.filter((e) => e.source !== `premise-${premiseToDelete}`),
      )
    } catch (err) {
      toast.error("Вводная не удалена", errorMessage(err))
    } finally {
      setPremiseToDelete(null)
    }
  }, [
    premiseToDelete,
    allowWrite,
    deletePremise,
    data,
    setNodes,
    setEdges,
    toast,
  ])

  const confirmGoalDelete = useCallback(async () => {
    if (!goalToDelete || !allowWrite || deleteGoal.isPending) return
    const goal = data?.goals.find((item) => item.id === goalToDelete)
    try {
      await deleteGoal.mutateAsync(goalToDelete)
      toast.success("Цель удалена", goal ? `«${goal.formulation}»` : undefined)
      setNodes((nds) => nds.filter((n) => n.id !== `goal-${goalToDelete}`))
      setEdges((eds) => eds.filter((e) => e.target !== `goal-${goalToDelete}`))
    } catch (err) {
      toast.error("Цель не удалена", errorMessage(err))
    } finally {
      setGoalToDelete(null)
    }
  }, [
    goalToDelete,
    allowWrite,
    deleteGoal,
    data,
    setNodes,
    setEdges,
    toast,
  ])

  const onEdgeClick = useCallback(
    (event: React.MouseEvent, edge: Edge) => {
      event.stopPropagation()
      if (!allowWrite) return
      setEdgeToDelete(edge)
    },
    [allowWrite],
  )

  const confirmEdgeDelete = useCallback(async () => {
    if (!edgeToDelete || !data || !allowWrite || updateGoal.isPending) return
    const premiseId = edgeToDelete.source.replace("premise-", "")
    const goalId = edgeToDelete.target.replace("goal-", "")
    const goal = data.goals.find((g) => g.id === goalId)
    if (!goal) {
      setEdgeToDelete(null)
      return
    }
    const premise = data.premises.find((p) => p.id === premiseId)
    const newPremiseIds = goal.premise_ids.filter((id) => id !== premiseId)
    try {
      await updateGoal.mutateAsync({
        goalId,
        payload: { premise_ids: newPremiseIds },
      })
      toast.success(
        "Связь удалена",
        premise
          ? `«${premise.name}» → «${goal.formulation}»`
          : `«${goal.formulation}»`,
      )
      setEdges((eds) => eds.filter((e) => e.id !== edgeToDelete.id))
    } catch (err) {
      toast.error("Связь не удалена", errorMessage(err))
    } finally {
      setEdgeToDelete(null)
    }
  }, [edgeToDelete, data, allowWrite, updateGoal, setEdges, toast])

  const onConnect = useCallback(
    async (connection: Connection) => {
      if (!allowWrite) return
      const premiseNodeId = connection.source
      const goalNodeId = connection.target
      if (
        !premiseNodeId?.startsWith("premise-") ||
        !goalNodeId?.startsWith("goal-")
      ) {
        return
      }
      const premiseId = premiseNodeId.replace("premise-", "")
      const goalId = goalNodeId.replace("goal-", "")
      const goal = data?.goals.find((g) => g.id === goalId)
      if (!goal) return
      const premise = data?.premises.find((p) => p.id === premiseId)
      const newPremiseIds = [...new Set([...goal.premise_ids, premiseId])]
      try {
        await updateGoal.mutateAsync({
          goalId,
          payload: { premise_ids: newPremiseIds },
        })
        toast.success(
          "Связь добавлена",
          premise
            ? `«${premise.name}» → «${goal.formulation}»`
            : `«${goal.formulation}»`,
        )
        setEdges((eds) =>
          addEdge(
            {
              ...connection,
              type: "smoothstep",
              markerEnd: { type: MarkerType.ArrowClosed },
              style: { stroke: EDGE_STROKE },
            },
            eds,
          ),
        )
      } catch (err) {
        toast.error("Связь не добавлена", errorMessage(err))
      }
    },
    [allowWrite, data, updateGoal, setEdges, toast],
  )

  // G-F04: клик только открывает ConfirmDialog; мутация — в confirmApprove.
  const openApprove = (proposalId: string) => {
    if (!gates.approveProposal || approveProposal.isPending) return
    const proposal = data?.proposals.find((p) => p.id === proposalId)
    if (!proposal) return
    const payload: GoalProposalApprove = {
      formulation: proposal.formulation,
      deadline: proposal.deadline ?? null,
      priority: proposal.priority ?? 3,
      premise_ids: proposal.premise_ids,
      // След «утверждено из предложения» (G-B06).
      proposal_id: proposal.id,
    }
    const premiseNames = new Map(
      (data?.premises ?? []).map((premise) => [premise.id, premise.name]),
    )
    const basis: KeyValueLine[] = [
      { label: "Правило", value: proposalRuleLabel("goal", proposal.rule) },
      { label: "Формулировка", value: payload.formulation },
      { label: "Срок", value: payload.deadline || "не указан" },
      {
        label: "Приоритет",
        value:
          payload.priority !== null && payload.priority !== undefined
            ? String(payload.priority)
            : "не указан",
      },
      {
        label: "Вводные",
        value:
          payload.premise_ids.length > 0
            ? payload.premise_ids
                .map(
                  (pid) => premiseNames.get(pid) ?? "Вводная (нет в списке)",
                )
                .join(", ")
            : "нет данных",
      },
    ]
    setActionError(null)
    setApproveTarget({ payload, label: payload.formulation, basis })
  }

  const confirmApprove = async () => {
    const target = approveTarget
    if (!target || !gates.approveProposal || approveProposal.isPending) return
    setActionError(null)
    try {
      await approveProposal.mutateAsync(target.payload)
      toast.success(
        "Цель утверждена",
        `«${target.label}» добавлена в реестр`,
      )
      setApproveTarget(null)
      // Обновляем канвас — новая цель должна появиться со связями
      await refetch()
    } catch (err) {
      const apiErr = toApiError(err)
      const failure = formatActionFailure(
        apiErr.status,
        apiErr.detail,
        "Предложение не утверждено — повторите попытку",
      )
      setApproveTarget(null)
      setActionError(failure.message)
      toast.error("Предложение не утверждено", failure.message)
      // 409 — предложение уже отклонено или основание отпало: канвас устарел.
      void refetch()
    }
  }

  const goalDeleteTarget = goalToDelete
    ? data?.goals.find((g) => g.id === goalToDelete)
    : undefined
  const premiseDeleteTarget = premiseToDelete
    ? data?.premises.find((p) => p.id === premiseToDelete)
    : undefined
  const edgeToDeleteGoalId = edgeToDelete
    ? edgeToDelete.target.replace("goal-", "")
    : null
  const edgeDeletePremise = edgeToDelete
    ? data?.premises.find((p) => `premise-${p.id}` === edgeToDelete.source)
    : undefined
  const edgeDeleteGoal = edgeToDelete
    ? data?.goals.find((g) => `goal-${g.id}` === edgeToDelete.target)
    : undefined

  const premisesCount = data?.premises.length ?? 0
  const goalsCount = data?.goals.length ?? 0
  const hasStructure = premisesCount > 0 || goalsCount > 0
  // Отклонённые предложения (G-B06) сервер возвращает со status="rejected":
  // на канвасе показываем только активные.
  const activeProposals = (data?.proposals ?? []).filter(
    (proposal) => proposal.status !== "rejected",
  )
  const proposalsCount = activeProposals.length

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <Link
          to={`/projects/${projectId}`}
          aria-label="Назад к проекту"
          className={buttonVariants({ variant: "ghost", size: "icon" })}
        >
          <ArrowLeft aria-hidden="true" />
        </Link>
        <div className="min-w-0">
          <h1 className="text-display">
            Канвас{project ? ` — ${project.name}` : ""}
          </h1>
          <p className="text-body text-muted-foreground">
            Структура проекта: вводные → цели и предложения системы.
          </p>
        </div>
      </div>

      {isPending ? (
        <ChartSkeleton />
      ) : isError ? (
        <RegistryError
          error={error}
          fallbackTitle="Не удалось загрузить канвас"
          onRetry={() => {
            void refetch()
          }}
        />
      ) : (
        <div className="flex flex-col overflow-hidden rounded-xl border border-line bg-surface lg:h-[calc(100vh-16rem)] lg:min-h-[480px] lg:flex-row">
          <aside
            aria-label="Предложенные цели"
            className="w-full shrink-0 overflow-y-auto border-b border-line bg-surface-sunken p-4 lg:w-[320px] lg:border-b-0 lg:border-r"
          >
            <h2 className="mb-4 text-heading">Предложенные цели</h2>

            {!allowWrite ? (
              <p className="mb-4 rounded-md border border-line bg-surface px-3 py-2 text-caption text-muted-foreground">
                У вашей роли только чтение: утверждение предложений, изменение
                связей и удаление недоступны.
              </p>
            ) : null}
            {actionError ? (
              <Alert variant="destructive" className="mb-3">
                <AlertDescription>{actionError}</AlertDescription>
              </Alert>
            ) : null}

            {proposalsCount === 0 ? (
              <p className="text-body text-muted-foreground">Нет предложений</p>
            ) : (
              <div className="space-y-2">
                {activeProposals.map((p) => (
                  <div
                    key={p.id}
                    className="relative rounded-lg border border-line bg-surface p-3"
                  >
                    <div className="mb-1 flex flex-wrap items-center gap-1.5">
                      <StatusBadge
                        tone="review"
                        icon={<Sparkles />}
                        label="Предложено системой"
                      />
                      {p.confidence < 1 && (
                        <Badge variant="outline">LLM TODO</Badge>
                      )}
                    </div>
                    <div className="mb-1 text-caption font-semibold text-muted-foreground">
                      {p.rule}
                    </div>
                    <div className="text-body font-medium">
                      {p.formulation}
                    </div>
                    {p.deadline && (
                      <div className="mt-1 text-caption text-muted-foreground">
                        до {p.deadline}
                      </div>
                    )}
                    {/* G-F10: то же доказательство, что и в списке предложений
                        целей, — видно до утверждения на канвасе. */}
                    <EvidenceCitationCard source={p} className="mt-2" />
                    {gates.approveProposal ? (
                      <div className="mt-2 flex gap-2">
                        <Button
                          size="sm"
                          disabled={approveProposal.isPending}
                          onClick={() => {
                            openApprove(p.id)
                          }}
                        >
                          <Check aria-hidden="true" />
                          {approveProposal.isPending
                            ? "Утверждаю…"
                            : "Утвердить"}
                        </Button>
                      </div>
                    ) : null}
                  </div>
                ))}
              </div>
            )}
          </aside>

          <div className="h-[420px] w-full lg:h-auto lg:min-h-0 lg:flex-1">
            {!hasStructure ? (
              <div className="flex h-full items-center justify-center p-6">
                <EmptyState
                  className="w-full max-w-lg"
                  icon={<MapIcon />}
                  title="Структура пуста"
                  hint={
                    proposalsCount > 0
                      ? "Предложенные цели ждут утверждения в панели предложений — после утверждения они появятся на карте."
                      : allowWrite
                        ? "Создайте первую цель на экране целей — канвас покажет её связи с вводными."
                        : CANVAS_READ_ONLY_STRUCTURE_HINT
                  }
                  action={
                    <Link
                      to={`/projects/${projectId}/goals`}
                      className={buttonVariants({ variant: "outline", size: "sm" })}
                    >
                      К целям проекта
                    </Link>
                  }
                />
              </div>
            ) : (
              <section
                aria-label={`Карта связей проекта: ${goalsCount} целей, ${premisesCount} вводных`}
                className="h-full"
              >
                <ReactFlow
                  nodes={nodes}
                  edges={edges}
                  onNodesChange={onNodesChange}
                  onEdgesChange={onEdgesChange}
                  onConnect={allowWrite ? onConnect : undefined}
                  onEdgeClick={allowWrite ? onEdgeClick : undefined}
                  nodesDraggable={allowWrite}
                  nodesConnectable={allowWrite}
                  // OBSERVER: клавиатурное удаление (по умолчанию Backspace)
                  // локально меняло бы граф без права записи.
                  deleteKeyCode={allowWrite ? undefined : null}
                  nodeTypes={nodeTypes}
                  fitView
                >
                  <Background />
                  <Controls />
                  <MiniMap />
                </ReactFlow>
              </section>
            )}
          </div>
        </div>
      )}

      <ConfirmDialog
        open={!!edgeToDelete}
        title={
          edgeDeletePremise && edgeDeleteGoal
            ? `Удалить связь „${edgeDeletePremise.name}“ → „${edgeDeleteGoal.formulation}“?`
            : "Удалить связь?"
        }
        description="Связь между вводной и целью будет удалена."
        pending={
          updateGoal.isPending &&
          updateGoal.variables?.goalId === edgeToDeleteGoalId
        }
        onConfirm={() => {
          void confirmEdgeDelete()
        }}
        onCancel={() => {
          if (!updateGoal.isPending) setEdgeToDelete(null)
        }}
      />

      <ConfirmDialog
        open={!!goalToDelete}
        title={
          goalDeleteTarget
            ? `Удалить цель „${goalDeleteTarget.formulation}“?`
            : "Удалить цель?"
        }
        description="Цель будет удалена. Связи с вводными — тоже."
        pending={deleteGoal.isPending}
        onConfirm={() => {
          void confirmGoalDelete()
        }}
        onCancel={() => {
          if (!deleteGoal.isPending) setGoalToDelete(null)
        }}
      />

      <ConfirmDialog
        open={!!premiseToDelete}
        title={
          premiseDeleteTarget
            ? `Удалить вводную „${premiseDeleteTarget.name}“?`
            : "Удалить вводную?"
        }
        description="Вводная будет удалена. Связи с целями — тоже."
        pending={deletePremise.isPending}
        onConfirm={() => {
          void confirmPremiseDelete()
        }}
        onCancel={() => {
          if (!deletePremise.isPending) setPremiseToDelete(null)
        }}
      />

      <ProposalApprovalDialog
        kind="goal"
        label={approveTarget?.label ?? ""}
        basis={approveTarget?.basis}
        open={approveTarget !== null}
        pending={approveProposal.isPending}
        onConfirm={() => {
          void confirmApprove()
        }}
        onCancel={() => {
          if (!approveProposal.isPending) setApproveTarget(null)
        }}
      />
    </div>
  )
}
