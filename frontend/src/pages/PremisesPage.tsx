import { useState } from "react"
import { useParams, Link } from "react-router-dom"
import { ArrowLeft, FileText, Plus } from "lucide-react"
import { useQuery, useQueryClient } from "@tanstack/react-query"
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
import { EmptyState } from "@/components/EmptyState"
import { ErrorState } from "@/components/ErrorState"
import { useToast } from "@/components/ToastHost"
import {
  usePremises,
  useCreatePremise,
  useDeletePremise,
  useAcknowledgePremise,
} from "@/hooks/usePremises"
import { PremiseCard } from "@/components/PremiseCard"
import {
  PremiseForm,
  type PremiseFormField,
} from "@/components/PremiseForm"
import {
  type Premise,
  type PremiseCreate,
  type PremiseUpdate,
} from "@/api/premiseApi"
import { premiseApi } from "@/api/premiseApi"
import { API_ERROR_MESSAGES, toApiError } from "@/lib/apiError"

const PREMISE_FORM_FIELDS: PremiseFormField[] = [
  "category",
  "name",
  "source",
  "date",
  "actual",
  "mandatory",
  "link",
  "valid_until",
  "data",
  "field_schema",
]

export function PremisesPage() {
  const { id: projectId } = useParams<{ id: string }>()
  const queryClient = useQueryClient()
  const toast = useToast()

  const [showForm, setShowForm] = useState(false)
  const [editingId, setEditingId] = useState<string | null>(null)
  const [formError, setFormError] = useState<string | null>(null)
  const [fieldErrors, setFieldErrors] = useState<
    Partial<Record<PremiseFormField, string>>
  >({})
  const [saving, setSaving] = useState(false)

  const { data, isPending, isError, error, refetch } = usePremises(projectId!)
  const { data: project } = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => projectsApi.getById(projectId!),
    enabled: !!projectId,
  })
  const createMutation = useCreatePremise(projectId!)
  const deleteMutation = useDeletePremise(projectId!)
  const acknowledgeMutation = useAcknowledgePremise(projectId!)

  const rows = data ?? []
  const count = rows.length

  const resetFormState = () => {
    setFormError(null)
    setFieldErrors({})
  }

  const openCreate = () => {
    setEditingId(null)
    resetFormState()
    setShowForm(true)
  }

  const openEdit = (premise: Premise) => {
    setEditingId(premise.id)
    resetFormState()
    setShowForm(true)
  }

  const closeForm = () => {
    setShowForm(false)
    setEditingId(null)
    resetFormState()
  }

  const editErrorMessage = (err: unknown): string => {
    const apiErr = toApiError(err)
    if (apiErr.detail) return apiErr.detail
    if (apiErr.status === 403) return API_ERROR_MESSAGES.forbidden
    if (apiErr.status === 404) return API_ERROR_MESSAGES.notFound
    return API_ERROR_MESSAGES.unknown
  }

  const applyFormError = (err: unknown) => {
    const apiErr = toApiError(err)

    if (apiErr.status === 422) {
      const next: Partial<Record<PremiseFormField, string>> = {}
      const unknown: string[] = []
      for (const issue of apiErr.fields) {
        if (PREMISE_FORM_FIELDS.includes(issue.field as PremiseFormField)) {
          next[issue.field as PremiseFormField] =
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
      toast.error("Вводная не сохранена", message)
      return
    }

    const message = editErrorMessage(err)
    setFormError(message)
    toast.error("Вводная не сохранена", message)
  }

  const handleSubmit = async (payload: PremiseCreate | PremiseUpdate) => {
    if (saving) return
    setSaving(true)
    setFormError(null)
    setFieldErrors({})

    try {
      if (editingId) {
        // PATCH вводной; список реестра обновляем инвалидацией (хук обновления
        // инвалидирует только карточку, поэтому реестр — здесь).
        const updated = await premiseApi.updatePremise(
          editingId,
          payload as PremiseUpdate,
        )
        await queryClient.invalidateQueries({ queryKey: ["premises", projectId] })
        await queryClient.invalidateQueries({ queryKey: ["premise", editingId] })
        toast.success("Вводная обновлена", `«${updated.name}»`)
      } else {
        const created = await createMutation.mutateAsync(
          payload as PremiseCreate,
        )
        toast.success("Вводная создана", `«${created.name}»`)
      }
      closeForm()
    } catch (err) {
      applyFormError(err)
    } finally {
      setSaving(false)
    }
  }

  const handleDelete = async (id: string) => {
    if (deleteMutation.isPending) return
    if (!window.confirm("Удалить эту вводную?")) return
    try {
      await deleteMutation.mutateAsync(id)
      toast.success("Вводная удалена")
      if (editingId === id) closeForm()
    } catch (err) {
      toast.error("Вводная не удалена", editErrorMessage(err))
    }
  }

  // Ознакомление с изменением: notified=true, цели выходят из «изменено молча».
  const handleAcknowledge = async (id: string) => {
    if (acknowledgeMutation.isPending) return
    try {
      await acknowledgeMutation.mutateAsync(id)
      toast.success(
        "Изменение подтверждено",
        "Зависимые цели выйдут из состояния «изменено молча»",
      )
    } catch (err) {
      toast.error("Не удалось подтвердить изменение", editErrorMessage(err))
    }
  }

  const editingPremise = editingId
    ? rows.find((premise) => premise.id === editingId)
    : undefined
  const formInitialData: PremiseUpdate | undefined = editingPremise
    ? {
        category: editingPremise.category,
        name: editingPremise.name,
        source: editingPremise.source,
        date: editingPremise.date,
        actual: editingPremise.actual,
        mandatory: editingPremise.mandatory,
        link: editingPremise.link,
        valid_until: editingPremise.valid_until,
        data: editingPremise.data,
        field_schema: editingPremise.schema,
      }
    : undefined

  const listError = isError ? toApiError(error) : null
  const errorDetail = listError
    ? [
        listError.status ? `Код ${listError.status}` : null,
        listError.detail,
      ]
        .filter(Boolean)
        .join(": ")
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
              Вводные{project ? ` — ${project.name}` : ""}
            </h1>
            {!isPending && !isError ? (
              <span
                className="text-body tabular-nums text-muted-foreground"
                aria-label={`Всего вводных: ${count}`}
              >
                {count}
              </span>
            ) : null}
          </div>
        </div>
        <Button onClick={openCreate}>
          <Plus aria-hidden="true" /> Добавить вводную
        </Button>
      </div>

      {isPending ? (
        <CardSkeleton count={6} />
      ) : isError ? (
        <ErrorState
          message="Не удалось загрузить вводные"
          detail={errorDetail}
          onRetry={() => {
            void refetch()
          }}
        />
      ) : count === 0 ? (
        <EmptyState
          icon={<FileText />}
          title="Вводных пока нет"
          hint="Добавьте договор, ТЗ или исходные данные — по ним система проверит цели проекта."
          action={<Button onClick={openCreate}>Добавить вводную</Button>}
        />
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
          {rows.map((premise) => (
            <PremiseCard
              key={premise.id}
              premise={premise}
              onEdit={openEdit}
              onDelete={(id) => {
                void handleDelete(id)
              }}
              onAcknowledge={(id) => {
                void handleAcknowledge(id)
              }}
              acknowledging={
                acknowledgeMutation.isPending &&
                acknowledgeMutation.variables === premise.id
              }
              deleting={
                deleteMutation.isPending &&
                deleteMutation.variables === premise.id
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
              {editingId ? "Редактировать вводную" : "Добавить вводную"}
            </DialogTitle>
            <DialogDescription>
              {editingId
                ? "Измените поля вводной и сохраните."
                : "Заполните поля вводной. Обязательны категория и название."}
            </DialogDescription>
          </DialogHeader>
          <PremiseForm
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
    </div>
  )
}
