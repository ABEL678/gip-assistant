import { useState } from "react"
import { useParams, Link, useNavigate } from "react-router-dom"
import { ArrowLeft, Layers, Plus } from "lucide-react"
import { Button, buttonVariants } from "@/components/ui/button"
import { CardSkeleton } from "@/components/CardSkeleton"
import { ConfirmDialog } from "@/components/ConfirmDialog"
import { EmptyState } from "@/components/EmptyState"
import { RegistryError } from "@/components/RegistryError"
import { useToast } from "@/components/ToastHost"
import { useAuth } from "@/auth/AuthContext"
import { useEntityTypes, useDeleteEntityType } from "@/hooks/useEntityTypes"
import { EntityTypeCard } from "@/components/EntityTypeCard"
import { type EntityType } from "@/api/entityApi"
import { API_ERROR_MESSAGES, toApiError } from "@/lib/apiError"
import { canWrite } from "@/lib/permissions"

export function EntityTypesPage() {
  const { id: projectId } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const toast = useToast()
  const { user } = useAuth()
  // OBSERVER не видит действий записи (ТЗ §5.4, §6.8, §8.6).
  const allowWrite = canWrite(user?.role)

  const {
    data,
    isPending,
    isError,
    error,
    refetch,
  } = useEntityTypes(projectId!)
  const deleteMutation = useDeleteEntityType(projectId!)

  const [deleteTarget, setDeleteTarget] = useState<EntityType | null>(null)

  const types = data ?? []
  const count = types.length

  const errorMessage = (err: unknown): string => {
    const apiErr = toApiError(err)
    if (apiErr.detail) return apiErr.detail
    if (apiErr.status === 403) return API_ERROR_MESSAGES.forbidden
    if (apiErr.status === 404) return API_ERROR_MESSAGES.notFound
    return API_ERROR_MESSAGES.unknown
  }

  const openCreate = () => {
    navigate(`/projects/${projectId}/entity-types/new`)
  }

  // Удаление — через Dialog с именем объекта (ТЗ §7.4, Спека §4.6).
  const confirmDelete = async () => {
    const target = deleteTarget
    if (!target || deleteMutation.isPending) return
    try {
      await deleteMutation.mutateAsync(target.id)
      toast.success("Тип сущности удалён", `«${target.name}»`)
    } catch (err) {
      toast.error("Тип сущности не удалён", errorMessage(err))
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
          <div className="flex items-baseline gap-2">
            <h1 className="text-display">Типы сущностей</h1>
            {!isPending && !isError ? (
              <span
                className="text-body tabular-nums text-muted-foreground"
                aria-label={`Всего типов: ${count}`}
              >
                {count}
              </span>
            ) : null}
          </div>
        </div>
        {allowWrite ? (
          <Button onClick={openCreate}>
            <Plus aria-hidden="true" /> Создать тип
          </Button>
        ) : null}
      </div>

      {isPending ? (
        <CardSkeleton count={6} />
      ) : isError ? (
        <RegistryError
          error={error}
          fallbackTitle="Не удалось загрузить типы сущностей"
          onRetry={() => {
            void refetch()
          }}
        />
      ) : count === 0 ? (
        <EmptyState
          icon={<Layers />}
          title="Типов сущностей пока нет"
          hint="Создайте тип — опишите его поля, и он станет таблицей сущностей проекта."
          action={
            allowWrite ? (
              <Button onClick={openCreate}>Создать тип</Button>
            ) : undefined
          }
        />
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
          {types.map((type) => (
            <EntityTypeCard
              key={type.id}
              entityType={type}
              canWrite={allowWrite}
              deleting={
                deleteMutation.isPending &&
                deleteMutation.variables === type.id
              }
              onEdit={(id) =>
                navigate(`/projects/${projectId}/entity-types/${id}/edit`)
              }
              onDelete={(id) => {
                const target = types.find((item) => item.id === id)
                if (target) setDeleteTarget(target)
              }}
            />
          ))}
        </div>
      )}

      <ConfirmDialog
        open={deleteTarget !== null}
        title={
          deleteTarget
            ? `Удалить тип сущности „${deleteTarget.name}“?`
            : "Удалить тип сущности?"
        }
        description="Тип, его поля и все записи этого типа будут удалены. Действие необратимо."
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
