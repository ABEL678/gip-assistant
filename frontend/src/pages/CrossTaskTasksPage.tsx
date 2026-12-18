import { useMemo, useState, type ReactNode } from "react"
import { useParams, Link } from "react-router-dom"
import {
  ArrowLeft,
  ChevronDown,
  ChevronRight,
  CircleCheck,
  CircleDashed,
  CircleX,
  Eye,
  ListTodo,
  LoaderCircle,
  TriangleAlert,
} from "lucide-react"
import { buttonVariants } from "@/components/ui/button"
import { StatusBadge } from "@/components/StatusBadge"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { CardSkeleton } from "@/components/CardSkeleton"
import { ConfirmDialog } from "@/components/ConfirmDialog"
import { EmptyState } from "@/components/EmptyState"
import { RegistryError } from "@/components/RegistryError"
import { useToast } from "@/components/ToastHost"
import { useCrossTaskTasks, useMatrix } from "@/hooks/useMatrix"
import { useUpdateTask } from "@/hooks/useTasks"
import {
  TASK_STATUS_LABELS,
  type TaskStatus,
} from "@/api/tasksApi"
import { useAuth } from "@/auth/AuthContext"
import { canWrite } from "@/lib/permissions"
import { TASK_STATUS_TONE } from "@/lib/statusTones"
import { API_ERROR_MESSAGES, toApiError } from "@/lib/apiError"
import type { CrossTaskTask } from "@/api/matrixApi"

const ALL_STATUSES: TaskStatus[] = [
  "NOT_STARTED",
  "IN_PROGRESS",
  "REVIEW",
  "REWORK",
  "DONE",
  "CANCELLED",
]

/** Иконка статуса задаёт смысл помимо цвета (ТЗ §8.1.2, Спека §4.5). */
const STATUS_ICONS: Record<TaskStatus, ReactNode> = {
  NOT_STARTED: <CircleDashed />,
  IN_PROGRESS: <LoaderCircle />,
  REVIEW: <Eye />,
  REWORK: <TriangleAlert />,
  DONE: <CircleCheck />,
  CANCELLED: <CircleX />,
}

interface TaskGroup {
  key: string
  label: string
  /** Тон статусного текста группы — токены §2.3, без жёстких палитр. */
  toneClass: string
  tasks: CrossTaskTask[]
  defaultOpen: boolean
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

export function CrossTaskTasksPage() {
  const { id: projectId, crossTaskId } = useParams<{
    id: string
    crossTaskId: string
  }>()
  const toast = useToast()
  const { user } = useAuth()
  // OBSERVER не меняет статусы задач (ТЗ §5.4, §6.4, §8.6).
  const allowWrite = canWrite(user?.role)

  const { data: crossTasks } = useMatrix(projectId!)
  const {
    data: tasks,
    isLoading,
    isError,
    error,
    refetch,
  } = useCrossTaskTasks(crossTaskId || null)
  const updateMutation = useUpdateTask(projectId!)

  const crossTask = crossTasks?.find((ct) => ct.id === crossTaskId)

  const [collapsed, setCollapsed] = useState<Record<string, boolean>>({})
  // Закрытие задачи (Готово/Отменено) — через ConfirmDialog с именем задачи.
  const [closingTask, setClosingTask] = useState<{
    task: CrossTaskTask
    status: TaskStatus
  } | null>(null)

  const groups: TaskGroup[] = useMemo(() => {
    if (!tasks) return []

    const overdue = tasks.filter(
      (t) => t.overdue_days > 0 && t.status !== "DONE" && t.status !== "CANCELLED",
    )
    const soon = tasks.filter(
      (t) =>
        t.days_until_deadline !== null &&
        t.days_until_deadline >= 0 &&
        t.days_until_deadline <= 7 &&
        t.status !== "DONE" &&
        t.status !== "CANCELLED",
    )
    const inProgress = tasks.filter(
      (t) =>
        t.status === "IN_PROGRESS" &&
        t.overdue_days === 0 &&
        !soon.includes(t),
    )
    const notStarted = tasks.filter(
      (t) =>
        t.status === "NOT_STARTED" &&
        t.overdue_days === 0 &&
        !soon.includes(t),
    )
    const done = tasks.filter(
      (t) => t.status === "DONE" || t.status === "CANCELLED",
    )

    return [
      {
        key: "overdue",
        label: "Просрочено",
        toneClass: "text-status-attention-on",
        tasks: overdue.sort((a, b) => b.overdue_days - a.overdue_days),
        defaultOpen: true,
      },
      {
        key: "soon",
        label: "Скоро дедлайн (≤7 дней)",
        toneClass: "text-status-review-on",
        tasks: soon.sort(
          (a, b) => (a.days_until_deadline ?? 0) - (b.days_until_deadline ?? 0),
        ),
        defaultOpen: true,
      },
      {
        key: "inProgress",
        label: "В работе",
        toneClass: "text-status-progress-on",
        tasks: inProgress,
        defaultOpen: false,
      },
      {
        key: "notStarted",
        label: "Не начато",
        toneClass: "text-muted-foreground",
        tasks: notStarted,
        defaultOpen: false,
      },
      {
        key: "done",
        label: "Готово / Отменено",
        toneClass: "text-status-done-on",
        tasks: done,
        defaultOpen: false,
      },
    ].filter((g) => g.tasks.length > 0)
  }, [tasks])

  const applyStatusChange = async (task: CrossTaskTask, status: TaskStatus) => {
    try {
      await updateMutation.mutateAsync({
        taskId: task.id,
        payload: { status },
      })
      toast.success(
        "Статус задачи изменён",
        `«${task.title}» → «${TASK_STATUS_LABELS[status]}»`,
      )
    } catch (err) {
      toast.error("Статус не изменён", errorMessage(err))
    }
  }

  const handleStatusChange = (task: CrossTaskTask, status: TaskStatus) => {
    if (status === "DONE" || status === "CANCELLED") {
      setClosingTask({ task, status })
      return
    }
    void applyStatusChange(task, status)
  }

  const confirmClose = async () => {
    const target = closingTask
    if (!target) return
    await applyStatusChange(target.task, target.status)
    setClosingTask(null)
  }

  const total = tasks?.length ?? 0
  const totalOverdue =
    tasks?.filter((t) => t.overdue_days > 0 && t.status !== "DONE").length || 0

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <Link
            to={`/projects/${projectId}/matrix`}
            aria-label="Назад к матрице"
            className={buttonVariants({ variant: "ghost", size: "icon" })}
          >
            <ArrowLeft aria-hidden="true" />
          </Link>
          <div>
            <h1 className="text-display">
              {crossTask
                ? `${crossTask.from_section_code} → ${crossTask.to_section_code}`
                : "Задачи пары"}
            </h1>
            {!isLoading && !isError ? (
              <p className="text-body tabular-nums text-muted-foreground">
                {total} задач · {totalOverdue} просрочено
              </p>
            ) : null}
          </div>
        </div>
      </div>

      {isLoading ? (
        <CardSkeleton count={3} />
      ) : isError ? (
        <RegistryError
          error={error}
          fallbackTitle="Не удалось загрузить задачи пары"
          onRetry={() => {
            void refetch()
          }}
        />
      ) : groups.length === 0 ? (
        <EmptyState
          icon={<ListTodo />}
          title="У этой пары нет задач"
          hint="Задачи появятся здесь, когда их импортируют или создадут в проекте с разделами «от кого» и «кому»."
          action={
            <Link
              to={`/projects/${projectId}/matrix`}
              className={buttonVariants({ variant: "outline" })}
            >
              К матрице
            </Link>
          }
        />
      ) : (
        <div className="space-y-6">
          {groups.map((group) => {
            const isOpen = !collapsed[group.key]
            const panelId = `task-group-${group.key}`
            return (
              <Card key={group.key}>
                <CardHeader>
                  <h2 className="text-subhead">
                    <button
                      type="button"
                      onClick={() =>
                        setCollapsed((prev) => ({
                          ...prev,
                          [group.key]: !prev[group.key],
                        }))
                      }
                      aria-expanded={isOpen}
                      aria-controls={panelId}
                      className="flex w-full cursor-pointer items-center gap-2 rounded-sm text-left focus-visible:outline-none focus-visible:shadow-ring"
                    >
                      {isOpen ? (
                        <ChevronDown aria-hidden="true" className="size-4" />
                      ) : (
                        <ChevronRight aria-hidden="true" className="size-4" />
                      )}
                      <span className={group.toneClass}>
                        {group.label} ({group.tasks.length})
                      </span>
                    </button>
                  </h2>
                </CardHeader>
                {isOpen && (
                  <CardContent id={panelId} className="p-0">
                    <div className="divide-y">
                      {group.tasks.map((task) => (
                        <TaskRow
                          key={task.id}
                          task={task}
                          canWrite={allowWrite}
                          pending={updateMutation.isPending}
                          onChangeStatus={(status) =>
                            handleStatusChange(task, status)
                          }
                        />
                      ))}
                    </div>
                  </CardContent>
                )}
              </Card>
            )
          })}
        </div>
      )}

      <ConfirmDialog
        open={closingTask !== null}
        title={
          closingTask
            ? `${
                closingTask.status === "DONE"
                  ? "Закрыть задачу"
                  : "Отменить задачу"
              } „${closingTask.task.title}“?`
            : "Закрыть задачу?"
        }
        description={
          closingTask?.status === "DONE"
            ? "Задача перейдёт в статус «Готово». Статус можно будет вернуть вручную."
            : "Задача перейдёт в статус «Отменена». Статус можно будет вернуть вручную."
        }
        confirmLabel={
          closingTask?.status === "DONE"
            ? "Перевести в «Готово»"
            : "Отменить задачу"
        }
        pending={updateMutation.isPending}
        onConfirm={() => {
          void confirmClose()
        }}
        onCancel={() => {
          if (!updateMutation.isPending) setClosingTask(null)
        }}
      />
    </div>
  )
}

function TaskRow({
  task,
  canWrite,
  pending,
  onChangeStatus,
}: {
  task: CrossTaskTask
  canWrite: boolean
  pending: boolean
  onChangeStatus: (status: TaskStatus) => void
}) {
  const overdueLabel =
    task.overdue_days > 0
      ? `${task.overdue_days} дн. просрочки`
      : task.days_until_deadline !== null && task.days_until_deadline >= 0
        ? `${task.days_until_deadline} дн. до срока`
        : ""

  return (
    <div className="flex items-start gap-4 p-4 hover:bg-muted/30">
      <div className="flex-1 min-w-0">
        <div className="font-medium">{task.title}</div>
        <div className="flex flex-wrap items-center gap-3 mt-1 text-caption text-muted-foreground">
          {task.deadline && (
            <span className="tabular-nums">
              Срок:{" "}
              {new Date(task.deadline).toLocaleDateString("ru-RU")}
            </span>
          )}
          {overdueLabel && (
            <span
              className={
                task.overdue_days > 0 ? "text-destructive font-medium" : ""
              }
            >
              {overdueLabel}
            </span>
          )}
        </div>
      </div>
      <div className="w-[180px] flex-shrink-0">
        {canWrite ? (
          <Select
            value={task.status ?? undefined}
            onValueChange={(v) => onChangeStatus(v as TaskStatus)}
            disabled={pending}
          >
            <SelectTrigger className="h-8" aria-label={`Статус задачи «${task.title}»`}>
              <SelectValue>
                <TaskStatusBadge task={task} />
              </SelectValue>
            </SelectTrigger>
            <SelectContent>
              {ALL_STATUSES.map((s) => (
                <SelectItem key={s} value={s}>
                  <StatusBadge
                    tone={TASK_STATUS_TONE[s]}
                    icon={STATUS_ICONS[s]}
                    label={TASK_STATUS_LABELS[s]}
                  />
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        ) : (
          <TaskStatusBadge task={task} />
        )}
      </div>
    </div>
  )
}

/** Статус без возможности правки — для OBSERVER (ТЗ §5.4, §6.4, §8.6). */
function TaskStatusBadge({ task }: { task: CrossTaskTask }) {
  if (task.status && task.status in TASK_STATUS_TONE) {
    return (
      <StatusBadge
        tone={TASK_STATUS_TONE[task.status as TaskStatus] ?? "wait"}
        icon={STATUS_ICONS[task.status as TaskStatus] ?? <CircleDashed />}
        label={TASK_STATUS_LABELS[task.status as TaskStatus] ?? task.status}
      />
    )
  }
  return (
    <StatusBadge
      tone="attention"
      icon={<TriangleAlert />}
      label={`Неизвестный статус (${task.status_raw ?? task.status ?? "—"})`}
      title="Статус строки не распознан"
    />
  )
}
