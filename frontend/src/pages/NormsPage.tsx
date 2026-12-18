import { useState } from "react"
import { useParams, Link } from "react-router-dom"
import { ArrowLeft, BookOpen, Plus } from "lucide-react"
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
  useNorms,
  useCreateNorm,
  useUpdateNorm,
  useDeleteNorm,
} from "@/hooks/useNorms"
import { NormCard } from "@/components/NormCard"
import { NormForm, type NormFormField } from "@/components/NormForm"
import {
  type Norm,
  type NormCreate,
  type NormUpdate,
} from "@/api/normApi"
import { API_ERROR_MESSAGES, toApiError } from "@/lib/apiError"
import { canWrite } from "@/lib/permissions"

const NORM_FORM_FIELDS: NormFormField[] = [
  "code",
  "title",
  "norm_type",
  "issued_at",
  "source_url",
  "document_id",
]

export function NormsPage() {
  const { id: projectId } = useParams<{ id: string }>()
  const toast = useToast()
  const { user } = useAuth()
  // OBSERVER не видит действий записи (ТЗ §5.4, §6.6, §8.6).
  const allowWrite = canWrite(user?.role)

  const [showForm, setShowForm] = useState(false)
  const [editingId, setEditingId] = useState<string | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<Norm | null>(null)
  const [formError, setFormError] = useState<string | null>(null)
  const [fieldErrors, setFieldErrors] = useState<
    Partial<Record<NormFormField, string>>
  >({})
  const [saving, setSaving] = useState(false)

  const {
    data: norms,
    isPending: normsPending,
    isError: normsError,
    error: normsErrorObj,
    refetch: refetchNorms,
  } = useNorms(projectId!)
  const { data: project } = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => projectsApi.getById(projectId!),
    enabled: !!projectId,
  })
  const createMutation = useCreateNorm(projectId!)
  const updateMutation = useUpdateNorm()
  const deleteMutation = useDeleteNorm(projectId!)

  const rows = norms ?? []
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

  const openEdit = (norm: Norm) => {
    setEditingId(norm.id)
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
      const next: Partial<Record<NormFormField, string>> = {}
      const unknown: string[] = []
      for (const issue of apiErr.fields) {
        if (NORM_FORM_FIELDS.includes(issue.field as NormFormField)) {
          next[issue.field as NormFormField] =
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

  const handleSubmit = async (data: NormCreate | NormUpdate) => {
    if (saving) return
    setSaving(true)
    setFormError(null)
    setFieldErrors({})

    try {
      if (editingId) {
        const updated = await updateMutation.mutateAsync({
          normId: editingId,
          payload: data as NormUpdate,
        })
        // Хук инвалидирует карточку нормы; реестр обновляем явно.
        void refetchNorms()
        toast.success("Норма обновлена", `«${updated.code}»`)
      } else {
        const created = await createMutation.mutateAsync(data as NormCreate)
        toast.success("Норма создана", `«${created.code}»`)
      }
      closeForm()
    } catch (err) {
      applyFormError(err, "Норма не сохранена")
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
      toast.success("Норма удалена", `«${target.code}»`)
      if (editingId === target.id) closeForm()
    } catch (err) {
      toast.error("Норма не удалена", errorMessage(err))
    } finally {
      setDeleteTarget(null)
    }
  }

  const editingNorm = editingId
    ? rows.find((norm) => norm.id === editingId)
    : undefined

  const formInitialData: NormCreate | NormUpdate | undefined = editingNorm
    ? {
        code: editingNorm.code,
        title: editingNorm.title,
        norm_type: editingNorm.norm_type,
        issued_at: editingNorm.issued_at,
        source_url: editingNorm.source_url,
        document_id: editingNorm.document_id,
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
              Нормы{project ? ` — ${project.name}` : ""}
            </h1>
            {!normsPending && !normsError ? (
              <span
                className="text-body tabular-nums text-muted-foreground"
                aria-label={`Всего норм: ${count}`}
              >
                {count}
              </span>
            ) : null}
          </div>
        </div>
        {allowWrite ? (
          <Button onClick={openCreate}>
            <Plus aria-hidden="true" /> Добавить норму
          </Button>
        ) : null}
      </div>

      {normsPending ? (
        <CardSkeleton count={6} />
      ) : normsError ? (
        <RegistryError
          error={normsErrorObj}
          fallbackTitle="Не удалось загрузить нормы"
          onRetry={() => {
            void refetchNorms()
          }}
        />
      ) : count === 0 ? (
        <EmptyState
          icon={<BookOpen />}
          title="Норм пока нет"
          hint="Добавьте нормативный документ проекта — ГОСТ, СНиП, НПА или XML-схему."
          action={
            allowWrite ? (
              <Button onClick={openCreate}>Добавить норму</Button>
            ) : undefined
          }
        />
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
          {rows.map((norm) => (
            <NormCard
              key={norm.id}
              norm={norm}
              canWrite={allowWrite}
              onEdit={openEdit}
              onDelete={() => {
                setDeleteTarget(norm)
              }}
              deleting={
                deleteMutation.isPending &&
                deleteMutation.variables === norm.id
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
              {editingId ? "Редактировать норму" : "Добавить норму"}
            </DialogTitle>
            <DialogDescription>
              {editingId
                ? "Измените поля нормы и сохраните."
                : "Заполните поля нормы. Обязательны обозначение и название."}
            </DialogDescription>
          </DialogHeader>
          <NormForm
            key={editingId ?? "new"}
            projectId={projectId!}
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
            ? `Удалить норму „${deleteTarget.code}“?`
            : "Удалить норму?"
        }
        description="Норма исчезнет из реестра проекта и из привязок к решениям. Действие необратимо."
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
