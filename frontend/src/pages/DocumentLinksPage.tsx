import { useState } from "react"
import { Link, useParams } from "react-router-dom"
import { ArrowLeft, Link as LinkIcon, Plus } from "lucide-react"
import { type DocumentLinkType } from "@/api/documentEnums"
import { Button, buttonVariants } from "@/components/ui/button"
import { CardSkeleton } from "@/components/CardSkeleton"
import { ConfirmDialog } from "@/components/ConfirmDialog"
import { EmptyState } from "@/components/EmptyState"
import { LinkCard } from "@/components/LinkCard"
import { LinkForm } from "@/components/LinkForm"
import { RegistryError } from "@/components/RegistryError"
import { useToast } from "@/components/ToastHost"
import { useAuth } from "@/auth/AuthContext"
import { useDocument, useDocumentsByProject } from "@/hooks/useDocuments"
import {
  useCreateDocumentLink,
  useDeleteDocumentLink,
  useDocumentLinks,
  useIncomingDocumentLinks,
} from "@/hooks/useDocumentLinks"
import { API_ERROR_MESSAGES, toApiError } from "@/lib/apiError"
import { canWrite } from "@/lib/permissions"

export function DocumentLinksPage() {
  const { id: projectId, docId } = useParams<{ id: string; docId: string }>()
  const toast = useToast()
  const { user } = useAuth()
  // OBSERVER не видит действий записи (ТЗ §5.4, §6.7, §8.6).
  const allowWrite = canWrite(user?.role)

  const [showForm, setShowForm] = useState(false)
  const [deleteTarget, setDeleteTarget] = useState<{
    id: string
    name: string | null
  } | null>(null)

  const {
    data: document,
    isPending: documentPending,
    isError: documentError,
    error: documentErrorData,
    refetch: refetchDocument,
  } = useDocument(docId!)
  const {
    data: documents,
    isPending: documentsPending,
    isError: documentsError,
    error: documentsErrorData,
    refetch: refetchDocuments,
  } = useDocumentsByProject(projectId!)
  const {
    data: outgoing,
    isPending: outgoingPending,
    isError: outgoingError,
    error: outgoingErrorData,
    refetch: refetchOutgoing,
  } = useDocumentLinks(docId!)
  const {
    data: incoming,
    isPending: incomingPending,
    isError: incomingError,
    error: incomingErrorData,
    refetch: refetchIncoming,
  } = useIncomingDocumentLinks(docId!)
  const createMutation = useCreateDocumentLink(docId!)
  const deleteMutation = useDeleteDocumentLink(docId!)

  // Lookup map для имён документов
  const docMap = documents
    ? Object.fromEntries(documents.map((d) => [d.id, d]))
    : {}
  const sortedOutgoing = [...(outgoing ?? [])].sort(
    (a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime(),
  )
  const sortedIncoming = [...(incoming ?? [])].sort(
    (a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime(),
  )
  const listsPending = documentsPending || outgoingPending || incomingPending
  const listsError = outgoingError || incomingError || documentsError
  const listsErrorData = outgoingError
    ? outgoingErrorData
    : incomingError
      ? incomingErrorData
      : documentsErrorData
  const bothEmpty =
    !listsPending &&
    !listsError &&
    sortedOutgoing.length === 0 &&
    sortedIncoming.length === 0

  const errorMessage = (err: unknown): string => {
    const apiErr = toApiError(err)
    if (apiErr.detail) return apiErr.detail
    if (apiErr.status === 403) return API_ERROR_MESSAGES.forbidden
    if (apiErr.status === 404) return API_ERROR_MESSAGES.notFound
    return API_ERROR_MESSAGES.unknown
  }

  const handleFormSubmit = async (payload: {
    target_document_id: string
    link_type: DocumentLinkType
  }) => {
    try {
      await createMutation.mutateAsync(payload)
      const target = docMap[payload.target_document_id]
      toast.success("Связь создана", target ? `«${target.document_name}»` : undefined)
      setShowForm(false)
    } catch (err) {
      toast.error("Связь не создана", errorMessage(err))
    }
  }

  const openDelete = (linkId: string) => {
    const outgoingLink = (outgoing ?? []).find((link) => link.id === linkId)
    const incomingLink = (incoming ?? []).find((link) => link.id === linkId)
    const otherId = outgoingLink
      ? outgoingLink.target_document_id
      : incomingLink
        ? incomingLink.source_document_id
        : null
    const other = otherId ? docMap[otherId] : undefined
    setDeleteTarget({ id: linkId, name: other?.document_name ?? null })
  }

  // Удаление — через Dialog с именем объекта (ТЗ §7.4, Спека §4.6).
  const confirmDelete = async () => {
    const target = deleteTarget
    if (!target || deleteMutation.isPending) return
    try {
      await deleteMutation.mutateAsync(target.id)
      toast.success("Связь удалена", target.name ? `«${target.name}»` : undefined)
    } catch (err) {
      toast.error("Связь не удалена", errorMessage(err))
    } finally {
      setDeleteTarget(null)
    }
  }

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <Link
            to={`/projects/${projectId}/documents/${docId}/edit`}
            aria-label="Назад к документу"
            className={buttonVariants({ variant: "ghost", size: "icon" })}
          >
            <ArrowLeft aria-hidden="true" />
          </Link>
          <h1 className="text-display">
            {document ? `Связи — ${document.document_name}` : "Связи документа"}
          </h1>
        </div>
        {allowWrite && !showForm ? (
          <Button onClick={() => setShowForm(true)}>
            <Plus aria-hidden="true" /> Добавить связь
          </Button>
        ) : null}
      </div>

      {showForm && allowWrite ? (
        <div className="mb-4">
          <LinkForm
            key="new"
            projectId={projectId!}
            currentDocumentId={docId!}
            onSubmit={handleFormSubmit}
            onCancel={() => setShowForm(false)}
            isPending={createMutation.isPending}
          />
        </div>
      ) : null}

      {documentPending ? (
        <CardSkeleton count={3} />
      ) : documentError ? (
        <RegistryError
          error={documentErrorData}
          fallbackTitle="Не удалось загрузить документ"
          onRetry={() => {
            void refetchDocument()
          }}
        />
      ) : listsPending ? (
        <CardSkeleton count={3} />
      ) : listsError ? (
        <RegistryError
          error={listsErrorData}
          fallbackTitle="Не удалось загрузить связи"
          onRetry={() => {
            void refetchOutgoing()
            void refetchIncoming()
            void refetchDocuments()
          }}
        />
      ) : bothEmpty ? (
        showForm ? null : (
          <EmptyState
            icon={<LinkIcon />}
            title="Связей пока нет"
            hint={
              allowWrite
                ? "Свяжите документ с другим документом проекта — приложением, ссылкой или заменой."
                : "Связи появятся, когда их добавит ГИП, руководитель группы или руководитель организации."
            }
            action={
              allowWrite ? (
                <Button onClick={() => setShowForm(true)}>Добавить связь</Button>
              ) : undefined
            }
          />
        )
      ) : (
        <div className="space-y-6">
          <section aria-labelledby="outgoing-links-heading">
            <div className="mb-3 flex flex-wrap items-baseline gap-2">
              <h2 id="outgoing-links-heading" className="text-heading">
                Исходящие связи
              </h2>
              <span
                className="text-body tabular-nums text-muted-foreground"
                aria-label={`Исходящих связей: ${sortedOutgoing.length}`}
              >
                {sortedOutgoing.length}
              </span>
            </div>
            {sortedOutgoing.length === 0 ? (
              <EmptyState
                title="Исходящих связей нет"
                hint="Документ пока не связан с другими документами проекта."
              />
            ) : (
              <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
                {sortedOutgoing.map((link) => (
                  <LinkCard
                    key={link.id}
                    link={link}
                    direction="outgoing"
                    targetDocument={docMap[link.target_document_id]}
                    onDelete={allowWrite ? openDelete : undefined}
                  />
                ))}
              </div>
            )}
          </section>

          <section aria-labelledby="incoming-links-heading">
            <div className="mb-3 flex flex-wrap items-baseline gap-2">
              <h2 id="incoming-links-heading" className="text-heading">
                Входящие связи
              </h2>
              <span
                className="text-body tabular-nums text-muted-foreground"
                aria-label={`Входящих связей: ${sortedIncoming.length}`}
              >
                {sortedIncoming.length}
              </span>
            </div>
            {sortedIncoming.length === 0 ? (
              <EmptyState
                title="Входящих связей нет"
                hint="На этот документ пока не ссылаются другие документы проекта."
              />
            ) : (
              <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
                {sortedIncoming.map((link) => (
                  <LinkCard
                    key={link.id}
                    link={link}
                    direction="incoming"
                    sourceDocument={docMap[link.source_document_id]}
                    onDelete={allowWrite ? openDelete : undefined}
                  />
                ))}
              </div>
            )}
          </section>
        </div>
      )}

      <ConfirmDialog
        open={deleteTarget !== null}
        title={
          deleteTarget?.name
            ? `Удалить связь с документом „${deleteTarget.name}“?`
            : "Удалить связь?"
        }
        description="Связь исчезнет из списков обоих документов. Действие необратимо."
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
