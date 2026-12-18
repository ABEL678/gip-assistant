import { useId, useState, type FormEvent } from "react"
import { useParams, Link } from "react-router-dom"
import { ArrowLeft, Database, Plus } from "lucide-react"
import { Button, buttonVariants } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Textarea } from "@/components/ui/textarea"
import { Checkbox } from "@/components/ui/checkbox"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { CardSkeleton } from "@/components/CardSkeleton"
import { ConfirmDialog } from "@/components/ConfirmDialog"
import { EmptyState } from "@/components/EmptyState"
import { RegistryError } from "@/components/RegistryError"
import { RegistrySkeleton } from "@/components/RegistrySkeleton"
import { DynamicTable } from "@/components/DynamicTable"
import { useToast } from "@/components/ToastHost"
import { useAuth } from "@/auth/AuthContext"
import { useEntityType } from "@/hooks/useEntityTypes"
import {
  useEntities,
  useCreateEntity,
  useUpdateEntity,
  useDeleteEntity,
} from "@/hooks/useEntities"
import { type Entity, type FieldDefinition } from "@/api/entityApi"
import { API_ERROR_MESSAGES, toApiError } from "@/lib/apiError"
import { canWrite } from "@/lib/permissions"

type EntityFormValue = string | boolean | string[]

function pluralize(one: string, few: string, many: string, n: number): string {
  const mod10 = n % 10
  const mod100 = n % 100
  if (mod10 === 1 && mod100 !== 11) return one
  if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return few
  return many
}

/** Человеческое имя записи для заголовков диалогов: первое непустое поле. */
function entityLabel(entity: Entity, fields: FieldDefinition[]): string {
  for (const field of fields) {
    if (field.type === "boolean" || field.type === "multiselect") continue
    const value = entity.data?.[field.key]
    if (typeof value === "string" && value.trim() !== "") return value
    if (typeof value === "number") return String(value)
  }
  return "без названия"
}

/** Начальные значения формы записи: из `entity.data` или из default полей. */
function initialValues(
  fields: FieldDefinition[],
  entity: Entity | null,
): Record<string, EntityFormValue> {
  const values: Record<string, EntityFormValue> = {}
  for (const field of fields) {
    const raw = entity?.data?.[field.key]
    if (field.type === "boolean") {
      values[field.key] = entity ? Boolean(raw) : Boolean(field.default)
    } else if (field.type === "multiselect") {
      if (entity) {
        values[field.key] = Array.isArray(raw)
          ? raw.map((item) => String(item))
          : raw === null || raw === undefined || raw === ""
            ? []
            : [String(raw)]
      } else {
        values[field.key] = Array.isArray(field.default)
          ? field.default.map((item) => String(item))
          : []
      }
    } else {
      const text = entity
        ? raw === null || raw === undefined
          ? ""
          : String(raw)
        : field.default === null || field.default === undefined
          ? ""
          : String(field.default)
      // ISO-дата с временем не помещается в <input type="date"> — берём день.
      values[field.key] =
        field.type === "date" && /^\d{4}-\d{2}-\d{2}/.test(text)
          ? text.slice(0, 10)
          : text
    }
  }
  return values
}

/**
 * Данные записи по схеме типа + клиентские правила обязательных полей
 * (дублируют доменное правило `entity_service._validate_data`, чтобы
 * пользователь не получал 400 после ввода).
 */
function collectData(
  fields: FieldDefinition[],
  values: Record<string, EntityFormValue>,
  base: Record<string, unknown> = {},
): { data: Record<string, unknown>; issues: Record<string, string> } {
  // PATCH заменяет `data` целиком: ключи, которых нет в текущей схеме,
  // сохраняем, чтобы правка записи не теряла данные.
  const data: Record<string, unknown> = { ...base }
  const issues: Record<string, string> = {}

  for (const field of fields) {
    const value = values[field.key]

    if (field.type === "boolean") {
      data[field.key] = Boolean(value)
      continue
    }

    if (field.type === "multiselect") {
      const list = Array.isArray(value) ? value : []
      if (field.required && list.length === 0) {
        issues[field.key] = `Поле «${field.label}» обязательно для заполнения`
        continue
      }
      data[field.key] = list
      continue
    }

    const text = typeof value === "string" ? value : ""
    if (field.required && text.trim() === "") {
      issues[field.key] = `Поле «${field.label}» обязательно для заполнения`
      continue
    }

    if (field.type === "number") {
      if (text.trim() === "") {
        data[field.key] = null
        continue
      }
      const num = Number(text)
      if (Number.isNaN(num)) {
        issues[field.key] = "Введите число"
        continue
      }
      data[field.key] = num
      continue
    }

    data[field.key] = text
  }

  return { data, issues }
}

interface EntityFormDialogProps {
  open: boolean
  entityTypeName: string
  fields: FieldDefinition[]
  /** null — создание новой записи, иначе — правка. */
  entity: Entity | null
  saving: boolean
  formError: string | null
  /** Ошибки полей от сервера (422), ключ — `key` поля схемы. */
  fieldErrors: Record<string, string>
  onSubmit: (data: Record<string, unknown>) => void
  onCancel: () => void
}

const TEXT_INPUT_TYPES: Record<string, string> = {
  text: "text",
  number: "number",
  url: "url",
  email: "email",
  date: "date",
}

function EntityFormDialog({
  open,
  entityTypeName,
  fields,
  entity,
  saving,
  formError,
  fieldErrors,
  onSubmit,
  onCancel,
}: EntityFormDialogProps) {
  const [values, setValues] = useState<Record<string, EntityFormValue>>(() =>
    initialValues(fields, entity),
  )
  const [localErrors, setLocalErrors] = useState<Record<string, string>>({})
  const baseId = useId()

  const setValue = (key: string, value: EntityFormValue) => {
    setValues((current) => ({ ...current, [key]: value }))
    setLocalErrors((current) => {
      if (!(key in current)) return current
      const next = { ...current }
      delete next[key]
      return next
    })
  }

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (saving) return
    const { data, issues } = collectData(fields, values, entity?.data ?? {})
    setLocalErrors(issues)
    if (Object.keys(issues).length > 0) return
    onSubmit(data)
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (next) return
        if (saving) return
        onCancel()
      }}
    >
      <DialogContent className="max-h-[85vh] overflow-y-auto sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>
            {entity ? "Редактировать запись" : "Добавить запись"}
          </DialogTitle>
          <DialogDescription>
            {fields.length === 0
              ? `У типа «${entityTypeName}» пока нет полей — запись сохранится без данных.`
              : `Поля типа «${entityTypeName}». Обязательные отмечены в названии.`}
          </DialogDescription>
        </DialogHeader>

        <form onSubmit={handleSubmit} noValidate className="space-y-4">
          {formError ? (
            <Alert variant="destructive">
              <AlertDescription>{formError}</AlertDescription>
            </Alert>
          ) : null}

          {fields.map((field) => {
            const inputId = `${baseId}-${field.key}`
            const errorId = `${inputId}-error`
            const hintId = `${inputId}-hint`
            const error = localErrors[field.key] ?? fieldErrors[field.key]
            const requiredMark = field.required ? " (обязательно)" : ""
            const describedBy =
              [field.description ? hintId : null, error ? errorId : null]
                .filter(Boolean)
                .join(" ") || undefined

            const errorNode = error ? (
              <p id={errorId} className="text-second text-destructive">
                {error}
              </p>
            ) : null
            const hintNode = field.description ? (
              <p id={hintId} className="text-second text-muted-foreground">
                {field.description}
              </p>
            ) : null

            if (field.type === "boolean") {
              return (
                <div key={field.key} className="grid gap-2">
                  <div className="flex items-center gap-2">
                    <Checkbox
                      id={inputId}
                      checked={Boolean(values[field.key])}
                      onCheckedChange={(checked) => setValue(field.key, !!checked)}
                      aria-invalid={Boolean(error)}
                      aria-describedby={describedBy}
                    />
                    <Label htmlFor={inputId}>
                      {field.label}
                      {requiredMark}
                    </Label>
                  </div>
                  {hintNode}
                  {errorNode}
                </div>
              )
            }

            if (field.type === "multiselect") {
              const selected = Array.isArray(values[field.key])
                ? (values[field.key] as string[])
                : []
              const options = field.options ?? []
              return (
                <fieldset key={field.key} className="grid gap-2">
                  <legend className="text-sm font-medium">
                    {field.label}
                    {requiredMark}
                  </legend>
                  {options.length === 0 ? (
                    <p className="text-second text-muted-foreground">
                      Варианты не заданы в схеме типа.
                    </p>
                  ) : (
                    options.map((option, index) => {
                      const optionId = `${inputId}-${index}`
                      return (
                        <div key={optionId} className="flex items-center gap-2">
                          <Checkbox
                            id={optionId}
                            checked={selected.includes(option)}
                            onCheckedChange={(checked) =>
                              setValue(
                                field.key,
                                checked
                                  ? [...selected, option]
                                  : selected.filter((item) => item !== option),
                              )
                            }
                            aria-invalid={Boolean(error)}
                            aria-describedby={describedBy}
                          />
                          <Label htmlFor={optionId}>{option}</Label>
                        </div>
                      )
                    })
                  )}
                  {hintNode}
                  {errorNode}
                </fieldset>
              )
            }

            if (field.type === "select") {
              const options = field.options ?? []
              const current =
                typeof values[field.key] === "string"
                  ? (values[field.key] as string)
                  : ""
              return (
                <div key={field.key} className="grid gap-2">
                  <Label htmlFor={inputId}>
                    {field.label}
                    {requiredMark}
                  </Label>
                  <Select
                    value={current === "" ? undefined : current}
                    onValueChange={(value) => setValue(field.key, value)}
                  >
                    <SelectTrigger
                      id={inputId}
                      className="w-full"
                      aria-invalid={Boolean(error)}
                      aria-describedby={describedBy}
                    >
                      <SelectValue
                        placeholder={
                          options.length === 0
                            ? "Варианты не заданы"
                            : "Выберите вариант"
                        }
                      />
                    </SelectTrigger>
                    <SelectContent>
                      {options.map((option) => (
                        <SelectItem key={option} value={option}>
                          {option}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                  {hintNode}
                  {errorNode}
                </div>
              )
            }

            const text =
              typeof values[field.key] === "string"
                ? (values[field.key] as string)
                : ""

            if (field.type === "textarea") {
              return (
                <div key={field.key} className="grid gap-2">
                  <Label htmlFor={inputId}>
                    {field.label}
                    {requiredMark}
                  </Label>
                  <Textarea
                    id={inputId}
                    rows={3}
                    value={text}
                    onChange={(event) => setValue(field.key, event.target.value)}
                    aria-invalid={Boolean(error)}
                    aria-describedby={describedBy}
                  />
                  {hintNode}
                  {errorNode}
                </div>
              )
            }

            return (
              <div key={field.key} className="grid gap-2">
                <Label htmlFor={inputId}>
                  {field.label}
                  {requiredMark}
                </Label>
                <Input
                  id={inputId}
                  type={TEXT_INPUT_TYPES[field.type] ?? "text"}
                  value={text}
                  onChange={(event) => setValue(field.key, event.target.value)}
                  aria-invalid={Boolean(error)}
                  aria-describedby={describedBy}
                />
                {hintNode}
                {errorNode}
              </div>
            )
          })}

          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="outline" onClick={onCancel} disabled={saving}>
              Отмена
            </Button>
            <Button type="submit" disabled={saving}>
              {saving ? "Сохранение…" : "Сохранить"}
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  )
}

export function EntitiesPage() {
  const { id: projectId, entityTypeId } = useParams<{ id: string; entityTypeId: string }>()
  const toast = useToast()
  const { user } = useAuth()
  // OBSERVER не видит действий записи (ТЗ §5.4, §6.8, §8.6).
  const allowWrite = canWrite(user?.role)

  const {
    data: entityType,
    isPending: typePending,
    isError: typeError,
    error: typeErrorObj,
    refetch: refetchType,
  } = useEntityType(entityTypeId!)
  const {
    data: entities,
    isPending: entitiesPending,
    isError: entitiesError,
    error: entitiesErrorObj,
    refetch: refetchEntities,
  } = useEntities(entityTypeId!)
  const createMutation = useCreateEntity(entityTypeId!)
  const updateMutation = useUpdateEntity(entityTypeId!)
  const deleteMutation = useDeleteEntity(entityTypeId!)

  const [formOpen, setFormOpen] = useState(false)
  const [editing, setEditing] = useState<Entity | null>(null)
  const [formError, setFormError] = useState<string | null>(null)
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({})
  const [saving, setSaving] = useState(false)
  const [deleteTarget, setDeleteTarget] = useState<Entity | null>(null)

  const fields = entityType?.schema?.fields ?? []
  const rows = entities ?? []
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
    setEditing(null)
    resetFormState()
    setFormOpen(true)
  }

  const openEdit = (entityId: string) => {
    const target = rows.find((item) => item.id === entityId)
    if (!target) return
    setEditing(target)
    resetFormState()
    setFormOpen(true)
  }

  const closeForm = () => {
    setFormOpen(false)
    setEditing(null)
    resetFormState()
  }

  const applyFormError = (err: unknown, title: string) => {
    const apiErr = toApiError(err)

    // 422: ошибки полей `detail[]` — по `key` поля схемы (Спека §4.3).
    if (apiErr.status === 422) {
      const knownKeys = new Set(fields.map((field) => field.key))
      const next: Record<string, string> = {}
      const unknown: string[] = []
      for (const issue of apiErr.fields) {
        if (knownKeys.has(issue.field)) {
          next[issue.field] = issue.message || "Проверьте значение поля"
        } else if (issue.message) {
          unknown.push(issue.message)
        }
      }
      setFieldErrors(next)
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

  const handleSave = async (data: Record<string, unknown>) => {
    if (saving || !allowWrite) return
    setSaving(true)
    setFormError(null)
    setFieldErrors({})

    try {
      if (editing) {
        const updated = await updateMutation.mutateAsync({
          entityId: editing.id,
          payload: { data },
        })
        toast.success("Запись обновлена", `«${entityLabel(updated, fields)}»`)
      } else {
        const created = await createMutation.mutateAsync({
          project_id: projectId!,
          data,
          sort_order: 0,
        })
        toast.success("Запись добавлена", `«${entityLabel(created, fields)}»`)
      }
      closeForm()
    } catch (err) {
      applyFormError(err, editing ? "Запись не сохранена" : "Запись не добавлена")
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
      toast.success("Запись удалена", `«${entityLabel(target, fields)}»`)
      if (editing?.id === target.id) closeForm()
    } catch (err) {
      toast.error("Запись не удалена", errorMessage(err))
    } finally {
      setDeleteTarget(null)
    }
  }

  const skeletonCols = Math.min(Math.max(fields.length + 1, 2), 6)
  const showCount =
    !typePending && !typeError && !entitiesPending && !entitiesError && Boolean(entityType)

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <Link
            to={`/projects/${projectId}/entity-types`}
            aria-label="Назад к типам сущностей"
            className={buttonVariants({ variant: "ghost", size: "icon" })}
          >
            <ArrowLeft aria-hidden="true" />
          </Link>
          <div className="flex items-baseline gap-2">
            <h1 className="text-display">{entityType?.name ?? "Сущности"}</h1>
            {showCount ? (
              <span
                className="text-body tabular-nums text-muted-foreground"
                aria-label={`Всего записей: ${count}`}
              >
                {count} {pluralize("запись", "записи", "записей", count)}
              </span>
            ) : null}
          </div>
        </div>
        {allowWrite && entityType && !typePending && !typeError ? (
          <Button onClick={openCreate}>
            <Plus aria-hidden="true" /> Добавить запись
          </Button>
        ) : null}
      </div>

      {typePending ? (
        <CardSkeleton count={1} />
      ) : typeError ? (
        <RegistryError
          error={typeErrorObj}
          fallbackTitle="Не удалось загрузить тип сущности"
          onRetry={() => {
            void refetchType()
          }}
        />
      ) : !entityType ? (
        <EmptyState
          title="Тип сущности не найден"
          hint="Возможно, он удалён или принадлежит другому проекту."
          action={
            <Link
              to={`/projects/${projectId}/entity-types`}
              className={buttonVariants({ variant: "outline", size: "sm" })}
            >
              К типам сущностей
            </Link>
          }
        />
      ) : entitiesPending ? (
        <RegistrySkeleton rows={5} cols={skeletonCols} />
      ) : entitiesError ? (
        <RegistryError
          error={entitiesErrorObj}
          fallbackTitle="Не удалось загрузить записи"
          onRetry={() => {
            void refetchEntities()
          }}
        />
      ) : count === 0 ? (
        <EmptyState
          icon={<Database />}
          title="Записей пока нет"
          hint="Добавьте первую запись — она появится в таблице."
          action={
            allowWrite ? (
              <Button onClick={openCreate}>Добавить запись</Button>
            ) : undefined
          }
        />
      ) : (
        <DynamicTable
          fields={fields}
          entities={rows}
          caption={`Записи типа «${entityType.name}»`}
          pendingId={deleteMutation.isPending ? deleteMutation.variables : null}
          onEdit={allowWrite ? openEdit : undefined}
          onDelete={
            allowWrite
              ? (id) => {
                  const target = rows.find((item) => item.id === id)
                  if (target) setDeleteTarget(target)
                }
              : undefined
          }
        />
      )}

      <EntityFormDialog
        // Новый монтаж на каждое открытие: значения формы берутся из записи
        // заново, а введённые данные при ошибке сохранения не сбрасываются.
        key={`${editing?.id ?? "new"}-${String(formOpen)}`}
        open={formOpen}
        entityTypeName={entityType?.name ?? ""}
        fields={fields}
        entity={editing}
        saving={saving}
        formError={formError}
        fieldErrors={fieldErrors}
        onSubmit={(data) => {
          void handleSave(data)
        }}
        onCancel={closeForm}
      />

      <ConfirmDialog
        open={deleteTarget !== null}
        title={
          deleteTarget
            ? `Удалить запись «${entityLabel(deleteTarget, fields)}»?`
            : "Удалить запись?"
        }
        description="Запись исчезнет из таблицы типа. Действие необратимо."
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
