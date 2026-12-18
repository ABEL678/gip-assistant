import { useState } from "react"
import { useParams, Link } from "react-router-dom"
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
  useResults,
  useCreateResult,
  useUpdateResult,
  useDeleteResult,
} from "@/hooks/useResults"
import { ResultCard } from "@/components/ResultCard"
import { ResultForm, type ResultFormField } from "@/components/ResultForm"
import { type Result, type ResultCreate, type ResultUpdate } from "@/api/resultApi"
import { API_ERROR_MESSAGES, toApiError } from "@/lib/apiError"
import { canWrite } from "@/lib/permissions"

const RESULT_FORM_FIELDS: ResultFormField[] = ["formulation", "source"]

export function ResultsPage() {
  const { id: projectId } = useParams<{ id: string }>()
  const toast = useToast()
  const { user } = useAuth()
  // OBSERVER не видит действий записи (ТЗ §5.4, §6.6, §8.6).
  const allowWrite = canWrite(user?.role)

  const [showForm, setShowForm] = useState(false)
  const [editingId, setEditingId] = useState<string | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<Result | null>(null)
  const [formError, setFormError] = useState<string | null>(null)
  const [fieldErrors, setFieldErrors] = useState<
    Partial<Record<ResultFormField, string>>
  >({})
  const [saving, setSaving] = useState(false)

  const {
    data: results,
    isPending,
    isError,
    error,
    refetch,
  } = useResults(projectId!)
  const { data: project } = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => projectsApi.getById(projectId!),
    enabled: !!projectId,
  })
  const createMutation = useCreateResult(projectId!)
  const updateMutation = useUpdateResult(projectId!)
  const deleteMutation = useDeleteResult(projectId!)

  const rows = results ?? []
  const count = rows.length

  const errorMessage = (err: unknown): string => {
    const apiErr = toApiError(err)
    if (apiErr.detail) return apiErr.detail
    if (apiErr.status === 403) return API_ERROR_MESSAGES.forbidden
    if (apiErr.status === 404) return API_ERROR_MESSAGES.notFound
    return API_ERROR_MESSAGES.unknown
  }

  const resetFormState = () => {
    setFormError(null)
    setFieldErrors({})
  }

  const openCreate = () => {
    setEditingId(null)
    resetFormState()
    setShowForm(true)
  }

  const openEdit = (result: Result) => {
    setEditingId(result.id)
    resetFormState()
    setShowForm(true)
  }

  const closeForm = () => {
    setShowForm(false)
    setEditingId(null)
    resetFormState()
  }

  const applyFormError = (err: unknown, title: string) => {
    const apiErr = toApiError(err)

    if (apiErr.status === 422) {
      const next: Partial<Record<ResultFormField, string>> = {}
      const unknown: string[] = []
      for (const issue of apiErr.fields) {
        if (RESULT_FORM_FIELDS.includes(issue.field as ResultFormField)) {
          next[issue.field as ResultFormField] =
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

  const handleSubmit = async (data: ResultCreate | ResultUpdate) => {
    if (saving) return
    setSaving(true)
    setFormError(null)
    setFieldErrors({})

    try {
      if (editingId) {
        const updated = await updateMutation.mutateAsync({
          resultId: editingId,
          payload: data as ResultUpdate,
        })
        toast.success("Результат обновлён", `«${updated.formulation}»`)
      } else {
        const created = await createMutation.mutateAsync(data as ResultCreate)
        toast.success("Результат создан", `«${created.formulation}»`)
      }
      closeForm()
    } catch (err) {
      applyFormError(err, "Результат не сохранён")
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
      toast.success("Результат удалён", `«${target.formulation}»`)
      if (editingId === target.id) closeForm()
    } catch (err) {
      toast.error("Результат не удалён", errorMessage(err))
    } finally {
      setDeleteTarget(null)
    }
  }

  const editingResult = editingId
    ? rows.find((result) => result.id === editingId)
    : undefined

  const formInitialData: ResultCreate | ResultUpdate | undefined = editingResult
    ? {
        formulation: editingResult.formulation,
        source: editingResult.source,
      }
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
              Результаты{project ? ` — ${project.name}` : ""}
            </h1>
            {!isPending && !isError ? (
              <span
                className="text-body tabular-nums text-muted-foreground"
                aria-label={`Всего результатов: ${count}`}
              >
                {count}
              </span>
            ) : null}
          </div>
        </div>
        {allowWrite ? (
          <Button onClick={openCreate}>
            <Plus aria-hidden="true" /> Добавить результат
          </Button>
        ) : null}
      </div>

      {isPending ? (
        <CardSkeleton count={6} />
      ) : isError ? (
        <RegistryError
          error={error}
          fallbackTitle="Не удалось загрузить результаты"
          onRetry={() => {
            void refetch()
          }}
        />
      ) : count === 0 ? (
        <EmptyState
          icon={<ListChecks />}
          title="Результатов пока нет"
          hint="Добавьте результат проекта — направление, по которому дальше ставятся цели."
          action={
            allowWrite ? (
              <Button onClick={openCreate}>Добавить результат</Button>
            ) : undefined
          }
        />
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
          {rows.map((result) => (
            <ResultCard
              key={result.id}
              result={result}
              canWrite={allowWrite}
              onEdit={openEdit}
              onDelete={() => {
                setDeleteTarget(result)
              }}
              deleting={
                deleteMutation.isPending &&
                deleteMutation.variables === result.id
              }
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
              {editingId ? "Редактировать результат" : "Добавить результат"}
            </DialogTitle>
            <DialogDescription>
              {editingId
                ? "Измените поля результата и сохраните."
                : "Заполните поля результата. Обязательна формулировка."}
            </DialogDescription>
          </DialogHeader>
          <ResultForm
            key={editingId ?? "new"}
            initialData={formInitialData}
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
            ? `Удалить результат „${deleteTarget.formulation}“?`
            : "Удалить результат?"
        }
        description="Результат исчезнет из реестра проекта. Действие необратимо."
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
