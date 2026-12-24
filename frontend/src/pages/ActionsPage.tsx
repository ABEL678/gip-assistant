import { useEffect, useMemo, useState } from "react"
import { useParams, Link, useSearchParams } from "react-router-dom"
import { ArrowLeft, ListChecks, Plus } from "lucide-react"
import { useQuery } from "@tanstack/react-query"
import { projectsApi } from "@/api/projectsApi"
import { Button, buttonVariants } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { CardSkeleton } from "@/components/CardSkeleton"
import { ConfirmDialog } from "@/components/ConfirmDialog"
import { EmptyState } from "@/components/EmptyState"
import { RegistryError } from "@/components/RegistryError"
import { useToast } from "@/components/ToastHost"
import { useAuth } from "@/auth/AuthContext"
import {
  useActions,
  useCreateAction,
  useUpdateAction,
  useDeleteAction,
} from "@/hooks/useActions"
import { ActionCard } from "@/components/ActionCard"
import { useTasks } from "@/hooks/useTasks"
import { ActionForm, type ActionFormField } from "@/components/ActionForm"
import {
  type Action,
  type ActionCreate,
  type ActionUpdate,
} from "@/api/actionApi"
import { API_ERROR_MESSAGES, toApiError } from "@/lib/apiError"
import { canWrite } from "@/lib/permissions"

const ACTION_FORM_FIELDS: ActionFormField[] = [
  "formulation",
  "measurable_result",
  "deadline",
  "state",
  "task_id",
]

export function ActionsPage() {
  const { id: projectId } = useParams<{ id: string }>()
  const [searchParams] = useSearchParams()
  const taskFilter = searchParams.get("task")
  const focusedActionId = searchParams.get("action")
  const toast = useToast()
  const { user } = useAuth()
  // OBSERVER не видит действий записи (ТЗ §5.4, §6.6, §8.6).
  const allowWrite = canWrite(user?.role)

  const [showForm, setShowForm] = useState(false)
  const [editingId, setEditingId] = useState<string | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<Action | null>(null)
  const [formError, setFormError] = useState<string | null>(null)
  const [fieldErrors, setFieldErrors] = useState<
    Partial<Record<ActionFormField, string>>
  >({})
  const [saving, setSaving] = useState(false)

  const {
    data,
    isPending,
    isError,
    error,
    refetch,
  } = useActions(projectId!)
  const { data: project } = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => projectsApi.getById(projectId!),
    enabled: !!projectId,
  })
  // G-F05: названия/статусы/сроки задач для звена «Задача» в следе действия.
  const { data: tasks } = useTasks(projectId!)
  const createMutation = useCreateAction(projectId!)
  const updateMutation = useUpdateAction(projectId!)
  const deleteMutation = useDeleteAction(projectId!)

  // Filter by task_id if ?task=... is present
  const filteredData = useMemo(() => {
    if (!taskFilter || !data) return data
    return data.filter((a) => a.task_id === taskFilter)
  }, [data, taskFilter])

  const rows = filteredData ?? []
  const count = rows.length

  const taskMap = new Map((tasks ?? []).map((task) => [task.id, task]))

  // G-F05: переход по ссылке ?action=<id> — скролл к карточке действия.
  useEffect(() => {
    if (!focusedActionId || !data?.length) return
    const card = document.getElementById(`action-${focusedActionId}`)
    card?.scrollIntoView({ behavior: "smooth", block: "center" })
  }, [focusedActionId, data])

  const resetFormState = () => {
    setFormError(null)
    setFieldErrors({})
  }

  const openCreate = () => {
    setEditingId(null)
    resetFormState()
    setShowForm(true)
  }

  const openEdit = (action: Action) => {
    setEditingId(action.id)
    resetFormState()
    setShowForm(true)
  }

  const closeForm = () => {
    setShowForm(false)
    setEditingId(null)
    resetFormState()
  }

  const errorMessage = (err: unknown): string => {
    const apiErr = toApiError(err)
    if (apiErr.detail) return apiErr.detail
    if (apiErr.status === 403) return API_ERROR_MESSAGES.forbidden
    if (apiErr.status === 404) return API_ERROR_MESSAGES.notFound
    return API_ERROR_MESSAGES.unknown
  }

  const applyFormError = (err: unknown, title: string) => {
    const apiErr = toApiError(err)

    if (apiErr.status === 422) {
      const next: Partial<Record<ActionFormField, string>> = {}
      const unknown: string[] = []
      for (const issue of apiErr.fields) {
        if (ACTION_FORM_FIELDS.includes(issue.field as ActionFormField)) {
          next[issue.field as ActionFormField] =
            issue.message || "Проверьте значение поля"
        } else if (issue.message) {
          unknown.push(issue.message)
        }
      }
      setFieldErrors(next)
      const message = API_ERROR_MESSAGES.validation
      setFormError(
        unknown.length > 0 ? `${message}: ${unknown.join("; ")}` : message,
      )
      toast.error(title, message)
      return
    }

    const message = errorMessage(err)
    setFormError(message)
    toast.error(title, message)
  }

  const handleSubmit = async (payload: ActionCreate | ActionUpdate) => {
    if (saving) return
    setSaving(true)
    setFormError(null)
    setFieldErrors({})

    try {
      if (editingId) {
        const updated = await updateMutation.mutateAsync({
          actionId: editingId,
          payload: payload as ActionUpdate,
        })
        toast.success("Действие обновлено", `«${updated.formulation}»`)
      } else {
        const created = await createMutation.mutateAsync(payload as ActionCreate)
        toast.success("Действие создано", `«${created.formulation}»`)
      }
      closeForm()
    } catch (err) {
      applyFormError(err, "Действие не сохранено")
    } finally {
      setSaving(false)
    }
  }

  // Удаление — через Dialog с именем объекта (ТЗ §7.4, Спека §4.6).
  const confirmDelete = async () => {
    const target = deleteTarget
    if (!target || deleteMutation.isPending) return
    try {
      await deleteMutation.mutateAsync(target.id)
      toast.success("Действие удалено", `«${target.formulation}»`)
      if (editingId === target.id) closeForm()
    } catch (err) {
      toast.error("Действие не удалено", errorMessage(err))
    } finally {
      setDeleteTarget(null)
    }
  }

  const editingAction = editingId
    ? rows.find((action) => action.id === editingId)
    : undefined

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
            <h1 className="text-display">
              Действия{project ? ` — ${project.name}` : ""}
            </h1>
            {!isPending && !isError ? (
              <span
                className="text-body tabular-nums text-muted-foreground"
                aria-label={`Всего действий: ${count}`}
              >
                {count}
              </span>
            ) : null}
          </div>
        </div>
        {allowWrite ? (
          <Button onClick={openCreate}>
            <Plus aria-hidden="true" /> Добавить действие
          </Button>
        ) : null}
      </div>

      {isPending ? (
        <CardSkeleton count={6} />
      ) : isError ? (
        <RegistryError
          error={error}
          fallbackTitle="Не удалось загрузить действия"
          onRetry={() => {
            void refetch()
          }}
        />
      ) : count === 0 ? (
        <EmptyState
          icon={<ListChecks />}
          title="Действий пока нет"
          hint={
            taskFilter
              ? "По выбранной задаче действий нет — добавьте действие или откройте общий реестр."
              : "Добавьте действие — что нужно сделать, какой результат измерить и к какому сроку."
          }
          action={
            allowWrite ? (
              <Button onClick={openCreate}>Добавить действие</Button>
            ) : undefined
          }
        />
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
          {rows.map((action) => (
            <ActionCard
              key={action.id}
              action={action}
              canWrite={allowWrite}
              onEdit={openEdit}
              onDelete={() => {
                setDeleteTarget(action)
              }}
              deleting={
                deleteMutation.isPending &&
                deleteMutation.variables === action.id
              }
              task={action.task_id ? (taskMap.get(action.task_id) ?? null) : null}
              highlighted={action.id === focusedActionId}
            />
          ))}
        </div>
      )}

      <Dialog
        open={showForm}
        onOpenChange={(open) => {
          if (open) return
          if (saving) return
          closeForm()
        }}
      >
        <DialogContent className="max-h-[85vh] overflow-y-auto sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>
              {editingId ? "Редактировать действие" : "Добавить действие"}
            </DialogTitle>
            <DialogDescription>
              {editingId
                ? "Измените поля действия и сохраните."
                : "Заполните поля действия. Обязательна формулировка."}
            </DialogDescription>
          </DialogHeader>
          <ActionForm
            key={editingId ?? "new"}
            projectId={projectId!}
            initialData={editingAction}
            onSubmit={handleSubmit}
            onCancel={closeForm}
            submitLabel="Сохранить"
            submitting={saving}
            serverError={formError}
            fieldErrors={fieldErrors}
          />
        </DialogContent>
      </Dialog>

      <ConfirmDialog
        open={deleteTarget !== null}
        title={
          deleteTarget
            ? `Удалить действие „${deleteTarget.formulation}“?`
            : "Удалить действие?"
        }
        description="Действие исчезнет из реестра; вернуть его будет нельзя."
        pending={deleteMutation.isPending}
        onConfirm={() => {
          void confirmDelete()
        }}
        onCancel={() => {
          if (!deleteMutation.isPending) setDeleteTarget(null)
        }}
      />
    </div>
  )
}
