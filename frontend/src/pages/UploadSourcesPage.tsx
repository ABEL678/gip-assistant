import { useState } from "react"
import { useParams, Link } from "react-router-dom"
import { useQuery } from "@tanstack/react-query"
import { ArrowLeft, Upload } from "lucide-react"
import { projectsApi } from "@/api/projectsApi"
import { premiseApi } from "@/api/premiseApi"
import { Button, buttonVariants } from "@/components/ui/button"
import { Label } from "@/components/ui/label"
import { CardSkeleton } from "@/components/CardSkeleton"
import { EmptyState } from "@/components/EmptyState"
import { FileDropzone } from "@/components/FileDropzone"
import { RegistryError } from "@/components/RegistryError"
import { useToast } from "@/components/ToastHost"
import { useAuth } from "@/auth/AuthContext"
import { usePremises, useUploadPremise } from "@/hooks/usePremises"
import { canWrite } from "@/lib/permissions"
import { API_ERROR_MESSAGES, toApiError } from "@/lib/apiError"

const CATEGORY_OPTIONS = [
  { value: "source_data", label: "Исходные данные" },
  { value: "contract", label: "Договор" },
  { value: "tz", label: "ТЗ" },
  { value: "customer_requirement", label: "Требование заказчика" },
] as const

const CATEGORY_LABELS: Record<string, string> = Object.fromEntries(
  CATEGORY_OPTIONS.map((option) => [option.value, option.label]),
)

function errorMessage(err: unknown): string {
  const apiErr = toApiError(err)
  if (apiErr.detail) return apiErr.detail
  if (apiErr.status === 403) return API_ERROR_MESSAGES.forbidden
  if (apiErr.status === 404) return API_ERROR_MESSAGES.notFound
  return API_ERROR_MESSAGES.unknown
}

export function UploadSourcesPage() {
  const { id } = useParams<{ id: string }>()
  const projectId = id!
  const toast = useToast()
  const { user } = useAuth()
  // Загрузка файла — операция записи: OBSERVER видит только список.
  const allowWrite = canWrite(user?.role)

  const {
    data: premises,
    isPending,
    isError,
    error,
    refetch,
  } = usePremises(projectId)
  const upload = useUploadPremise(projectId)
  const [category, setCategory] = useState("source_data")

  const { data: project } = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => projectsApi.getById(projectId),
    enabled: !!projectId,
  })

  const rows = premises ?? []
  const count = rows.length

  const handleFiles = (files: File[]) => {
    files.forEach((file) => {
      upload.mutate(
        { file, category },
        {
          onSuccess: (premise) => {
            toast.success("Файл загружен", `«${premise.name}»`)
          },
          onError: (err) => {
            toast.error(
              "Файл не загружен",
              `«${file.name}»: ${errorMessage(err)}`,
            )
          },
        },
      )
    })
  }

  const handleDownload = async (premiseId: string, fileName: string) => {
    try {
      const blob = await premiseApi.downloadPremiseFile(premiseId)
      const url = URL.createObjectURL(blob)
      const a = document.createElement("a")
      a.href = url
      a.download = fileName
      a.click()
      URL.revokeObjectURL(url)
    } catch (err) {
      toast.error("Файл не скачан", errorMessage(err))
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
          <div>
            <h1 className="text-display">
              Загрузить исходники{project ? ` — ${project.name}` : ""}
            </h1>
            <p className="text-body text-muted-foreground">
              Файлы-исходники проекта: исходные данные, договор, ТЗ, требования
              заказчика.
            </p>
          </div>
        </div>
      </div>

      <div className="space-y-6">
        {allowWrite ? (
          <section className="space-y-3" aria-label="Загрузка файлов">
            <div className="flex flex-wrap items-center gap-3">
              <Label htmlFor="upload-category">Категория</Label>
              <select
                id="upload-category"
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                disabled={upload.isPending}
                className="h-ctl-md rounded-md border border-input bg-surface px-3 text-body text-foreground transition-colors focus-visible:border-ring focus-visible:shadow-ring focus-visible:outline-none disabled:cursor-not-allowed disabled:opacity-50"
              >
                {CATEGORY_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </div>

            <FileDropzone
              onFilesSelected={handleFiles}
              multiple
              maxFiles={0}
              accept={null}
              maxSize={Number.POSITIVE_INFINITY}
              disabled={upload.isPending}
              prompt="Перетащите файлы сюда или кликните для выбора"
              hint="Можно выбрать несколько файлов подряд"
              ariaLabel="Загрузить файлы-исходники проекта"
            />

            {upload.isPending ? (
              <p role="status" className="text-body text-muted-foreground">
                Загружаем файлы…
              </p>
            ) : null}
          </section>
        ) : (
          <p className="text-body text-muted-foreground">
            Загружать файлы могут роли с правом записи (ГИП, руководитель группы,
            руководитель организации, администратор). Список файлов и скачивание
            доступны.
          </p>
        )}

        <section className="space-y-2" aria-labelledby="uploaded-files-heading">
          <h2 id="uploaded-files-heading" className="text-heading">
            Загруженные{!isPending && !isError ? ` (${count})` : ""}
          </h2>

          {isPending ? (
            <CardSkeleton count={3} />
          ) : isError ? (
            <RegistryError
              error={error}
              fallbackTitle="Не удалось загрузить исходники"
              onRetry={() => {
                void refetch()
              }}
            />
          ) : count === 0 ? (
            <EmptyState
              icon={<Upload />}
              title="Файлы ещё не загружены"
              hint={
                allowWrite
                  ? "Перетащите файл в область выше — он появится в списке."
                  : "В проекте пока нет загруженных файлов-исходников."
              }
            />
          ) : (
            <ul className="space-y-2">
              {rows.map((p) => {
                const fileSize =
                  typeof p.data?.file_size === "number"
                    ? Math.round(p.data.file_size / 1024)
                    : null
                const fileName =
                  typeof p.data?.file_name === "string"
                    ? p.data.file_name
                    : null
                return (
                  <li
                    key={p.id}
                    className="flex items-center justify-between gap-3 rounded-lg border border-line bg-surface p-4"
                  >
                    <div>
                      <p className="text-body font-medium">{p.name}</p>
                      <p className="text-second text-muted-foreground">
                        {CATEGORY_LABELS[p.category] ?? p.category}
                        {fileSize !== null ? ` · ${fileSize} КБ` : ""}
                      </p>
                    </div>
                    {fileName && (
                      <Button
                        variant="outline"
                        size="sm"
                        aria-label={`Скачать файл «${fileName}»`}
                        onClick={() => {
                          void handleDownload(p.id, fileName)
                        }}
                      >
                        Скачать
                      </Button>
                    )}
                  </li>
                )
              })}
            </ul>
          )}
        </section>
      </div>
    </div>
  )
}
