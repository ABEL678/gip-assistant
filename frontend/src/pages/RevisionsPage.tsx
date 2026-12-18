import { useState } from "react"
import { useParams, Link } from "react-router-dom"
import { ArrowLeft, FileClock, Plus } from "lucide-react"
import { useQuery } from "@tanstack/react-query"
import { documentsApi } from "@/api/documentsApi"
import { type Revision, type RevisionCreate } from "@/api/revisionApi"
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
import { useRevisions, useCreateRevision, useDeleteRevision } from "@/hooks/useRevisions"
import { RevisionCard } from "@/components/RevisionCard"
import { RevisionForm, type RevisionFormField } from "@/components/RevisionForm"
import { API_ERROR_MESSAGES, toApiError } from "@/lib/apiError"
import { canWrite } from "@/lib/permissions"

const REVISION_FORM_FIELDS: RevisionFormField[] = [
  "version",
  "date",
  "source",
  "notified",
  "stop_flag",
]

export function RevisionsPage() {
  const { id: projectId, docId } = useParams<{ id: string; docId: string }>()
  const toast = useToast()
  const { user } = useAuth()
  // OBSERVER не видит действий записи (ТЗ §5.4, §6.7, §8.6).
  const allowWrite = canWrite(user?.role)

  const [showForm, setShowForm] = useState(false)
  const [deleteTarget, setDeleteTarget] = useState<Revision | null>(null)
  const [formError, setFormError] = useState<string | null>(null)
  const [fieldErrors, setFieldErrors] = useState<
    Partial<Record<RevisionFormField, string>>
  >({})
  const [saving, setSaving] = useState(false)

  const {
    data: revisions,
    isPending,
    isError,
    error,
    refetch,
  } = useRevisions(docId!)
  const { data: document } = useQuery({
    queryKey: ["document", docId],
    queryFn: () => documentsApi.getById(docId!),
    enabled: !!docId,
  })
  const createMutation = useCreateRevision(docId!)
  const deleteMutation = useDeleteRevision(docId!)

  const rows = revisions ?? []
  const count = rows.length

  const errorMessage = (err: unknown): string => {
    const apiErr = toApiError(err)
    if (apiErr.detail) return apiErr.detail
    if (apiErr.status === 403) return API_ERROR_MESSAGES.forbidden
    if (apiErr.status === 404) return API_ERROR_MESSAGES.notFound
    return API_ERROR_MESSAGES.unknown
  }

  const openCreate = () => {
    setFormError(null)
    setFieldErrors({})
    setShowForm(true)
  }

  const closeForm = () => {
    setShowForm(false)
    setFormError(null)
    setFieldErrors({})
  }

  const applyFormError = (err: unknown) => {
    const apiErr = toApiError(err)

    if (apiErr.status === 422) {
      const next: Partial<Record<RevisionFormField, string>> = {}
      const unknown: string[] = []
      for (const issue of apiErr.fields) {
        if (REVISION_FORM_FIELDS.includes(issue.field as RevisionFormField)) {
          next[issue.field as RevisionFormField] =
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
      toast.error("Ревизия не сохранена", message)
      return
    }

    const message = errorMessage(err)
    setFormError(message)
    toast.error("Ревизия не сохранена", message)
  }

  const handleCreate = async (data: RevisionCreate) => {
    if (saving) return
    setSaving(true)
    setFormError(null)
    setFieldErrors({})

    try {
      const created = await createMutation.mutateAsync(data)
      toast.success("Ревизия создана", `Ревизия v${created.version}`)
      closeForm()
    } catch (err) {
      applyFormError(err)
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
      toast.success("Ревизия удалена", `Ревизия v${target.version}`)
    } catch (err) {
      toast.error("Ревизия не удалена", errorMessage(err))
    } finally {
      setDeleteTarget(null)
    }
  }

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <Link
            to={`/projects/${projectId}/documents`}
            aria-label="Назад к документам"
            className={buttonVariants({ variant: "ghost", size: "icon" })}
          >
            <ArrowLeft aria-hidden="true" />
          </Link>
          <div className="flex flex-wrap items-baseline gap-2">
            <h1 className="text-display">
              Ревизии{document ? ` — ${document.document_name}` : ""}
            </h1>
            {!isPending && !isError ? (
              <span
                className="text-body tabular-nums text-muted-foreground"
                aria-label={`Всего ревизий: ${count}`}
              >
                {count}
              </span>
            ) : null}
          </div>
        </div>
        {allowWrite ? (
          <Button onClick={openCreate}>
            <Plus aria-hidden="true" /> Добавить ревизию
          </Button>
        ) : null}
      </div>

      {isPending ? (
        <CardSkeleton count={6} />
      ) : isError ? (
        <RegistryError
          error={error}
          fallbackTitle="Не удалось загрузить ревизии"
          onRetry={() => {
            void refetch()
          }}
        />
      ) : count === 0 ? (
        <EmptyState
          icon={<FileClock />}
          title="Ревизий пока нет"
          hint={
            allowWrite
              ? "Добавьте первую ревизию документа: укажите версию, дату и источник."
              : "Добавлять ревизии могут ГИП, руководитель группы, руководитель организации и администратор."
          }
          action={
            allowWrite ? (
              <Button onClick={openCreate}>Добавить ревизию</Button>
            ) : undefined
          }
        />
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
          {rows.map((revision) => (
            <RevisionCard
              key={revision.id}
              revision={revision}
              openTo={`/projects/${projectId}/documents/${docId}/revisions/${revision.id}`}
              onDelete={
                allowWrite
                  ? (id) => {
                      const target = rows.find((item) => item.id === id)
                      if (target) setDeleteTarget(target)
                    }
                  : undefined
              }
              deleting={
                deleteMutation.isPending && deleteMutation.variables === revision.id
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
            <DialogTitle>Добавить ревизию</DialogTitle>
            <DialogDescription>
              Заполните поля ревизии. Обязателен номер версии.
            </DialogDescription>
          </DialogHeader>
          <RevisionForm
            key="new"
            onSubmit={handleCreate}
            onCancel={closeForm}
            isPending={saving}
            serverError={formError}
            fieldErrors={fieldErrors}
          />
        </DialogContent>
      </Dialog>

      <ConfirmDialog
        open={deleteTarget !== null}
        title={
          deleteTarget
            ? `Удалить ревизию v${deleteTarget.version}?`
            : "Удалить ревизию?"
        }
        description="Ревизия исчезнет из списка вместе с её изменениями и решениями. Действие необратимо."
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
