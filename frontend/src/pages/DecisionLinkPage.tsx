import { useState } from "react"
import { useParams, Link } from "react-router-dom"
import { ArrowLeft, Link as LinkIcon, Plus } from "lucide-react"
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
  useDecisionLinks,
  useCreateDecisionLink,
  useDeleteDecisionLink,
} from "@/hooks/useDecisionLinks"
import { useDecisions } from "@/hooks/useDecisions"
import { DecisionLinkCard } from "@/components/DecisionLinkCard"
import {
  DecisionLinkForm,
  type DecisionLinkFormField,
} from "@/components/DecisionLinkForm"
import {
  type DecisionLink,
  type DecisionLinkCreate,
} from "@/api/decisionLinkApi"
import { API_ERROR_MESSAGES, toApiError } from "@/lib/apiError"
import { canWrite } from "@/lib/permissions"

const DECISION_LINK_FORM_FIELDS: DecisionLinkFormField[] = [
  "from_decision_id",
  "to_decision_id",
  "link_type",
]

export function DecisionLinkPage() {
  const { id: projectId } = useParams<{ id: string }>()
  const toast = useToast()
  const { user } = useAuth()
  // OBSERVER не видит действий записи (ТЗ §5.4, §6.6, §8.6).
  const allowWrite = canWrite(user?.role)

  const [showForm, setShowForm] = useState(false)
  const [deleteTarget, setDeleteTarget] = useState<DecisionLink | null>(null)
  const [formError, setFormError] = useState<string | null>(null)
  const [fieldErrors, setFieldErrors] = useState<
    Partial<Record<DecisionLinkFormField, string>>
  >({})
  const [saving, setSaving] = useState(false)

  const {
    data: links,
    isPending: linksPending,
    isError: linksError,
    error: linksErrorObj,
    refetch: refetchLinks,
  } = useDecisionLinks(projectId!)
  const { data: decisions } = useDecisions(projectId!)
  const { data: project } = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => projectsApi.getById(projectId!),
    enabled: !!projectId,
  })
  const createMutation = useCreateDecisionLink(projectId!)
  const deleteMutation = useDeleteDecisionLink(projectId!)

  const rows = links ?? []
  const count = rows.length
  const decisionCount = decisions?.length ?? 0
  const canLink = decisionCount >= 2

  // Build decision ID → formulation map for card display
  const decisionMap = new Map<string, string>()
  decisions?.forEach((d) => {
    decisionMap.set(d.id, d.formulation)
  })

  const errorMessage = (err: unknown): string => {
    const apiErr = toApiError(err)
    if (apiErr.detail) return apiErr.detail
    if (apiErr.status === 403) return API_ERROR_MESSAGES.forbidden
    if (apiErr.status === 404) return API_ERROR_MESSAGES.notFound
    return API_ERROR_MESSAGES.unknown
  }

  const applyFormError = (err: unknown) => {
    const apiErr = toApiError(err)

    if (apiErr.status === 422) {
      const next: Partial<Record<DecisionLinkFormField, string>> = {}
      const unknown: string[] = []
      for (const issue of apiErr.fields) {
        if (
          DECISION_LINK_FORM_FIELDS.includes(issue.field as DecisionLinkFormField)
        ) {
          next[issue.field as DecisionLinkFormField] =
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
      toast.error("Связь не создана", message)
      return
    }

    const message = errorMessage(err)
    setFormError(message)
    toast.error("Связь не создана", message)
  }

  const openForm = () => {
    setFormError(null)
    setFieldErrors({})
    setShowForm(true)
  }

  const closeForm = () => {
    setShowForm(false)
    setFormError(null)
    setFieldErrors({})
  }

  const handleCreate = async (data: DecisionLinkCreate) => {
    if (saving) return
    setSaving(true)
    setFormError(null)
    setFieldErrors({})

    try {
      const created = await createMutation.mutateAsync(data)
      const from = decisionMap.get(created.from_decision_id)
      const to = decisionMap.get(created.to_decision_id)
      toast.success(
        "Связь создана",
        from || to ? `«${from ?? "Решение"}» → «${to ?? "Решение"}»` : undefined,
      )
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
      const from = decisionMap.get(target.from_decision_id)
      const to = decisionMap.get(target.to_decision_id)
      toast.success(
        "Связь удалена",
        from || to ? `«${from ?? "Решение"}» → «${to ?? "Решение"}»` : undefined,
      )
    } catch (err) {
      toast.error("Связь не удалена", errorMessage(err))
    } finally {
      setDeleteTarget(null)
    }
  }

  const targetFrom = deleteTarget
    ? decisionMap.get(deleteTarget.from_decision_id)
    : undefined
  const targetTo = deleteTarget
    ? decisionMap.get(deleteTarget.to_decision_id)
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
              Связи решений{project ? ` — ${project.name}` : ""}
            </h1>
            {!linksPending && !linksError ? (
              <span
                className="text-body tabular-nums text-muted-foreground"
                aria-label={`Всего связей: ${count}`}
              >
                {count}
              </span>
            ) : null}
          </div>
        </div>
        {allowWrite && canLink ? (
          <Button onClick={openForm}>
            <Plus aria-hidden="true" /> Добавить связь
          </Button>
        ) : null}
      </div>

      {linksPending ? (
        <CardSkeleton count={6} />
      ) : linksError ? (
        <RegistryError
          error={linksErrorObj}
          fallbackTitle="Не удалось загрузить связи решений"
          onRetry={() => {
            void refetchLinks()
          }}
        />
      ) : count === 0 ? (
        <EmptyState
          icon={<LinkIcon />}
          title="Связей пока нет"
          hint={
            canLink
              ? "Свяжите решения проекта — последовательно, параллельно или вложенно."
              : "Связи создаются между двумя решениями проекта. Сначала добавьте решения — затем вернитесь сюда."
          }
          action={
            allowWrite ? (
              canLink ? (
                <Button onClick={openForm}>Добавить связь</Button>
              ) : (
                <Link
                  to={`/projects/${projectId}/decisions`}
                  className={buttonVariants({ variant: "outline" })}
                >
                  К решениям
                </Link>
              )
            ) : undefined
          }
        />
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
          {rows.map((link) => (
            <DecisionLinkCard
              key={link.id}
              link={link}
              fromFormulation={decisionMap.get(link.from_decision_id)}
              toFormulation={decisionMap.get(link.to_decision_id)}
              canWrite={allowWrite}
              onDelete={() => {
                setDeleteTarget(link)
              }}
              deleting={
                deleteMutation.isPending && deleteMutation.variables === link.id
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
            <DialogTitle>Добавить связь</DialogTitle>
            <DialogDescription>
              Выберите два разных решения и тип связи между ними.
            </DialogDescription>
          </DialogHeader>
          <DecisionLinkForm
            decisions={decisions ?? []}
            onSubmit={handleCreate}
            onCancel={closeForm}
            submitting={saving}
            serverError={formError}
            fieldErrors={fieldErrors}
          />
        </DialogContent>
      </Dialog>

      <ConfirmDialog
        open={deleteTarget !== null}
        title={
          targetFrom || targetTo
            ? `Удалить связь „${targetFrom ?? "Решение"}“ → „${targetTo ?? "Решение"}“?`
            : "Удалить связь?"
        }
        description="Связь исчезнет из списка связей решений. Действие необратимо."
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
