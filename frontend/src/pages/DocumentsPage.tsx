import { useState } from "react"
import { Link, useParams } from "react-router-dom"
import { useQuery } from "@tanstack/react-query"
import { ArrowLeft, FileText, Filter, Plus } from "lucide-react"
import { projectsApi } from "@/api/projectsApi"
import { type Document } from "@/api/documentsApi"
import { type LifecycleStatus } from "@/api/documentEnums"
import { Button, buttonVariants } from "@/components/ui/button"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { ConfirmDialog } from "@/components/ConfirmDialog"
import { DocumentCard } from "@/components/DocumentCard"
import { EmptyState } from "@/components/EmptyState"
import { RegistryError } from "@/components/RegistryError"
import { RegistrySkeleton } from "@/components/RegistrySkeleton"
import { useToast } from "@/components/ToastHost"
import { useAuth } from "@/auth/AuthContext"
import { useDocumentsByProject, useDeleteDocument } from "@/hooks/useDocuments"
import { useDocumentTypes } from "@/hooks/useDocumentTypes"
import { API_ERROR_MESSAGES, toApiError } from "@/lib/apiError"
import { canWrite } from "@/lib/permissions"

/** Значение Select «Все»: Radix Select не допускает пункт с пустой строкой. */
const ALL_STATUSES = "all" as const

const LIFECYCLE_OPTIONS: {
  value: LifecycleStatus | typeof ALL_STATUSES
  label: string
}[] = [
  { value: ALL_STATUSES, label: "Все" },
  { value: "DRAFT", label: "Черновик" },
  { value: "IN_REVIEW", label: "На рассмотрении" },
  { value: "NORMOCONTROL", label: "Нормоконтроль" },
  { value: "APPROVED", label: "Согласован" },
  { value: "ARCHIVED", label: "Архив" },
  { value: "ANNULLED", label: "Аннулирован" },
  { value: "REPLACED", label: "Заменён" },
]

export function DocumentsPage() {
  const { id: projectId } = useParams<{ id: string }>()
  const toast = useToast()
  const { user } = useAuth()
  // OBSERVER не видит действий записи (ТЗ §5.4, §6.7, §8.6).
  const allowWrite = canWrite(user?.role)

  const [lifecycleStatus, setLifecycleStatus] = useState<
    LifecycleStatus | undefined
  >(undefined)
  const [deleteTarget, setDeleteTarget] = useState<Document | null>(null)

  const {
    data: documents,
    isPending,
    isError,
    error,
    refetch,
  } = useDocumentsByProject(projectId!, lifecycleStatus)
  const { data: documentTypes } = useDocumentTypes()
  const { data: project } = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => projectsApi.getById(projectId!),
    enabled: !!projectId,
  })
  const deleteMutation = useDeleteDocument(projectId!)

  const rows = documents ?? []
  const count = rows.length
  const typeMap = documentTypes
    ? Object.fromEntries(documentTypes.map((t) => [t.id, t]))
    : {}

  const errorMessage = (err: unknown): string => {
    const apiErr = toApiError(err)
    if (apiErr.detail) return apiErr.detail
    if (apiErr.status === 403) return API_ERROR_MESSAGES.forbidden
    if (apiErr.status === 404) return API_ERROR_MESSAGES.notFound
    return API_ERROR_MESSAGES.unknown
  }

  // Удаление — через Dialog с именем объекта (ТЗ §7.4, Спека §4.6).
  const confirmDelete = async () => {
    const target = deleteTarget
    if (!target || deleteMutation.isPending) return
    try {
      await deleteMutation.mutateAsync(target.id)
      toast.success("Документ удалён", `«${target.document_name}»`)
    } catch (err) {
      toast.error("Документ не удалён", errorMessage(err))
    } finally {
      setDeleteTarget(null)
    }
  }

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
          <div className="flex flex-wrap items-baseline gap-2">
            <h1 className="text-display">
              Документы{project ? ` — ${project.name}` : ""}
            </h1>
            {!isPending && !isError ? (
              <span
                className="text-body tabular-nums text-muted-foreground"
                aria-label={
                  lifecycleStatus
                    ? `Документов с выбранным статусом: ${count}`
                    : `Всего документов: ${count}`
                }
              >
                {count}
              </span>
            ) : null}
          </div>
        </div>
        {allowWrite ? (
          <Link
            to={`/projects/${projectId}/documents/new`}
            className={buttonVariants()}
          >
            <Plus aria-hidden="true" /> Добавить документ
          </Link>
        ) : null}
      </div>

      <div className="mb-4 flex flex-wrap items-center gap-2">
        <Filter
          aria-hidden="true"
          className="size-4 text-muted-foreground"
        />
        <Select
          value={lifecycleStatus ?? ALL_STATUSES}
          onValueChange={(v) =>
            setLifecycleStatus(
              v === ALL_STATUSES ? undefined : (v as LifecycleStatus),
            )
          }
        >
          <SelectTrigger
            className="w-[200px]"
            aria-label="Фильтр по статусу документа"
          >
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {LIFECYCLE_OPTIONS.map((opt) => (
              <SelectItem key={opt.value} value={opt.value}>
                {opt.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      {isPending ? (
        <RegistrySkeleton rows={6} cols={4} />
      ) : isError ? (
        <RegistryError
          error={error}
          fallbackTitle="Не удалось загрузить документы"
          onRetry={() => {
            void refetch()
          }}
        />
      ) : count === 0 ? (
        lifecycleStatus ? (
          <EmptyState
            icon={<FileText />}
            title="Документов с таким статусом нет"
            hint="Измените фильтр или добавьте документ проекта."
            action={
              <Button
                variant="outline"
                onClick={() => setLifecycleStatus(undefined)}
              >
                Сбросить фильтр
              </Button>
            }
          />
        ) : (
          <EmptyState
            icon={<FileText />}
            title="Документов пока нет"
            hint={
              allowWrite
                ? "Добавьте первый документ проекта: укажите тип, шифр и наименование."
                : "Добавить документ могут ГИП, руководитель группы, руководитель организации и администратор."
            }
            action={
              allowWrite ? (
                <Link
                  to={`/projects/${projectId}/documents/new`}
                  className={buttonVariants()}
                >
                  Добавить документ
                </Link>
              ) : undefined
            }
          />
        )
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
          {rows.map((doc) => (
            <DocumentCard
              key={doc.id}
              document={doc}
              documentType={typeMap[doc.document_type_id]}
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
        open={deleteTarget !== null}
        title={
          deleteTarget
            ? `Удалить документ „${deleteTarget.document_name}“?`
            : "Удалить документ?"
        }
        description="Документ исчезнет из реестра проекта. Действие необратимо."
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
