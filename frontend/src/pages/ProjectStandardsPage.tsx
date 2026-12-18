import { useState } from "react"
import { useParams, Link } from "react-router-dom"
import { ArrowLeft, Plus, Ruler } from "lucide-react"
import { useQuery } from "@tanstack/react-query"
import { projectsApi } from "@/api/projectsApi"
import { premiseApi } from "@/api/premiseApi"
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
  useCreateStandard,
  useUpdateStandard,
  useDeleteStandard,
} from "@/hooks/useProjectStandards"
import { ProjectStandardCard } from "@/components/ProjectStandardCard"
import {
  ProjectStandardForm,
  type ProjectStandardFormField,
} from "@/components/ProjectStandardForm"
import {
  type ProjectStandard,
  type ProjectStandardCreate,
  type ProjectStandardType,
  type ProjectStandardUpdate,
  projectStandardApi,
} from "@/api/projectStandardApi"
import { API_ERROR_MESSAGES, toApiError } from "@/lib/apiError"
import { canWrite } from "@/lib/permissions"

const PROJECT_STANDARD_FORM_FIELDS: ProjectStandardFormField[] = [
  "type",
  "value",
]

const STANDARD_TYPE_LABELS: Record<ProjectStandardType, string> = {
  deadline: "Срок",
  composition: "Состав",
  format: "Формат",
}

/** Короткое имя стандарта для заголовка подтверждения и тостов (ТЗ §7.4). */
function standardLabel(
  standard: Pick<ProjectStandard, "type" | "value">,
): string {
  const label = STANDARD_TYPE_LABELS[standard.type] ?? standard.type
  const raw = JSON.stringify(standard.value ?? {})
  const preview = raw.length > 60 ? `${raw.slice(0, 60)}…` : raw
  return `${label} ${preview}`
}

export function ProjectStandardsPage() {
  const { id: projectId } = useParams<{ id: string }>()
  const toast = useToast()
  const { user } = useAuth()
  // OBSERVER не видит действий записи (ТЗ §5.4, §6.6, §8.6).
  const allowWrite = canWrite(user?.role)

  const [showForm, setShowForm] = useState(false)
  const [editingId, setEditingId] = useState<string | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<ProjectStandard | null>(
    null,
  )
  const [formError, setFormError] = useState<string | null>(null)
  const [fieldErrors, setFieldErrors] = useState<
    Partial<Record<ProjectStandardFormField, string>>
  >({})
  const [saving, setSaving] = useState(false)

  const { data: project } = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => projectsApi.getById(projectId!),
    enabled: !!projectId,
  })

  const {
    data: premises,
    isPending: premisesPending,
    isError: premisesError,
    error: premisesErrorObj,
    refetch: refetchPremises,
  } = useQuery({
    queryKey: ["premises", projectId],
    queryFn: () => premiseApi.fetchPremises(projectId!),
    enabled: !!projectId,
  })

  // Fetch standards for all premises
  const {
    data: allStandards,
    isPending: standardsPending,
    isError: standardsError,
    error: standardsErrorObj,
    refetch: refetchStandards,
  } = useQuery({
    queryKey: ["all-standards", projectId],
    queryFn: async () => {
      if (!premises) return []
      const all: Awaited<ReturnType<typeof projectStandardApi.fetchStandards>>[] =
        await Promise.all(premises.map((p) => projectStandardApi.fetchStandards(p.id)))
      return all.flat()
    },
    enabled: !!premises,
  })

  const createMutation = useCreateStandard(projectId!)
  const updateMutation = useUpdateStandard(projectId!)
  const deleteMutation = useDeleteStandard(projectId!)

  const rows = allStandards ?? []
  const count = rows.length
  const noPremises = (premises?.length ?? 0) === 0
  const listPending = premisesPending || standardsPending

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

  const openEdit = (standard: ProjectStandard) => {
    setEditingId(standard.id)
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
      const next: Partial<Record<ProjectStandardFormField, string>> = {}
      const unknown: string[] = []
      for (const issue of apiErr.fields) {
        if (
          PROJECT_STANDARD_FORM_FIELDS.includes(
            issue.field as ProjectStandardFormField,
          )
        ) {
          next[issue.field as ProjectStandardFormField] =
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

  const handleSubmit = async (
    data: ProjectStandardCreate | ProjectStandardUpdate,
  ) => {
    if (saving) return

    if (!editingId) {
      // Use first premise if none specified
      const premise_id =
        (data as ProjectStandardCreate).premise_id ?? premises?.[0]?.id
      if (!premise_id) {
        const message = "Нет доступных вводных для привязки стандарта"
        setFormError(message)
        toast.error("Стандарт не создан", message)
        return
      }

      setSaving(true)
      setFormError(null)
      setFieldErrors({})
      try {
        const createPayload: ProjectStandardCreate = {
          premise_id,
          type: (data as ProjectStandardCreate).type,
          value: (data as ProjectStandardCreate).value,
        }
        const created = await createMutation.mutateAsync(createPayload)
        // Хук инвалидирует ключ вводной; сводный реестр обновляем явно.
        void refetchStandards()
        toast.success("Стандарт создан", `«${standardLabel(created)}»`)
        closeForm()
      } catch (err) {
        applyFormError(err, "Стандарт не сохранён")
      } finally {
        setSaving(false)
      }
      return
    }

    setSaving(true)
    setFormError(null)
    setFieldErrors({})
    try {
      const updated = await updateMutation.mutateAsync({
        standardId: editingId,
        payload: data as ProjectStandardUpdate,
      })
      // Хук инвалидирует ключ вводной; сводный реестр обновляем явно.
      void refetchStandards()
      toast.success("Стандарт обновлён", `«${standardLabel(updated)}»`)
      closeForm()
    } catch (err) {
      applyFormError(err, "Стандарт не сохранён")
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
      void refetchStandards()
      toast.success("Стандарт удалён", `«${standardLabel(target)}»`)
      if (editingId === target.id) closeForm()
    } catch (err) {
      toast.error("Стандарт не удалён", errorMessage(err))
    } finally {
      setDeleteTarget(null)
    }
  }

  const editingStandard = editingId
    ? rows.find((standard) => standard.id === editingId)
    : undefined

  const formInitialData:
    | ProjectStandardCreate
    | ProjectStandardUpdate
    | undefined = editingStandard
    ? {
        premise_id: editingStandard.premise_id,
        type: editingStandard.type,
        value: editingStandard.value,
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
              Стандарты проекта{project ? ` — ${project.name}` : ""}
            </h1>
            {!listPending && !premisesError && !standardsError ? (
              <span
                className="text-body tabular-nums text-muted-foreground"
                aria-label={`Всего стандартов: ${count}`}
              >
                {count}
              </span>
            ) : null}
          </div>
        </div>
        {allowWrite ? (
          <Button onClick={openCreate}>
            <Plus aria-hidden="true" /> Добавить стандарт
          </Button>
        ) : null}
      </div>

      {premisesError ? (
        <RegistryError
          error={premisesErrorObj}
          fallbackTitle="Не удалось загрузить вводные проекта"
          onRetry={() => {
            void refetchPremises()
          }}
        />
      ) : listPending ? (
        <CardSkeleton count={6} />
      ) : standardsError ? (
        <RegistryError
          error={standardsErrorObj}
          fallbackTitle="Не удалось загрузить стандарты проекта"
          onRetry={() => {
            void refetchStandards()
          }}
        />
      ) : count === 0 ? (
        <EmptyState
          icon={<Ruler />}
          title="Стандартов пока нет"
          hint={
            noPremises
              ? "Стандарты привязываются к вводным проекта. Сначала добавьте вводную — затем вернитесь сюда."
              : "Задайте срок, состав или формат для вводных проекта."
          }
          action={
            noPremises ? (
              <Link
                to={`/projects/${projectId}/premises`}
                className={buttonVariants({ variant: "outline" })}
              >
                К вводным
              </Link>
            ) : allowWrite ? (
              <Button onClick={openCreate}>Добавить стандарт</Button>
            ) : undefined
          }
        />
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
          {rows.map((standard) => (
            <ProjectStandardCard
              key={standard.id}
              standard={standard}
              canWrite={allowWrite}
              onEdit={openEdit}
              onDelete={() => {
                setDeleteTarget(standard)
              }}
              deleting={
                deleteMutation.isPending &&
                deleteMutation.variables === standard.id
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
              {editingId ? "Редактировать стандарт" : "Добавить стандарт"}
            </DialogTitle>
            <DialogDescription>
              {editingId
                ? "Измените поля стандарта и сохраните."
                : "Заполните поля стандарта. Тип обязателен; значение — JSON-объект."}
            </DialogDescription>
          </DialogHeader>
          <ProjectStandardForm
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
            ? `Удалить стандарт „${standardLabel(deleteTarget)}“?`
            : "Удалить стандарт?"
        }
        description="Стандарт исчезнет из реестра проекта. Действие необратимо."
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
