import { useEffect, useMemo, useState, type ReactNode } from "react"
import { Link, useSearchParams } from "react-router-dom"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { Button } from "@/components/ui/button"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Input } from "@/components/ui/input"
import { useTasks, useUpdateTask } from "@/hooks/useTasks"
import { StatusBadge } from "@/components/StatusBadge"
import { EmptyState } from "@/components/EmptyState"
import { ErrorState } from "@/components/ErrorState"
import { RegistrySkeleton } from "@/components/RegistrySkeleton"
import { useToast } from "@/components/ToastHost"
import { useAuth } from "@/auth/AuthContext"
import { describeApiError, toApiError } from "@/lib/apiError"
import { canWrite } from "@/lib/permissions"
import { TASK_STATUS_TONE } from "@/lib/statusTones"
import {
  TASK_STATUS_LABELS,
  type Task,
  type TaskStatus,
} from "@/api/tasksApi"
import {
  CircleCheck,
  CircleDashed,
  CircleX,
  Eye,
  ListChecks,
  LoaderCircle,
  Search,
  TriangleAlert,
} from "lucide-react"

interface TaskListProps {
  projectId: string
}

const STATUSES: TaskStatus[] = [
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

function isOverdue(task: Task): boolean {
  if (!task.deadline) return false
  if (task.status === "DONE" || task.status === "CANCELLED") return false
  return new Date(task.deadline) < new Date()
}

function formatDeadline(deadline: string): string {
  return new Date(deadline).toLocaleDateString("ru-RU")
}

/** Статус без возможности правки — для OBSERVER (ТЗ §5.4, §6.4, §8.6). */
function TaskStatusView({ task }: { task: Task }) {
  if (task.status) {
    return (
      <StatusBadge
        tone={TASK_STATUS_TONE[task.status] ?? "wait"}
        icon={STATUS_ICONS[task.status] ?? <CircleDashed />}
        label={TASK_STATUS_LABELS[task.status] ?? task.status}
      />
    )
  }
  return (
    <StatusBadge
      tone="attention"
      icon={<TriangleAlert />}
      label={`Неизвестный статус (${task.status_raw ?? "—"})`}
      title="Статус строки не распознан"
    />
  )
}

export function TaskList({ projectId }: TaskListProps) {
  const { data: tasks, isPending, isError, error, refetch } = useTasks(projectId)
  const [searchParams] = useSearchParams()
  // G-F05: переход по ссылке ?task=<id> из сквозного следа действия —
  // скролл к строке задачи и подсветка.
  const focusedTaskId = searchParams.get("task")
  const updateMutation = useUpdateTask(projectId)
  const toast = useToast()
  const { user } = useAuth()
  // OBSERVER не меняет статусы задач (ТЗ §5.4, §6.4, §8.6).
  const allowWrite = canWrite(user?.role)

  const [statusFilter, setStatusFilter] = useState<string>("all")
  const [sectionFilter, setSectionFilter] = useState<string>("all")
  const [search, setSearch] = useState("")
  const [showOverdueOnly, setShowOverdueOnly] = useState(false)

  useEffect(() => {
    if (!focusedTaskId || !tasks?.length) return
    document
      .getElementById(`task-${focusedTaskId}`)
      ?.scrollIntoView({ behavior: "smooth", block: "center" })
  }, [focusedTaskId, tasks])

  const sections = useMemo(() => {
    if (!tasks) return []
    const set = new Set<string>()
    tasks.forEach((t) => {
      if (t.section_code) set.add(t.section_code)
    })
    return Array.from(set).sort()
  }, [tasks])

  const filtered = useMemo(() => {
    if (!tasks) return []
    return tasks.filter((t) => {
      if (statusFilter !== "all" && t.status !== statusFilter) return false
      if (sectionFilter !== "all" && t.section_code !== sectionFilter) return false
      if (showOverdueOnly && !isOverdue(t)) return false
      if (search && !t.title.toLowerCase().includes(search.toLowerCase())) return false
      return true
    })
  }, [tasks, statusFilter, sectionFilter, showOverdueOnly, search])

  const stats = useMemo(() => {
    if (!tasks) return { total: 0, overdue: 0, in_progress: 0, done: 0 }
    return {
      total: tasks.length,
      overdue: tasks.filter(isOverdue).length,
      in_progress: tasks.filter((t) => t.status === "IN_PROGRESS").length,
      done: tasks.filter((t) => t.status === "DONE").length,
    }
  }, [tasks])

  const handleStatusChange = (taskId: string, newStatus: TaskStatus) => {
    updateMutation.mutate(
      { taskId, payload: { status: newStatus } },
      {
        onSuccess: () => {
          toast.success("Статус задачи обновлён")
        },
        onError: (err) => {
          const apiErr = toApiError(err)
          toast.error(
            "Не удалось обновить статус задачи",
            apiErr.detail ?? "Повторите попытку позже",
          )
        },
      },
    )
  }

  if (isPending) {
    return <RegistrySkeleton rows={5} cols={4} />
  }

  if (isError) {
    // Сырая техническая строка не показывается: человеческий заголовок,
    // детали — в свёрнутом блоке, «Повторить» — для сети/5xx (ТЗ §5.3–5.4).
    const view = describeApiError(error, "Не удалось загрузить задачи")
    return (
      <ErrorState
        message={view.title}
        hint={view.hint}
        detail={view.detail}
        onRetry={
          view.canRetry
            ? () => {
                void refetch()
              }
            : undefined
        }
      />
    )
  }

  if (!tasks || tasks.length === 0) {
    return (
      <EmptyState
        icon={<ListChecks />}
        title="Задач пока нет"
        hint="Импортируйте реестр задач из Excel — разделы, сроки и статусы появятся здесь."
        action={
          <Button asChild variant="outline" size="sm">
            <Link to={`/projects/${projectId}/import`}>
              Импортировать задачи
            </Link>
          </Button>
        }
      />
    )
  }

  return (
    <div className="space-y-4">
      {/* Статистика */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <div className="p-3 border rounded-md">
          <div className="text-xs text-muted-foreground">Всего</div>
          <div className="text-2xl font-semibold tabular-nums">{stats.total}</div>
        </div>
        <div className="p-3 border rounded-md">
          <div className="text-xs text-muted-foreground">Просрочено</div>
          <div className="text-2xl font-semibold tabular-nums text-status-attention">
            {stats.overdue}
          </div>
        </div>
        <div className="p-3 border rounded-md">
          <div className="text-xs text-muted-foreground">В работе</div>
          <div className="text-2xl font-semibold tabular-nums text-status-progress">
            {stats.in_progress}
          </div>
        </div>
        <div className="p-3 border rounded-md">
          <div className="text-xs text-muted-foreground">Готово</div>
          <div className="text-2xl font-semibold tabular-nums text-status-done">
            {stats.done}
          </div>
        </div>
      </div>

      {/* Фильтры */}
      <div className="flex flex-wrap gap-3 items-center">
        <div className="relative flex-1 min-w-[200px]">
          <Search className="absolute left-2 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
          <Input
            placeholder="Поиск по названию..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="pl-8"
          />
        </div>

        <Select value={statusFilter} onValueChange={setStatusFilter}>
          <SelectTrigger className="w-[180px]">
            <SelectValue placeholder="Статус" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">Все статусы</SelectItem>
            {STATUSES.map((s) => (
              <SelectItem key={s} value={s}>
                {TASK_STATUS_LABELS[s]}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>

        <Select value={sectionFilter} onValueChange={setSectionFilter}>
          <SelectTrigger className="w-[180px]">
            <SelectValue placeholder="Раздел" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">Все разделы</SelectItem>
            {sections.map((s) => (
              <SelectItem key={s} value={s}>
                {s}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>

        <label className="flex items-center gap-2 text-sm cursor-pointer">
          <input
            type="checkbox"
            checked={showOverdueOnly}
            onChange={(e) => setShowOverdueOnly(e.target.checked)}
            className="h-4 w-4"
          />
          Только просроченные
        </label>
      </div>

      {/* Таблица */}
      <div className="border rounded-md">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Название</TableHead>
              <TableHead className="w-[140px]">Раздел</TableHead>
              <TableHead className="w-[200px]">Дедлайн</TableHead>
              <TableHead className="w-[180px]">Статус</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {filtered.length === 0 ? (
              <TableRow>
                <TableCell colSpan={4} className="text-center text-muted-foreground py-8">
                  Нет задач по выбранным фильтрам
                </TableCell>
              </TableRow>
            ) : (
              filtered.slice(0, 200).map((task) => (
                <TableRow
                  key={task.id}
                  id={`task-${task.id}`}
                  className={
                    focusedTaskId === task.id ? "bg-secondary" : undefined
                  }
                >
                  <TableCell className="font-medium">{task.title}</TableCell>
                  <TableCell className="text-sm text-muted-foreground">
                    {task.section_code || "—"}
                  </TableCell>
                  <TableCell className="text-sm">
                    {task.deadline ? (
                      <span className="inline-flex flex-wrap items-center gap-1">
                        <span>{formatDeadline(task.deadline)}</span>
                        {isOverdue(task) && (
                          <StatusBadge
                            tone="attention"
                            icon={<TriangleAlert />}
                            label="Просрочено"
                            title="Срок задачи истёк"
                          />
                        )}
                      </span>
                    ) : (
                      <span className="text-muted-foreground">—</span>
                    )}
                  </TableCell>
                  <TableCell>
                    {allowWrite ? (
                      <Select
                        value={task.status ?? undefined}
                        onValueChange={(v) => handleStatusChange(task.id, v as TaskStatus)}
                      >
                        <SelectTrigger className="h-8">
                          <SelectValue>
                            <TaskStatusView task={task} />
                          </SelectValue>
                        </SelectTrigger>
                        <SelectContent>
                          {STATUSES.map((s) => (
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
                      <TaskStatusView task={task} />
                    )}
                  </TableCell>
                </TableRow>
              ))
            )}
          </TableBody>
        </Table>
        {filtered.length > 200 && (
          <div className="p-3 text-center text-sm text-muted-foreground border-t">
            Показано 200 из {filtered.length}. Используйте фильтры для сужения.
          </div>
        )}
      </div>
    </div>
  )
}
