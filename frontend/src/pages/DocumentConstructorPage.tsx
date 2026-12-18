import { type ReactElement, useState } from "react"
import { Link, useNavigate, useParams } from "react-router-dom"
import { useForm } from "react-hook-form"
import { zodResolver } from "@hookform/resolvers/zod"
import { z } from "zod"
import { ArrowLeft, FileText, GitBranch, Link as LinkIcon, Lock } from "lucide-react"
import { type Document } from "@/api/documentsApi"
import {
  type DocPartType,
  type DocumentKind,
  type LifecycleStatus,
} from "@/api/documentEnums"
import { type DocumentType } from "@/api/documentTypesApi"
import { useAuth } from "@/auth/AuthContext"
import { CardSkeleton } from "@/components/CardSkeleton"
import { EmptyState } from "@/components/EmptyState"
import { RegistryError } from "@/components/RegistryError"
import { useToast } from "@/components/ToastHost"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { Button, buttonVariants } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import {
  Form,
  FormControl,
  FormDescription,
  FormField,
  FormItem,
  FormLabel,
  FormMessage,
  useFormField,
} from "@/components/ui/form"
import { Input } from "@/components/ui/input"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import {
  useCreateDocument,
  useDocument,
  useUpdateDocument,
} from "@/hooks/useDocuments"
import { useDocumentTypes } from "@/hooks/useDocumentTypes"
import { API_ERROR_MESSAGES, toApiError } from "@/lib/apiError"
import { canWrite } from "@/lib/permissions"

const KIND_VALUES = ["ПД", "РД"] as const satisfies readonly DocumentKind[]

/** Значение Select «часть не задана»: Radix Select не допускает пункт `""`. */
const DOC_PART_NONE = "__none__" as const

const DOC_PART_OPTIONS = [
  "ТЧ",
  "ГЧ",
  DOC_PART_NONE,
] as const satisfies readonly (DocPartType | typeof DOC_PART_NONE)[]

const LIFECYCLE_VALUES = [
  "DRAFT",
  "IN_REVIEW",
  "NORMOCONTROL",
  "APPROVED",
  "ARCHIVED",
  "ANNULLED",
  "REPLACED",
] as const satisfies readonly LifecycleStatus[]

const LIFECYCLE_LABELS: Record<LifecycleStatus, string> = {
  DRAFT: "Черновик",
  IN_REVIEW: "На рассмотрении",
  NORMOCONTROL: "Нормоконтроль",
  APPROVED: "Согласован",
  ARCHIVED: "Архив",
  ANNULLED: "Аннулирован",
  REPLACED: "Заменён",
}

/**
 * Схема формы конструктора документа (Спека §4.3, ТЗ §7.4).
 *
 * Правила повторяют DTO `DocumentCreate`/`DocumentUpdate` (`backend/.../dto/document.py`):
 * обязательны тип, наименование и шифр; длина — как в `Field(max_length=...)`.
 */
const documentFormSchema = z.object({
  documentTypeId: z.string().min(1, "Выберите тип документа"),
  documentName: z
    .string()
    .trim()
    .min(1, "Укажите наименование документа")
    .max(500, "Наименование не длиннее 500 символов"),
  cipher: z
    .string()
    .trim()
    .min(1, "Укажите шифр документа")
    .max(500, "Шифр не длиннее 500 символов"),
  documentKind: z.enum(KIND_VALUES),
  docPartType: z.enum(DOC_PART_OPTIONS),
  sectionCode: z.string().trim().max(50, "Секция не длиннее 50 символов"),
  mark: z.string().trim().max(50, "Марка не длиннее 50 символов"),
  baseDesignation: z
    .string()
    .trim()
    .max(200, "Базовое обозначение не длиннее 200 символов"),
  lifecycleStatus: z.enum(LIFECYCLE_VALUES),
})

type DocumentFormValues = z.infer<typeof documentFormSchema>

/** Поля формы, которые приходят в 422 `detail[]` (Спека §4.3). */
type DocumentFormField = keyof DocumentFormValues

/** Имя поля payload API → имя поля формы: 422 маппится по имени поля. */
const API_FIELD_TO_FORM_FIELD: Record<string, DocumentFormField> = {
  document_type_id: "documentTypeId",
  document_name: "documentName",
  cipher: "cipher",
  document_kind: "documentKind",
  doc_part_type: "docPartType",
  section_code: "sectionCode",
  mark: "mark",
  base_designation: "baseDesignation",
  lifecycle_status: "lifecycleStatus",
}

/** Начальные значения формы: создание — пустая форма, правка — из документа. */
function documentFormDefaults(document?: Document): DocumentFormValues {
  return {
    documentTypeId: document?.document_type_id ?? "",
    documentName: document?.document_name ?? "",
    cipher: document?.cipher ?? "",
    documentKind: document?.document_kind ?? "ПД",
    docPartType: document?.doc_part_type ?? DOC_PART_NONE,
    sectionCode: document?.section_code ?? "",
    mark: document?.mark ?? "",
    baseDesignation: document?.base_designation ?? "",
    lifecycleStatus: document?.lifecycle_status ?? "DRAFT",
  }
}

/** Общая часть payload POST/PATCH: пустые строки уходят как `null`. */
function toBasePayload(values: DocumentFormValues) {
  return {
    document_kind: values.documentKind,
    doc_part_type:
      values.docPartType === DOC_PART_NONE ? null : values.docPartType,
    section_code: values.sectionCode || null,
    mark: values.mark || null,
    base_designation: values.baseDesignation || null,
    lifecycle_status: values.lifecycleStatus,
  }
}

/**
 * Контрол поля: `aria-invalid`/`aria-describedby` учитывают и ошибку zod
 * (RHF), и ошибку поля от сервера (422) — как в `GoalForm`.
 */
function FieldControl({
  serverError,
  children,
}: {
  serverError?: string
  children: ReactElement
}) {
  const { error, formDescriptionId, formMessageId } = useFormField()
  const hasError = Boolean(error) || Boolean(serverError)
  return (
    <FormControl
      aria-invalid={hasError}
      aria-describedby={
        hasError ? `${formDescriptionId} ${formMessageId}` : formDescriptionId
      }
    >
      {children}
    </FormControl>
  )
}

interface DocumentFormProps {
  /** Документ для правки; нет — форма создания. */
  document?: Document
  isEdit: boolean
  /** Только просмотр: OBSERVER не может сохранять документ (ТЗ §5.4, §6.7). */
  readOnly: boolean
  documentTypes: DocumentType[]
  typesPending: boolean
  typesError: boolean
  /** Идёт сохранение — блокируем двойной сабмит. */
  submitting: boolean
  /** Ошибка уровня запроса (сеть, 5xx, доменное правило, нераспознанный 422). */
  serverError: string | null
  /** Ошибки полей от сервера (422), ключ — имя поля формы. */
  fieldErrors: Partial<Record<DocumentFormField, string>>
  onSubmit: (values: DocumentFormValues) => void | Promise<void>
  onCancel: () => void
}

function DocumentForm({
  document,
  isEdit,
  readOnly,
  documentTypes,
  typesPending,
  typesError,
  submitting,
  serverError,
  fieldErrors,
  onSubmit,
  onCancel,
}: DocumentFormProps) {
  const form = useForm<DocumentFormValues>({
    resolver: zodResolver(documentFormSchema),
    // Страница монтирует форму по `key` записи — синхронизация эффектом не нужна.
    defaultValues: documentFormDefaults(document),
  })
  const busy = submitting || form.formState.isSubmitting
  // Тип документа и шифр не входят в `DocumentUpdate` — при правке только чтение.
  const identityLocked = readOnly || isEdit

  return (
    <Form {...form}>
      <form
        onSubmit={form.handleSubmit(async (values) => {
          if (readOnly || submitting) return
          await onSubmit(values)
        })}
        noValidate
        className="space-y-6"
      >
        {serverError ? (
          <Alert variant="destructive">
            <AlertDescription>{serverError}</AlertDescription>
          </Alert>
        ) : null}

        {/* Card 1: Обозначение */}
        <Card>
          <CardHeader>
            <CardTitle>Обозначение</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <FormField
              control={form.control}
              name="documentTypeId"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Тип документа (обязательно)</FormLabel>
                  <Select
                    value={field.value}
                    onValueChange={field.onChange}
                    disabled={identityLocked || busy}
                  >
                    <FieldControl serverError={fieldErrors.documentTypeId}>
                      <SelectTrigger className="w-full">
                        <SelectValue placeholder="Выберите тип" />
                      </SelectTrigger>
                    </FieldControl>
                    <SelectContent>
                      {documentTypes.map((type) => (
                        <SelectItem key={type.id} value={type.id}>
                          {type.name} ({type.code})
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                  {typesError ? (
                    <FormDescription>
                      Не удалось загрузить типы документов — обновите страницу.
                    </FormDescription>
                  ) : typesPending ? (
                    <FormDescription>Загружаем типы документов…</FormDescription>
                  ) : documentTypes.length === 0 ? (
                    <FormDescription>
                      Типы документов не заведены — сначала добавьте тип
                      документа.
                    </FormDescription>
                  ) : null}
                  {isEdit && !readOnly ? (
                    <FormDescription>
                      Тип документа задаётся при создании и не изменяется.
                    </FormDescription>
                  ) : null}
                  <FormMessage>{fieldErrors.documentTypeId}</FormMessage>
                </FormItem>
              )}
            />

            <FormField
              control={form.control}
              name="cipher"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Шифр (обязательно)</FormLabel>
                  <FieldControl serverError={fieldErrors.cipher}>
                    <Input
                      placeholder="АБЗ-001-ПЗ"
                      disabled={identityLocked || busy}
                      {...field}
                    />
                  </FieldControl>
                  {isEdit && !readOnly ? (
                    <FormDescription>
                      Шифр задаётся при создании и не изменяется.
                    </FormDescription>
                  ) : null}
                  <FormMessage>{fieldErrors.cipher}</FormMessage>
                </FormItem>
              )}
            />

            <FormField
              control={form.control}
              name="baseDesignation"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Базовое обозначение</FormLabel>
                  <FieldControl serverError={fieldErrors.baseDesignation}>
                    <Input
                      placeholder="АБЗ-001-ПЗ"
                      disabled={busy || readOnly}
                      {...field}
                    />
                  </FieldControl>
                  <FormMessage>{fieldErrors.baseDesignation}</FormMessage>
                </FormItem>
              )}
            />
          </CardContent>
        </Card>

        {/* Card 2: Наименование */}
        <Card>
          <CardHeader>
            <CardTitle>Наименование</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <FormField
              control={form.control}
              name="documentName"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Наименование (обязательно)</FormLabel>
                  <FieldControl serverError={fieldErrors.documentName}>
                    <Input
                      placeholder="Пояснительная записка"
                      disabled={busy || readOnly}
                      {...field}
                    />
                  </FieldControl>
                  <FormMessage>{fieldErrors.documentName}</FormMessage>
                </FormItem>
              )}
            />
          </CardContent>
        </Card>

        {/* Card 3: Классификация */}
        <Card>
          <CardHeader>
            <CardTitle>Классификация</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <FormField
              control={form.control}
              name="documentKind"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Вид</FormLabel>
                  <Select
                    value={field.value}
                    onValueChange={field.onChange}
                    disabled={busy || readOnly}
                  >
                    <FieldControl serverError={fieldErrors.documentKind}>
                      <SelectTrigger className="w-full">
                        <SelectValue />
                      </SelectTrigger>
                    </FieldControl>
                    <SelectContent>
                      {KIND_VALUES.map((value) => (
                        <SelectItem key={value} value={value}>
                          {value}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                  <FormMessage>{fieldErrors.documentKind}</FormMessage>
                </FormItem>
              )}
            />

            <FormField
              control={form.control}
              name="docPartType"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Часть</FormLabel>
                  <Select
                    value={field.value}
                    onValueChange={field.onChange}
                    disabled={busy || readOnly}
                  >
                    <FieldControl serverError={fieldErrors.docPartType}>
                      <SelectTrigger className="w-full">
                        <SelectValue />
                      </SelectTrigger>
                    </FieldControl>
                    <SelectContent>
                      {DOC_PART_OPTIONS.map((value) => (
                        <SelectItem key={value} value={value}>
                          {value === DOC_PART_NONE ? "— не задано —" : value}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                  <FormMessage>{fieldErrors.docPartType}</FormMessage>
                </FormItem>
              )}
            />

            <FormField
              control={form.control}
              name="lifecycleStatus"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Статус</FormLabel>
                  <Select
                    value={field.value}
                    onValueChange={field.onChange}
                    disabled={busy || readOnly}
                  >
                    <FieldControl serverError={fieldErrors.lifecycleStatus}>
                      <SelectTrigger className="w-full">
                        <SelectValue />
                      </SelectTrigger>
                    </FieldControl>
                    <SelectContent>
                      {LIFECYCLE_VALUES.map((value) => (
                        <SelectItem key={value} value={value}>
                          {LIFECYCLE_LABELS[value]}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                  <FormMessage>{fieldErrors.lifecycleStatus}</FormMessage>
                </FormItem>
              )}
            />

            <FormField
              control={form.control}
              name="sectionCode"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Секция</FormLabel>
                  <FieldControl serverError={fieldErrors.sectionCode}>
                    <Input
                      placeholder="АБЗ"
                      disabled={busy || readOnly}
                      {...field}
                    />
                  </FieldControl>
                  <FormMessage>{fieldErrors.sectionCode}</FormMessage>
                </FormItem>
              )}
            />

            <FormField
              control={form.control}
              name="mark"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Марка</FormLabel>
                  <FieldControl serverError={fieldErrors.mark}>
                    <Input
                      placeholder="АБЗ-001"
                      disabled={busy || readOnly}
                      {...field}
                    />
                  </FieldControl>
                  <FormMessage>{fieldErrors.mark}</FormMessage>
                </FormItem>
              )}
            />
          </CardContent>
        </Card>

        {/* Footer buttons */}
        <div className="flex flex-wrap gap-2">
          {readOnly ? (
            <Button type="button" variant="outline" onClick={onCancel}>
              Назад к документам
            </Button>
          ) : (
            <>
              <Button type="submit" disabled={busy}>
                {submitting ? "Сохранение…" : "Сохранить"}
              </Button>
              <Button
                type="button"
                variant="outline"
                onClick={onCancel}
                disabled={busy}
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

export function DocumentConstructorPage() {
  const { id: projectId, docId } = useParams<{ id: string; docId: string }>()
  const navigate = useNavigate()
  const toast = useToast()
  const { user } = useAuth()
  // OBSERVER не видит действий записи (ТЗ §5.4, §6.7, §8.6).
  const allowWrite = canWrite(user?.role)
  const isEdit = Boolean(docId)
  const documentsPath = `/projects/${projectId}/documents`

  const {
    data: document,
    isPending: documentPending,
    isError: documentError,
    error: documentErrorData,
    refetch: refetchDocument,
  } = useDocument(isEdit ? docId! : "")
  const {
    data: documentTypes,
    isPending: typesPending,
    isError: typesError,
  } = useDocumentTypes()
  const createMutation = useCreateDocument(projectId!)
  const updateMutation = useUpdateDocument(projectId!)

  const [formError, setFormError] = useState<string | null>(null)
  const [fieldErrors, setFieldErrors] = useState<
    Partial<Record<DocumentFormField, string>>
  >({})
  const [saving, setSaving] = useState(false)

  const errorMessage = (err: unknown): string => {
    const apiErr = toApiError(err)
    if (apiErr.detail) return apiErr.detail
    if (apiErr.status === 403) return API_ERROR_MESSAGES.forbidden
    if (apiErr.status === 404) return API_ERROR_MESSAGES.notFound
    return API_ERROR_MESSAGES.unknown
  }

  const applyFormError = (err: unknown) => {
    const apiErr = toApiError(err)

    // 422: ошибки полей `detail[]` — по именам полей формы (Спека §4.3).
    if (apiErr.status === 422) {
      const next: Partial<Record<DocumentFormField, string>> = {}
      const unknown: string[] = []
      for (const issue of apiErr.fields) {
        const field = API_FIELD_TO_FORM_FIELD[issue.field]
        if (field) {
          next[field] = issue.message || "Проверьте значение поля"
        } else if (issue.message) {
          unknown.push(issue.message)
        }
      }
      setFieldErrors(next)
      const message = API_ERROR_MESSAGES.validation
      setFormError(
        unknown.length > 0 ? `${message}: ${unknown.join("; ")}` : message,
      )
      toast.error("Документ не сохранён", message)
      return
    }

    const message = errorMessage(err)
    setFormError(message)
    toast.error("Документ не сохранён", message)
  }

  const handleSubmit = async (values: DocumentFormValues) => {
    if (!allowWrite || saving) return
    setSaving(true)
    setFormError(null)
    setFieldErrors({})

    const base = toBasePayload(values)

    try {
      if (isEdit && docId) {
        // `DocumentUpdate` принимает наименование и base-поля; тип и шифр — нет.
        const updated = await updateMutation.mutateAsync({
          documentId: docId,
          payload: { document_name: values.documentName, ...base },
        })
        toast.success("Документ сохранён", `«${updated.document_name}»`)
      } else {
        const created = await createMutation.mutateAsync({
          document_type_id: values.documentTypeId,
          document_name: values.documentName,
          cipher: values.cipher,
          ...base,
        })
        toast.success("Документ создан", `«${created.document_name}»`)
      }
      setSaving(false)
      navigate(documentsPath)
    } catch (err) {
      setSaving(false)
      applyFormError(err)
    }
  }

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <Link
            to={documentsPath}
            aria-label="Назад к документам"
            className={buttonVariants({ variant: "ghost", size: "icon" })}
          >
            <ArrowLeft aria-hidden="true" />
          </Link>
          <h1 className="text-display">
            {isEdit ? "Редактирование документа" : "Новый документ"}
          </h1>
        </div>
        {isEdit && docId && document ? (
          <div className="flex flex-wrap gap-2">
            <Link
              to={`/projects/${projectId}/documents/${docId}/versions`}
              className={buttonVariants({ variant: "outline", size: "sm" })}
            >
              <FileText aria-hidden="true" /> Версии
            </Link>
            <Link
              to={`/projects/${projectId}/documents/${docId}/links`}
              className={buttonVariants({ variant: "outline", size: "sm" })}
            >
              <LinkIcon aria-hidden="true" /> Связи
            </Link>
            <Link
              to={`/projects/${projectId}/documents/${docId}/revisions`}
              className={buttonVariants({ variant: "outline", size: "sm" })}
            >
              <GitBranch aria-hidden="true" /> Ревизии
            </Link>
          </div>
        ) : null}
      </div>

      {isEdit && documentPending ? (
        <CardSkeleton count={1} className="md:grid-cols-1 lg:grid-cols-1" />
      ) : isEdit && documentError ? (
        <RegistryError
          error={documentErrorData}
          fallbackTitle="Не удалось загрузить документ"
          onRetry={() => {
            void refetchDocument()
          }}
        />
      ) : !isEdit && !allowWrite ? (
        <EmptyState
          icon={<Lock />}
          title="Нет доступа"
          hint="Создавать документы могут ГИП, руководитель группы, руководитель организации и администратор."
          action={
            <Link
              to={documentsPath}
              className={buttonVariants({ variant: "outline", size: "sm" })}
            >
              К документам
            </Link>
          }
        />
      ) : (
        <div className="space-y-4">
          {isEdit && !allowWrite ? (
            <p className="text-body text-muted-foreground">
              Только просмотр: изменять документ могут ГИП, руководитель
              группы, руководитель организации и администратор.
            </p>
          ) : null}
          <DocumentForm
            key={isEdit ? docId : "new"}
            document={document}
            isEdit={isEdit}
            readOnly={!allowWrite}
            documentTypes={documentTypes ?? []}
            typesPending={typesPending}
            typesError={typesError}
            submitting={saving}
            serverError={formError}
            fieldErrors={fieldErrors}
            onSubmit={handleSubmit}
            onCancel={() => navigate(documentsPath)}
          />
        </div>
      )}
    </div>
  )
}
