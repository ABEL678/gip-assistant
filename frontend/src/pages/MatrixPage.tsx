import { useState, type ReactNode } from "react"
import { useParams, Link, useNavigate } from "react-router-dom"
import { useQuery } from "@tanstack/react-query"
import {
  ArrowLeft,
  CircleCheck,
  CircleDashed,
  Clock,
  Grid3x3,
  LoaderCircle,
  RefreshCw,
  TriangleAlert,
} from "lucide-react"
import { projectsApi } from "@/api/projectsApi"
import { Button, buttonVariants } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { ConfirmDialog } from "@/components/ConfirmDialog"
import { EmptyState } from "@/components/EmptyState"
import { RegistryError } from "@/components/RegistryError"
import { RegistrySkeleton } from "@/components/RegistrySkeleton"
import { StatusBadge } from "@/components/StatusBadge"
import { useToast } from "@/components/ToastHost"
import { MatrixTable } from "@/components/MatrixTable"
import { useMatrix, useGenerateMatrix } from "@/hooks/useMatrix"
import { useAuth } from "@/auth/AuthContext"
import { canWrite } from "@/lib/permissions"
import { CROSS_TASK_STATUS_TONE } from "@/lib/statusTones"
import { API_ERROR_MESSAGES, toApiError } from "@/lib/apiError"
import {
  type CrossTask,
  type CrossTaskStatus,
  CROSS_TASK_STATUS_LABELS,
} from "@/api/matrixApi"

/** Иконки статусов для легенды (те же, что в ячейках — Спека §4.5). */
const LEGEND_ICONS: Record<CrossTaskStatus, ReactNode> = {
  NOT_STARTED: <CircleDashed />,
  IN_PROGRESS: <LoaderCircle />,
  WAITING_INFO: <Clock />,
  DONE: <CircleCheck />,
  OVERDUE: <TriangleAlert />,
}

/** Человеческий текст ошибки мутации (ТЗ §7.6, Спека §6.1). */
function errorMessage(err: unknown): string {
  const apiErr = toApiError(err)
  if (apiErr.detail) return apiErr.detail
  if (apiErr.status === 403) return API_ERROR_MESSAGES.forbidden
  if (apiErr.status === 404) return API_ERROR_MESSAGES.notFound
  return API_ERROR_MESSAGES.unknown
}

export function MatrixPage() {
  const { id: projectId } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const toast = useToast()
  const { user } = useAuth()
  // OBSERVER не видит изменяющих действий (ТЗ §5.4, §6.6, §8.6).
  const allowWrite = canWrite(user?.role)

  const [confirmOpen, setConfirmOpen] = useState(false)

  const { data: project } = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => projectsApi.getById(projectId!),
    enabled: !!projectId,
  })
  const {
    data: crossTasks,
    isLoading,
    isError,
    error,
    refetch,
  } = useMatrix(projectId!)
  const generateMutation = useGenerateMatrix(projectId!)

  const rows = crossTasks ?? []
  const count = rows.length
  const hasUnknownStatus = rows.some((ct) => ct.status === null)

  const handleCellClick = (
    crossTask: CrossTask | null,
    _from: string,
    _to: string,
  ) => {
    if (crossTask) {
      navigate(`/projects/${projectId}/matrix/${crossTask.id}`)
    }
  }

  // Генерация матрицы — подтверждаемая ролевая операция (ТЗ §6.6, Спека §4.6).
  const handleGenerate = async () => {
    try {
      const result = await generateMutation.mutateAsync()
      toast.success(
        "Матрица сгенерирована",
        result.cross_tasks_created > 0
          ? `Создано ячеек: ${result.cross_tasks_created}`
          : "Матрица актуальна — новых ячеек не создано",
      )
    } catch (err) {
      toast.error("Матрица не сгенерирована", errorMessage(err))
    } finally {
      setConfirmOpen(false)
    }
  }

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <Link
            to={`/projects/${projectId}`}
            aria-label="Назад к проекту"
            className={buttonVariants({ variant: "ghost", size: "icon" })}
          >
            <ArrowLeft aria-hidden="true" />
          </Link>
          <div className="flex items-baseline gap-2">
            <h1 className="flex items-center gap-2 text-display">
              <Grid3x3
                aria-hidden="true"
                className="size-5 text-muted-foreground"
              />
              Матрица смежников{project ? ` — ${project.name}` : ""}
            </h1>
            {!isLoading && !isError ? (
              <span
                className="text-body tabular-nums text-muted-foreground"
                aria-label={`Пар разделов с задачами: ${count}`}
              >
                {count}
              </span>
            ) : null}
          </div>
        </div>
        {allowWrite ? (
          <Button
            onClick={() => setConfirmOpen(true)}
            disabled={generateMutation.isPending}
          >
            <RefreshCw
              aria-hidden="true"
              className={generateMutation.isPending ? "animate-spin" : undefined}
            />
            {generateMutation.isPending ? "Генерация..." : "Сгенерировать матрицу"}
          </Button>
        ) : null}
      </div>

      <p className="mb-4 text-body text-muted-foreground">
        Задания между разделами проекта. Кликните на ячейку — увидите все задачи
        пары.
      </p>

      {isLoading ? (
        <RegistrySkeleton rows={5} cols={4} />
      ) : isError ? (
        <RegistryError
          error={error}
          fallbackTitle="Не удалось загрузить матрицу"
          onRetry={() => {
            void refetch()
          }}
        />
      ) : count === 0 ? (
        <EmptyState
          icon={<Grid3x3 />}
          title="Матрица пуста"
          hint="Задач с заполненными полями «Раздел (от кого)» и «Получатель (кому)» пока нет. Импортируйте задачи и сгенерируйте матрицу."
          action={
            allowWrite ? (
              <Button onClick={() => setConfirmOpen(true)}>
                Сгенерировать матрицу
              </Button>
            ) : undefined
          }
        />
      ) : (
        <div className="space-y-6">
          <Card>
            <CardHeader>
              <CardTitle className="text-heading">
                Легенда ({count} ячеек)
              </CardTitle>
            </CardHeader>
            <CardContent>
              <div className="flex flex-wrap items-center gap-3">
                {(Object.keys(CROSS_TASK_STATUS_LABELS) as CrossTaskStatus[]).map(
                  (s) => (
                    <StatusBadge
                      key={s}
                      tone={CROSS_TASK_STATUS_TONE[s]}
                      icon={LEGEND_ICONS[s]}
                      label={CROSS_TASK_STATUS_LABELS[s]}
                    />
                  ),
                )}
                {hasUnknownStatus ? (
                  <StatusBadge
                    tone="attention"
                    icon={<TriangleAlert />}
                    label="Статус не распознан"
                    title="В матрице есть строка со статусом, которого нет в словаре"
                  />
                ) : null}
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardContent className="pt-6">
              <MatrixTable
                crossTasks={rows}
                onCellClick={handleCellClick}
              />
            </CardContent>
          </Card>
        </div>
      )}

      <ConfirmDialog
        open={confirmOpen}
        title="Сгенерировать матрицу?"
        description="Матрица пересчитается по задачам проекта: недостающие пары разделов появятся, существующие задачи не изменяются."
        confirmLabel="Сгенерировать"
        pending={generateMutation.isPending}
        onConfirm={() => {
          void handleGenerate()
        }}
        onCancel={() => {
          if (!generateMutation.isPending) setConfirmOpen(false)
        }}
      />
    </div>
  )
}
