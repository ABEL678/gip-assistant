import { useState } from "react"
import { useParams, useNavigate, Link } from "react-router-dom"
import { useForm } from "react-hook-form"
import { zodResolver } from "@hookform/resolvers/zod"
import { z } from "zod"
import { ArrowLeft } from "lucide-react"
import { Button, buttonVariants } from "@/components/ui/button"
import { Card, CardHeader, CardContent, CardTitle } from "@/components/ui/card"
import { Alert, AlertDescription } from "@/components/ui/alert"
import {
  Form,
  FormControl,
  FormField,
  FormItem,
  FormLabel,
  FormMessage,
} from "@/components/ui/form"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import { CardSkeleton } from "@/components/CardSkeleton"
import { EmptyState } from "@/components/EmptyState"
import { ErrorState } from "@/components/ErrorState"
import { RegistryError } from "@/components/RegistryError"
import { FieldList } from "@/components/FieldList"
import { useToast } from "@/components/ToastHost"
import { useAuth } from "@/auth/AuthContext"
import { useEntityType, useCreateEntityType, useUpdateEntityType } from "@/hooks/useEntityTypes"
import { type EntityType, type FieldDefinition, type EntityTypeSchema } from "@/api/entityApi"
import { API_ERROR_MESSAGES, toApiError } from "@/lib/apiError"
import { canWrite } from "@/lib/permissions"

/**
 * Схема формы типа сущности (Спека §4.3): название обязательно — ограничение
 * API (`name` 1..200, `backend/.../dto/entity_type.py`); остальные поля DTO
 * необязательны. Динамические поля (`schema.fields`) живут отдельным
 * состоянием, чтобы не ломать конструктор полей.
 */
const entityTypeFormSchema = z.object({
  name: z.string().trim().min(1, "Укажите название типа"),
  icon: z.string(),
  color: z.string(),
  description: z.string(),
})

type EntityTypeFormValues = z.infer<typeof entityTypeFormSchema>

/** Поля тела запроса, которые можно адресно подсветить из 422. */
type SimpleFormField = "name" | "icon" | "color" | "description"

const SIMPLE_FORM_FIELDS: SimpleFormField[] = [
  "name",
  "icon",
  "color",
  "description",
]

const emptyValues = (): EntityTypeFormValues => ({
  name: "",
  icon: "📄",
  color: "gray",
  description: "",
})

/** Ошибка запроса → человеческий текст для тоста/баннера. */
function errorMessage(err: unknown): string {
  const apiErr = toApiError(err)
  if (apiErr.detail) return apiErr.detail
  if (apiErr.status === 403) return API_ERROR_MESSAGES.forbidden
  if (apiErr.status === 404) return API_ERROR_MESSAGES.notFound
  return API_ERROR_MESSAGES.unknown
}

interface EntityTypeFormProps {
  projectId: string
  /** Для правки — загруженный тип; для создания — undefined. */
  entityType?: EntityType
  readOnly: boolean
}

/**
 * Форма типа сущности. Монтируется страницей только после загрузки типа
 * (или сразу при создании), поэтому значения берутся из `entityType` при
 * инициализации — синхронизация эффектом не нужна.
 */
function EntityTypeForm({ projectId, entityType, readOnly }: EntityTypeFormProps) {
  const navigate = useNavigate()
  const toast = useToast()
  const listPath = `/projects/${projectId}/entity-types`
  const isEdit = Boolean(entityType)

  const createMutation = useCreateEntityType(projectId)
  const updateMutation = useUpdateEntityType(projectId)

  const [fields, setFields] = useState<FieldDefinition[]>(
    entityType?.schema?.fields ?? [],
  )
  const [formError, setFormError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  const form = useForm<EntityTypeFormValues>({
    resolver: zodResolver(entityTypeFormSchema),
    defaultValues: entityType
      ? {
          name: entityType.name,
          icon: entityType.icon,
          color: entityType.color,
          description: entityType.description ?? "",
        }
      : emptyValues(),
  })

  const applyFormError = (err: unknown, title: string) => {
    const apiErr = toApiError(err)

    // 422: ошибки полей `detail[]` — по именам полей формы (Спека §4.3).
    if (apiErr.status === 422) {
      const unknown: string[] = []
      for (const issue of apiErr.fields) {
        if (SIMPLE_FORM_FIELDS.includes(issue.field as SimpleFormField)) {
          form.setError(issue.field as SimpleFormField, {
            message: issue.message || "Проверьте значение поля",
          })
        } else if (issue.message) {
          // Ошибки вложенной схемы (key/label полей) — общим текстом.
          unknown.push(issue.message)
        }
      }
      const message =
        unknown.length > 0
          ? `${API_ERROR_MESSAGES.validation}: ${unknown.join("; ")}`
          : API_ERROR_MESSAGES.validation
      setFormError(message)
      toast.error(title, message)
      return
    }

    const message = errorMessage(err)
    setFormError(message)
    toast.error(title, message)
  }

  /** Клиентские правила схемы полей: ключи уникальны и непусты (400 сервера). */
  const validateFields = (): string | null => {
    const keys = new Set<string>()
    for (const field of fields) {
      if (!field.key.trim() || !field.label.trim()) {
        return "У каждого поля должны быть ключ (key) и название"
      }
      if (keys.has(field.key)) {
        return `Ключи полей (key) должны быть уникальны — «${field.key}» повторяется`
      }
      keys.add(field.key)
    }
    return null
  }

  const handleSubmit = async (values: EntityTypeFormValues) => {
    if (readOnly || saving) return

    const title = isEdit ? "Тип сущности не сохранён" : "Тип сущности не создан"

    const fieldsIssue = validateFields()
    if (fieldsIssue) {
      setFormError(fieldsIssue)
      toast.error(title, fieldsIssue)
      return
    }

    setSaving(true)
    setFormError(null)

    const payload = {
      name: values.name.trim(),
      icon: values.icon.trim() || "📄",
      color: values.color.trim() || "gray",
      description: values.description.trim() || null,
      schema: { fields } as EntityTypeSchema,
    }

    try {
      if (entityType) {
        const updated = await updateMutation.mutateAsync({
          entityTypeId: entityType.id,
          payload,
        })
        toast.success("Тип сущности обновлён", `«${updated.name}»`)
      } else {
        const created = await createMutation.mutateAsync(payload)
        toast.success("Тип сущности создан", `«${created.name}»`)
      }
      navigate(listPath)
    } catch (err) {
      applyFormError(err, title)
    } finally {
      setSaving(false)
    }
  }

  const busy = saving || form.formState.isSubmitting

  return (
    <Form {...form}>
      <form
        onSubmit={form.handleSubmit(handleSubmit)}
        noValidate
        className="space-y-6"
      >
        {readOnly ? (
          <Alert>
            <AlertDescription>
              Только чтение: ваша роль не позволяет изменять тип сущности.
            </AlertDescription>
          </Alert>
        ) : null}

        {formError ? (
          <Alert variant="destructive">
            <AlertDescription>{formError}</AlertDescription>
          </Alert>
        ) : null}

        <Card>
          <CardHeader>
            <CardTitle>Основные параметры</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <FormField
              control={form.control}
              name="name"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Название (обязательно)</FormLabel>
                  <FormControl>
                    <Input
                      placeholder="Например: Задача"
                      required
                      {...field}
                      disabled={readOnly}
                    />
                  </FormControl>
                  <FormMessage />
                </FormItem>
              )}
            />

            <FormField
              control={form.control}
              name="icon"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Иконка (emoji)</FormLabel>
                  <FormControl>
                    <Input placeholder="📄" {...field} disabled={readOnly} />
                  </FormControl>
                  <FormMessage />
                </FormItem>
              )}
            />

            <FormField
              control={form.control}
              name="color"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Цвет (значение для СОД)</FormLabel>
                  <FormControl>
                    <Input placeholder="gray" {...field} disabled={readOnly} />
                  </FormControl>
                  <FormMessage />
                </FormItem>
              )}
            />

            <FormField
              control={form.control}
              name="description"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Описание</FormLabel>
                  <FormControl>
                    <Textarea
                      placeholder="Описание типа"
                      rows={3}
                      {...field}
                      disabled={readOnly}
                    />
                  </FormControl>
                  <FormMessage />
                </FormItem>
              )}
            />
          </CardContent>
        </Card>

        <FieldList fields={fields} onChange={setFields} readOnly={readOnly} />

        <div className="flex flex-wrap gap-2">
          {readOnly ? (
            <Button type="button" variant="outline" onClick={() => navigate(listPath)}>
              Назад к типам
            </Button>
          ) : (
            <>
              <Button type="submit" disabled={busy}>
                {busy ? "Сохранение…" : "Сохранить"}
              </Button>
              <Button
                type="button"
                variant="outline"
                onClick={() => navigate(listPath)}
                disabled={saving}
              >
                Отмена
              </Button>
            </>
          )}
        </div>
      </form>
    </Form>
  )
}

export function EntityTypeConstructorPage() {
  const { id: projectId, entityTypeId } = useParams<{ id: string; entityTypeId: string }>()
  const { user } = useAuth()
  // OBSERVER не видит действий записи (ТЗ §5.4, §6.8, §8.6).
  const allowWrite = canWrite(user?.role)
  const readOnly = !allowWrite
  const isEdit = Boolean(entityTypeId)
  const listPath = `/projects/${projectId}/entity-types`

  const {
    data: entityType,
    isPending,
    isError,
    error,
    refetch,
  } = useEntityType(isEdit ? entityTypeId! : "")

  const typeMissing = isEdit && !isPending && !isError && !entityType

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-3">
        <Link
          to={listPath}
          aria-label="Назад к типам сущностей"
          className={buttonVariants({ variant: "ghost", size: "icon" })}
        >
          <ArrowLeft aria-hidden="true" />
        </Link>
        <h1 className="text-display">
          {isEdit ? "Редактировать тип" : "Создать тип сущности"}
        </h1>
      </div>

      {isEdit && isPending ? (
        <CardSkeleton count={1} />
      ) : isEdit && isError ? (
        <RegistryError
          error={error}
          fallbackTitle="Не удалось загрузить тип сущности"
          onRetry={() => {
            void refetch()
          }}
        />
      ) : typeMissing ? (
        <EmptyState
          title="Тип сущности не найден"
          hint="Возможно, он удалён или принадлежит другому проекту."
          action={
            <Link
              to={listPath}
              className={buttonVariants({ variant: "outline", size: "sm" })}
            >
              К типам сущностей
            </Link>
          }
        />
      ) : !isEdit && readOnly ? (
        <ErrorState
          message="Создание типа сущности недоступно"
          hint="Ваша роль позволяет только просмотр. Создавать и изменять типы могут ГИП, руководитель группы, руководитель организации и администратор."
          action={
            <Link
              to={listPath}
              className={buttonVariants({ variant: "outline", size: "sm" })}
            >
              К типам сущностей
            </Link>
          }
        />
      ) : (
        <EntityTypeForm
          key={entityTypeId ?? "new"}
          projectId={projectId!}
          entityType={entityType}
          readOnly={readOnly}
        />
      )}
    </div>
  )
}
