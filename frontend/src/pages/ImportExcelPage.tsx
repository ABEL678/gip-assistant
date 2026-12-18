import { useState } from "react"
import { useParams, Link } from "react-router-dom"
import { useQuery } from "@tanstack/react-query"
import {
  ArrowLeft,
  Check,
  CircleCheck,
  FileSpreadsheet,
  LoaderCircle,
} from "lucide-react"
import { projectsApi } from "@/api/projectsApi"
import { Button, buttonVariants } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { ConfirmDialog } from "@/components/ConfirmDialog"
import { EmptyState } from "@/components/EmptyState"
import { ErrorState } from "@/components/ErrorState"
import { RegistryError } from "@/components/RegistryError"
import { StatusBadge } from "@/components/StatusBadge"
import { useToast } from "@/components/ToastHost"
import { FileDropzone } from "@/components/FileDropzone"
import { HeaderRowSelector } from "@/components/HeaderRowSelector"
import { ColumnMappingTable } from "@/components/ColumnMappingTable"
import { useAuth } from "@/auth/AuthContext"
import { useImportPreview, useImportConfirm } from "@/hooks/useImport"
import { canWrite } from "@/lib/permissions"
import { API_ERROR_MESSAGES, toApiError } from "@/lib/apiError"
import { cn } from "@/lib/utils"
import type {
  ImportPreviewResponse,
  ColumnMappingPayload,
} from "@/api/importApi"

/** Шаги импорта (ТЗ §6.8, Спека §7.5 — `aria-current="step"`). */
const IMPORT_STEPS = [
  "Файл",
  "Предпросмотр",
  "Маппинг колонок",
  "Подтверждение",
] as const

function errorMessage(err: unknown): string {
  const apiErr = toApiError(err)
  if (apiErr.status === 422) {
    const details = apiErr.fields
      .map((issue) => issue.message)
      .filter((message) => Boolean(message))
    return details.length > 0
      ? `${API_ERROR_MESSAGES.validation}: ${details.join("; ")}`
      : API_ERROR_MESSAGES.validation
  }
  if (apiErr.detail) return apiErr.detail
  if (apiErr.status === 403) return API_ERROR_MESSAGES.forbidden
  if (apiErr.status === 404) return API_ERROR_MESSAGES.notFound
  return API_ERROR_MESSAGES.unknown
}

function previewCell(value: unknown): string {
  if (value === null || value === undefined || value === "") return "—"
  const text = typeof value === "object" ? JSON.stringify(value) : String(value)
  return text.length > 80 ? `${text.slice(0, 80)}…` : text
}

export function ImportExcelPage() {
  const { id: projectId } = useParams<{ id: string }>()
  const toast = useToast()
  const { user } = useAuth()
  // Подтверждение импорта — операция записи (OBSERVER получает 403, API.md §1.1).
  const allowWrite = canWrite(user?.role)

  const [file, setFile] = useState<File | null>(null)
  const [headerRow, setHeaderRow] = useState<number | undefined>(undefined)
  const [preview, setPreview] = useState<ImportPreviewResponse | null>(null)
  const [mapping, setMapping] = useState<Partial<ColumnMappingPayload>>({})
  const [confirmOpen, setConfirmOpen] = useState(false)

  const previewMutation = useImportPreview()
  const confirmMutation = useImportConfirm()

  const { data: project } = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => projectsApi.getById(projectId!),
    enabled: !!projectId,
  })

  const handleFileSelected = async (f: File) => {
    setFile(f)
    setPreview(null)
    setHeaderRow(undefined)
    setMapping({})
    setConfirmOpen(false)
    confirmMutation.reset()

    if (!projectId) return
    try {
      const result = await previewMutation.mutateAsync({
        projectId,
        file: f,
      })
      setPreview(result)
      setHeaderRow(result.header_row_index)
      setMapping(result.suggested_mapping as Partial<ColumnMappingPayload>)
    } catch (err) {
      toast.error("Файл не прочитан", errorMessage(err))
    }
  }

  const handleHeaderRowChange = async (idx: number) => {
    if (!projectId || !file) return
    try {
      const result = await previewMutation.mutateAsync({
        projectId,
        file,
        headerRow: idx,
      })
      setPreview(result)
      setHeaderRow(result.header_row_index)
      setMapping(result.suggested_mapping as Partial<ColumnMappingPayload>)
    } catch (err) {
      toast.error("Файл не прочитан", errorMessage(err))
    }
  }

  const canConfirm = !!mapping.task_title && !!preview

  // Импорт создаёт задачи — подтверждаем в диалоге (ТЗ §7.4, Спека §4.6).
  const confirmImport = async () => {
    if (!projectId || !file || !mapping.task_title) return
    try {
      const result = await confirmMutation.mutateAsync({
        projectId,
        file,
        columnMapping: mapping as ColumnMappingPayload,
        headerRow,
      })
      toast.success(
        "Импорт завершён",
        `Создано задач: ${result.tasks_created}${
          result.errors.length > 0
            ? `, строк с ошибками: ${result.errors.length}`
            : ""
        }`,
      )
    } catch (err) {
      toast.error(
        "Задачи не импортированы",
        toApiError(err).status === 422
          ? API_ERROR_MESSAGES.validation
          : errorMessage(err),
      )
    } finally {
      setConfirmOpen(false)
    }
  }

  const resetImport = () => {
    previewMutation.reset()
    confirmMutation.reset()
    setFile(null)
    setPreview(null)
    setHeaderRow(undefined)
    setMapping({})
    setConfirmOpen(false)
  }

  const currentStep =
    confirmMutation.isPending || confirmMutation.isSuccess || confirmMutation.isError
      ? 3
      : previewMutation.isPending || previewMutation.isError
        ? 1
        : preview
          ? 2
          : 0

  const confirmApiError = confirmMutation.isError
    ? toApiError(confirmMutation.error)
    : null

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
          <div>
            <h1 className="text-display">
              Импорт Excel{project ? ` — ${project.name}` : ""}
            </h1>
            <p className="text-body text-muted-foreground">
              Загрузите Excel-файл с задачами проекта
            </p>
          </div>
        </div>
      </div>

      <ol className="mb-4 flex flex-wrap items-center gap-2" aria-label="Шаги импорта">
        {IMPORT_STEPS.map((label, index) => {
          const isCurrent = index === currentStep
          const isDone = index < currentStep
          return (
            <li key={label} className="flex items-center gap-2">
              <span
                aria-current={isCurrent ? "step" : undefined}
                className={cn(
                  "inline-flex items-center gap-1.5 rounded-pill border px-2 py-0.5 text-caption",
                  isCurrent
                    ? "border-primary bg-secondary text-secondary-foreground"
                    : "border-line bg-surface text-muted-foreground",
                )}
              >
                {isDone ? (
                  <Check aria-hidden="true" className="size-3" />
                ) : (
                  <span aria-hidden="true" className="tabular-nums">
                    {index + 1}
                  </span>
                )}
                {label}
              </span>
              {index < IMPORT_STEPS.length - 1 ? (
                <span aria-hidden="true" className="h-px w-4 bg-line" />
              ) : null}
            </li>
          )
        })}
      </ol>

      <div className="space-y-6">
        <FileDropzone
          onFileSelected={handleFileSelected}
          selectedFile={file}
          disabled={previewMutation.isPending || confirmMutation.isPending}
        />

        {previewMutation.isPending && (
          <Card>
            <CardContent
              className="flex items-center gap-2 py-6 text-body text-muted-foreground"
              role="status"
              aria-busy="true"
            >
              <LoaderCircle aria-hidden="true" className="size-4 animate-spin" />
              Читаем файл…
            </CardContent>
          </Card>
        )}

        {previewMutation.isError && !preview && (
          <RegistryError
            error={previewMutation.error}
            fallbackTitle="Не удалось прочитать файл"
            onRetry={
              file
                ? () => {
                    void handleFileSelected(file)
                  }
                : undefined
            }
          />
        )}

        {preview && (
          <>
            <HeaderRowSelector
              previewRows={preview.preview_rows_raw}
              selectedIndex={preview.header_row_index}
              onSelect={handleHeaderRowChange}
            />

            {preview.rows.length > 0 ? (
              <Card>
                <CardHeader>
                  <CardTitle className="text-heading">
                    Предпросмотр данных
                  </CardTitle>
                  <p className="text-body text-muted-foreground">
                    Первые {preview.rows.length} строк с листа «{preview.sheet_name}».
                    Всего строк к импорту: {preview.total_rows}.
                  </p>
                </CardHeader>
                <CardContent>
                  <div className="overflow-x-auto">
                    <table className="w-full border-collapse text-body">
                      <caption className="sr-only">
                        Первые строки файла «{preview.filename}»
                      </caption>
                      <thead>
                        <tr>
                          {preview.columns.map((column) => (
                            <th
                              key={column}
                              scope="col"
                              className="whitespace-nowrap border-b border-line p-2 text-left text-caption font-medium text-muted-foreground"
                            >
                              {column}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {preview.rows.map((row, index) => (
                          <tr key={index}>
                            {preview.columns.map((column) => (
                              <td
                                key={column}
                                className="border-b border-line p-2 align-top"
                              >
                                {previewCell(row[column])}
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </CardContent>
              </Card>
            ) : (
              <EmptyState
                icon={<FileSpreadsheet />}
                title="В файле нет строк данных"
                hint="Проверьте строку заголовков: после неё должны идти строки задач."
              />
            )}

            <Card>
              <CardHeader>
                <CardTitle className="text-heading">
                  Маппинг колонок ({preview.columns.length} колонок,{" "}
                  {preview.total_rows} строк данных)
                </CardTitle>
                <p className="text-body text-muted-foreground">
                  Укажите, какая колонка Excel соответствует какому полю задачи.
                  Обязательно — «Название задачи».
                </p>
              </CardHeader>
              <CardContent>
                <ColumnMappingTable
                  columns={preview.columns}
                  mapping={mapping}
                  onChange={setMapping}
                  previewRow={preview.rows[0]}
                />
              </CardContent>
            </Card>

            {confirmMutation.isError && confirmApiError && (
              confirmApiError.status === 422 ? (
                <ErrorState
                  message={API_ERROR_MESSAGES.validation}
                  hint={
                    confirmApiError.fields
                      .map((issue) =>
                        issue.field
                          ? `${issue.field}: ${issue.message}`
                          : issue.message,
                      )
                      .filter((text) => Boolean(text))
                      .join("; ") ||
                    confirmApiError.detail ||
                    undefined
                  }
                  detail="Код 422"
                  onRetry={() => setConfirmOpen(true)}
                />
              ) : (
                <RegistryError
                  error={confirmMutation.error}
                  fallbackTitle="Не удалось импортировать задачи"
                  onRetry={() => setConfirmOpen(true)}
                />
              )
            )}

            {confirmMutation.isSuccess && confirmMutation.data && (
              <Card>
                <CardContent className="space-y-3 py-6">
                  <div className="flex flex-wrap items-center gap-2">
                    <StatusBadge
                      tone="done"
                      icon={<CircleCheck />}
                      label="Импорт завершён"
                    />
                    <span className="text-body">
                      Создано задач:{" "}
                      <strong className="tabular-nums">
                        {confirmMutation.data.tasks_created}
                      </strong>
                    </span>
                  </div>
                  {confirmMutation.data.errors.length > 0 && (
                    <details>
                      <summary className="cursor-pointer text-second text-destructive">
                        Ошибки ({confirmMutation.data.errors.length})
                      </summary>
                      <ul className="mt-2 space-y-1 text-body">
                        {confirmMutation.data.errors.slice(0, 20).map((e, i) => (
                          <li key={i}>
                            Строка {e.row}: {e.message}
                          </li>
                        ))}
                      </ul>
                    </details>
                  )}
                  <div className="flex flex-wrap gap-2">
                    <Link
                      to={`/projects/${projectId}`}
                      className={buttonVariants()}
                    >
                      К проекту
                    </Link>
                    <Button variant="outline" onClick={resetImport}>
                      Импортировать ещё
                    </Button>
                  </div>
                </CardContent>
              </Card>
            )}

            {!confirmMutation.isSuccess &&
              (allowWrite ? (
                <div className="flex flex-wrap items-center justify-end gap-3">
                  {!canConfirm ? (
                    <p className="text-second text-muted-foreground" role="status">
                      Укажите колонку для обязательного поля «Название задачи».
                    </p>
                  ) : null}
                  <Button
                    onClick={() => setConfirmOpen(true)}
                    disabled={!canConfirm || confirmMutation.isPending}
                  >
                    {confirmMutation.isPending
                      ? "Импортируем..."
                      : "Импортировать"}
                  </Button>
                </div>
              ) : (
                <p className="text-body text-muted-foreground">
                  Подтверждение импорта доступно ролям с правом записи
                  (ГИП, руководитель группы, руководитель организации,
                  администратор). Предпросмотр и маппинг можно посмотреть.
                </p>
              ))}
          </>
        )}
      </div>

      <ConfirmDialog
        open={confirmOpen}
        title={
          file
            ? `Импортировать задачи из файла „${file.name}“?`
            : "Импортировать задачи?"
        }
        description="Задачи будут созданы в проекте по выбранному маппингу колонок. Существующие задачи не изменяются."
        confirmLabel="Импортировать"
        pending={confirmMutation.isPending}
        onConfirm={() => {
          void confirmImport()
        }}
        onCancel={() => {
          if (!confirmMutation.isPending) setConfirmOpen(false)
        }}
      />
    </div>
  )
}
