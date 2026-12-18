import { useState } from "react"
import { Link, useParams } from "react-router-dom"
import { ArrowLeft, FileText, Plus } from "lucide-react"
import { type DocumentVersion } from "@/api/documentVersionsApi"
import { Button, buttonVariants } from "@/components/ui/button"
import { CardSkeleton } from "@/components/CardSkeleton"
import { ConfirmDialog } from "@/components/ConfirmDialog"
import { EmptyState } from "@/components/EmptyState"
import { RegistryError } from "@/components/RegistryError"
import { VersionCard } from "@/components/VersionCard"
import { VersionForm } from "@/components/VersionForm"
import { useToast } from "@/components/ToastHost"
import { useAuth } from "@/auth/AuthContext"
import { useDocument } from "@/hooks/useDocuments"
import {
  useCreateDocumentVersion,
  useDeleteDocumentVersion,
  useDocumentVersions,
  useSetCurrentDocumentVersion,
} from "@/hooks/useDocumentVersions"
import { API_ERROR_MESSAGES, toApiError } from "@/lib/apiError"
import { canWrite } from "@/lib/permissions"

export function DocumentVersionsPage() {
  const { id: projectId, docId } = useParams<{ id: string; docId: string }>()
  const toast = useToast()
  const { user } = useAuth()
  // OBSERVER не видит действий записи (ТЗ §5.4, §6.7, §8.6).
  const allowWrite = canWrite(user?.role)

  const [showForm, setShowForm] = useState(false)
  const [deleteTarget, setDeleteTarget] = useState<DocumentVersion | null>(null)
  const [setCurrentTarget, setSetCurrentTarget] =
    useState<DocumentVersion | null>(null)

  const {
    data: document,
    isPending: documentPending,
    isError: documentError,
    error: documentErrorData,
    refetch: refetchDocument,
  } = useDocument(docId!)
  const {
    data: versions,
    isPending: versionsPending,
    isError: versionsError,
    error: versionsErrorData,
    refetch: refetchVersions,
  } = useDocumentVersions(docId!)
  const createMutation = useCreateDocumentVersion(docId!)
  const setCurrentMutation = useSetCurrentDocumentVersion(docId!)
  const deleteMutation = useDeleteDocumentVersion(docId!)

  const rows = versions ?? []
  const count = rows.length
  const sortedVersions = [...rows].sort((a, b) => {
    if (a.is_current) return -1
    if (b.is_current) return 1
    return new Date(b.uploaded_at).getTime() - new Date(a.uploaded_at).getTime()
  })

  const errorMessage = (err: unknown): string => {
    const apiErr = toApiError(err)
    if (apiErr.detail) return apiErr.detail
    if (apiErr.status === 403) return API_ERROR_MESSAGES.forbidden
    if (apiErr.status === 404) return API_ERROR_MESSAGES.notFound
    return API_ERROR_MESSAGES.unknown
  }

  const handleFormSubmit = async (payload: {
    version: string
    file: File
    format_archive: string | null
    change_number: number | null
  }) => {
    try {
      const created = await createMutation.mutateAsync(payload)
      toast.success("Версия загружена", `«${created.version}»`)
      setShowForm(false)
    } catch (err) {
      toast.error("Версия не загружена", errorMessage(err))
    }
  }

  // «Сделать текущей» — обратимое действие, но подтверждаем: смена текущей
  // версии меняет то, что видит весь проект.
  const confirmSetCurrent = async () => {
    const target = setCurrentTarget
    if (!target || setCurrentMutation.isPending) return
    try {
      await setCurrentMutation.mutateAsync(target.id)
      toast.success("Текущая версия изменена", `«${target.version}»`)
    } catch (err) {
      toast.error("Не удалось сменить текущую версию", errorMessage(err))
    } finally {
      setSetCurrentTarget(null)
    }
  }

  // Удаление — через Dialog с именем объекта (ТЗ §7.4, Спека §4.6).
  const confirmDelete = async () => {
    const target = deleteTarget
    if (!target || deleteMutation.isPending) return
    try {
      await deleteMutation.mutateAsync(target.id)
      toast.success("Версия удалена", `«${target.version}»`)
    } catch (err) {
      toast.error("Версия не удалена", errorMessage(err))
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
          <div className="flex flex-wrap items-baseline gap-2">
            <h1 className="text-display">
              {document
                ? `Версии — ${document.document_name}`
                : "Версии документа"}
            </h1>
            {!versionsPending && !versionsError ? (
              <span
                className="text-body tabular-nums text-muted-foreground"
                aria-label={`Всего версий: ${count}`}
              >
                {count}
              </span>
            ) : null}
          </div>
        </div>
        {allowWrite && !showForm ? (
          <Button onClick={() => setShowForm(true)}>
            <Plus aria-hidden="true" /> Добавить версию
          </Button>
        ) : null}
      </div>

      {showForm && allowWrite ? (
        <div className="mb-4">
          <VersionForm
            key="new"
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
      ) : versionsPending ? (
        <CardSkeleton count={3} />
      ) : versionsError ? (
        <RegistryError
          error={versionsErrorData}
          fallbackTitle="Не удалось загрузить версии"
          onRetry={() => {
            void refetchVersions()
          }}
        />
      ) : count === 0 ? (
        showForm ? null : (
          <EmptyState
            icon={<FileText />}
            title="Версий пока нет"
            hint={
              allowWrite
                ? "Загрузите первый файл версии — ключ объекта, размер и SHA-256 посчитает сервер."
                : "Версии появятся, когда их загрузит ГИП, руководитель группы или руководитель организации."
            }
            action={
              allowWrite ? (
                <Button onClick={() => setShowForm(true)}>
                  Добавить версию
                </Button>
              ) : undefined
            }
          />
        )
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
          {sortedVersions.map((v) => (
            <VersionCard
              key={v.id}
              version={v}
              isCurrent={v.is_current}
              onSetCurrent={
                allowWrite
                  ? (id) => {
                      const target = rows.find((item) => item.id === id)
                      if (target) setSetCurrentTarget(target)
                    }
                  : undefined
              }
              onDelete={
                allowWrite
                  ? (id) => {
                      const target = rows.find((item) => item.id === id)
                      if (target) setDeleteTarget(target)
                    }
                  : undefined
              }
            />
          ))}
        </div>
      )}

      <ConfirmDialog
        open={setCurrentTarget !== null}
        title={
          setCurrentTarget
            ? `Сделать версию „${setCurrentTarget.version}“ текущей?`
            : "Сделать версию текущей?"
        }
        description="Текущая версия документа изменится для всех участников проекта."
        confirmLabel="Сделать текущей"
        pending={setCurrentMutation.isPending}
        onConfirm={() => {
          void confirmSetCurrent()
        }}
        onCancel={() => {
          if (!setCurrentMutation.isPending) setSetCurrentTarget(null)
        }}
      />

      <ConfirmDialog
        open={deleteTarget !== null}
        title={
          deleteTarget
            ? `Удалить версию „${deleteTarget.version}“?`
            : "Удалить версию?"
        }
        description="Файл версии будет удалён. Действие необратимо."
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
