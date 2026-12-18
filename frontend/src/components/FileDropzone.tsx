import { useCallback, useState } from "react"
import { useDropzone, type Accept, type FileRejection } from "react-dropzone"
import { Upload } from "lucide-react"
import { cn } from "@/lib/utils"

/** Excel-файлы импорта задач по умолчанию (ТЗ §6.8). */
const EXCEL_ACCEPT: Accept = {
  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": [".xlsx"],
  "application/vnd.ms-excel.sheet.macroEnabled.12": [".xlsm"],
}

const DEFAULT_MAX_SIZE = 10 * 1024 * 1024

function formatMaxSize(bytes: number): string {
  const mb = bytes / (1024 * 1024)
  if (mb >= 1) return `${Math.round(mb)} МБ`
  return `${Math.round(bytes / 1024)} КБ`
}

function rejectionReason(code: string, maxSize: number): string {
  switch (code) {
    case "file-too-large":
      return `файл больше ${formatMaxSize(maxSize)}`
    case "file-invalid-type":
      return "неподдерживаемый формат файла"
    case "too-many-files":
      return "выбрано слишком много файлов"
    default:
      return "файл не принят"
  }
}

export interface FileDropzoneProps {
  /** Один файл (импорт Excel): вызывается для первого принятого файла. */
  onFileSelected?: (file: File) => void
  /** Несколько файлов (загрузка источников): все принятые файлы сразу. */
  onFilesSelected?: (files: File[]) => void
  disabled?: boolean
  selectedFile?: File | null
  /** Допустимые типы; `null` — любой файл (источники проекта). */
  accept?: Accept | null
  maxFiles?: number
  maxSize?: number
  multiple?: boolean
  prompt?: string
  hint?: string
  ariaLabel?: string
}

/**
 * Зона загрузки файлов (Спека §4.2–4.3, §7.5).
 *
 * `role="button"` + Tab + Enter/Space (react-dropzone), `aria-disabled` в
 * disabled, отказ (тип/размер/количество) — текстом в `role="alert"`:
 * состояние не передаётся только цветом.
 */
export function FileDropzone({
  onFileSelected,
  onFilesSelected,
  disabled = false,
  selectedFile,
  accept = EXCEL_ACCEPT,
  maxFiles = 1,
  maxSize = DEFAULT_MAX_SIZE,
  multiple = false,
  prompt = "Перетащите Excel-файл сюда",
  hint = "или нажмите для выбора. Поддерживается .xlsx / .xlsm, до 10 МБ",
  ariaLabel,
}: FileDropzoneProps) {
  const [rejectMessage, setRejectMessage] = useState<string | null>(null)

  const onDrop = useCallback(
    (acceptedFiles: File[]) => {
      setRejectMessage(null)
      if (acceptedFiles.length === 0) return
      onFilesSelected?.(acceptedFiles)
      onFileSelected?.(acceptedFiles[0])
    },
    [onFileSelected, onFilesSelected],
  )

  const onDropRejected = useCallback(
    (fileRejections: FileRejection[]) => {
      const first = fileRejections[0]
      if (!first) return
      const reason = rejectionReason(first.errors[0]?.code ?? "", maxSize)
      setRejectMessage(`Файл «${first.file.name}» не принят: ${reason}`)
    },
    [maxSize],
  )

  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    onDrop,
    onDropRejected,
    accept: accept ?? undefined,
    maxFiles: multiple ? maxFiles : 1,
    maxSize,
    multiple,
    disabled,
  })

  const rootAriaLabel =
    ariaLabel ??
    (selectedFile
      ? `Файл «${selectedFile.name}» выбран — нажмите, чтобы заменить`
      : "Выбрать файл для загрузки")

  return (
    <div>
      <div
        {...getRootProps({
          role: "button",
          "aria-label": rootAriaLabel,
          className: cn(
            "rounded-lg border-2 border-dashed p-8 text-center transition-colors",
            "focus-visible:outline-none focus-visible:shadow-ring",
            isDragActive
              ? "border-primary bg-secondary"
              : "border-control bg-surface hover:border-primary",
            disabled ? "cursor-not-allowed opacity-50" : "cursor-pointer",
          ),
        })}
      >
        <input {...getInputProps({ "aria-label": rootAriaLabel })} />
        <Upload
          aria-hidden="true"
          className="mx-auto mb-3 size-10 text-muted-foreground"
        />
        {selectedFile ? (
          <div className="space-y-1">
            <p className="text-body font-medium">{selectedFile.name}</p>
            <p className="text-second text-muted-foreground">
              {(selectedFile.size / 1024).toFixed(1)} КБ — нажмите, чтобы заменить
            </p>
          </div>
        ) : (
          <div className="space-y-1">
            <p className="text-body font-medium">
              {isDragActive ? "Отпустите файл здесь" : prompt}
            </p>
            <p className="text-second text-muted-foreground">{hint}</p>
          </div>
        )}
      </div>
      {rejectMessage ? (
        <p role="alert" className="mt-2 text-body text-status-attention-on">
          {rejectMessage}
        </p>
      ) : null}
    </div>
  )
}
