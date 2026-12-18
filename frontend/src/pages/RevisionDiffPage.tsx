import { useState } from "react"
import { useParams, Link } from "react-router-dom"
import { ArrowLeft } from "lucide-react"
import { useQuery } from "@tanstack/react-query"
import { documentsApi } from "@/api/documentsApi"
import {
  type Change,
  type RevisionDecisionCreate,
  type StopFlagCreate,
} from "@/api/revisionApi"
import { buttonVariants } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { CardSkeleton } from "@/components/CardSkeleton"
import { RegistryError } from "@/components/RegistryError"
import { useToast } from "@/components/ToastHost"
import { useAuth } from "@/auth/AuthContext"
import {
  useRevision,
  useChanges,
  useCreateDecision,
  useCreateStopFlag,
} from "@/hooks/useRevisions"
import { RevisionCard } from "@/components/RevisionCard"
import { RevisionDiffView } from "@/components/RevisionDiffView"
import {
  RevisionDecisionForm,
  type RevisionDecisionFormField,
} from "@/components/RevisionDecisionForm"
import { StopFlagList } from "@/components/StopFlagList"
import { API_ERROR_MESSAGES, toApiError } from "@/lib/apiError"
import { canWrite } from "@/lib/permissions"

const DECISION_FORM_FIELDS: RevisionDecisionFormField[] = [
  "decision",
  "deadline",
]

export function RevisionDiffPage() {
  const { id: projectId, docId, revisionId } = useParams<{
    id: string
    docId: string
    revisionId: string
  }>()
  const toast = useToast()
  const { user } = useAuth()
  // OBSERVER не видит действий записи (ТЗ §5.4, §6.7, §8.6).
  const allowWrite = canWrite(user?.role)

  const [showDecisionForm, setShowDecisionForm] = useState(false)
  const [selectedChange, setSelectedChange] = useState<Change | null>(null)
  const [decisionError, setDecisionError] = useState<string | null>(null)
  const [decisionFieldErrors, setDecisionFieldErrors] = useState<
    Partial<Record<RevisionDecisionFormField, string>>
  >({})
  const [deciding, setDeciding] = useState(false)

  const {
    data: revision,
    isPending: revisionPending,
    isError: revisionIsError,
    error: revisionError,
    refetch: refetchRevision,
  } = useRevision(revisionId!)
  const {
    data: changes,
    isPending: changesPending,
    isError: changesIsError,
    error: changesError,
    refetch: refetchChanges,
  } = useChanges(revisionId!)
  const { data: document } = useQuery({
    queryKey: ["document", docId],
    queryFn: () => documentsApi.getById(docId!),
    enabled: !!docId,
  })
  const createDecisionMutation = useCreateDecision()
  const createStopFlagMutation = useCreateStopFlag(revisionId!)

  const errorMessage = (err: unknown): string => {
    const apiErr = toApiError(err)
    if (apiErr.detail) return apiErr.detail
    if (apiErr.status === 403) return API_ERROR_MESSAGES.forbidden
    if (apiErr.status === 404) return API_ERROR_MESSAGES.notFound
    return API_ERROR_MESSAGES.unknown
  }

  const handleDecideChange = (change: Change) => {
    setSelectedChange(change)
    setDecisionError(null)
    setDecisionFieldErrors({})
    setShowDecisionForm(true)
  }

  const closeDecisionForm = () => {
    setShowDecisionForm(false)
    setSelectedChange(null)
    setDecisionError(null)
    setDecisionFieldErrors({})
  }

  const applyDecisionError = (err: unknown) => {
    const apiErr = toApiError(err)

    if (apiErr.status === 422) {
      const next: Partial<Record<RevisionDecisionFormField, string>> = {}
      const unknown: string[] = []
      for (const issue of apiErr.fields) {
        if (DECISION_FORM_FIELDS.includes(issue.field as RevisionDecisionFormField)) {
          next[issue.field as RevisionDecisionFormField] =
            issue.message || "Проверьте значение поля"
        } else if (issue.message) {
          unknown.push(issue.message)
        }
      }
      setDecisionFieldErrors(next)
      const message = API_ERROR_MESSAGES.validation
      setDecisionError(
        unknown.length > 0 ? `${message}: ${unknown.join("; ")}` : message,
      )
      toast.error("Решение не сохранено", message)
      return
    }

    const message = errorMessage(err)
    setDecisionError(message)
    toast.error("Решение не сохранено", message)
  }

  const handleDecisionSubmit = async (payload: RevisionDecisionCreate) => {
    if (!selectedChange || deciding) return
    setDeciding(true)
    setDecisionError(null)
    setDecisionFieldErrors({})

    try {
      await createDecisionMutation.mutateAsync({
        changeId: selectedChange.id,
        payload,
      })
      toast.success(
        "Решение по изменению сохранено",
        `Поле: ${selectedChange.field}`,
      )
      closeDecisionForm()
    } catch (err) {
      applyDecisionError(err)
    } finally {
      setDeciding(false)
    }
  }

  const handleStopFlag = async (payload: StopFlagCreate) => {
    if (createStopFlagMutation.isPending) return
    try {
      await createStopFlagMutation.mutateAsync(payload)
      toast.success("Стоп-сигнал добавлен", "Ревизия помечена стоп-флагом")
    } catch (err) {
      toast.error("Стоп-сигнал не добавлен", errorMessage(err))
    }
  }

  return (
    <div>
      <div className="mb-1 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <Link
            to={`/projects/${projectId}/documents/${docId}/revisions`}
            aria-label="Назад к ревизиям"
            className={buttonVariants({ variant: "ghost", size: "icon" })}
          >
            <ArrowLeft aria-hidden="true" />
          </Link>
          <h1 className="text-display tabular-nums">
            Ревизия{revision ? ` v${revision.version}` : ""}
            {document ? ` — ${document.document_name}` : ""}
          </h1>
        </div>
      </div>
      <p className="mb-4 text-second text-muted-foreground">
        Просмотр изменений «было/стало» и решений по ним.
      </p>

      {revisionIsError ? (
        <RegistryError
          error={revisionError}
          fallbackTitle="Не удалось загрузить ревизию"
          onRetry={() => {
            void refetchRevision()
          }}
        />
      ) : revisionPending ? (
        <CardSkeleton count={1} />
      ) : revision ? (
        <div className="space-y-6">
          <RevisionCard revision={revision} />

          {changesIsError ? (
            <RegistryError
              error={changesError}
              fallbackTitle="Не удалось загрузить изменения ревизии"
              onRetry={() => {
                void refetchChanges()
              }}
            />
          ) : (
            <RevisionDiffView
              changes={changes ?? []}
              isLoading={changesPending}
              onDecideChange={allowWrite ? handleDecideChange : undefined}
            />
          )}

          {allowWrite ? (
            <StopFlagList
              onStopFlag={handleStopFlag}
              isPending={createStopFlagMutation.isPending}
            />
          ) : (
            <p className="text-caption text-muted-foreground">
              Решения по изменениям и стоп-сигналы доступны ГИП, руководителю
              группы, руководителю организации и администратору.
            </p>
          )}
        </div>
      ) : null}

      <Dialog
        open={showDecisionForm}
        onOpenChange={(open) => {
          if (open) return
          if (deciding) return
          closeDecisionForm()
        }}
      >
        <DialogContent className="max-h-[85vh] overflow-y-auto sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>Принять решение по изменению</DialogTitle>
            <DialogDescription>
              Решение фиксируется за изменением и остаётся в журнале ревизии.
            </DialogDescription>
          </DialogHeader>
          {selectedChange ? (
            <RevisionDecisionForm
              key={selectedChange.id}
              change={selectedChange}
              onSubmit={handleDecisionSubmit}
              onCancel={closeDecisionForm}
              isPending={deciding}
              serverError={decisionError}
              fieldErrors={decisionFieldErrors}
            />
          ) : null}
        </DialogContent>
      </Dialog>
    </div>
  )
}
