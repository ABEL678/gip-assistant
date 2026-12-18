import { useForm, useWatch } from "react-hook-form"
import { zodResolver } from "@hookform/resolvers/zod"
import { z } from "zod"
import { Button } from "@/components/ui/button"
import {
  Card,
  CardContent,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import {
  Form,
  FormControl,
  FormField,
  FormItem,
  FormLabel,
  FormMessage,
} from "@/components/ui/form"
import { Input } from "@/components/ui/input"

interface VersionFormPayload {
  version: string
  file: File
  format_archive: string | null
  change_number: number | null
}

/**
 * Схема формы версии (Спека §4.3): обязательны номер версии и файл,
 * номер изменения — целое неотрицательное число или пусто.
 */
const versionFormSchema = z.object({
  version: z
    .string()
    .trim()
    .min(1, "Укажите номер версии")
    .max(100, "Номер версии не длиннее 100 символов"),
  file: z.custom<File | null>(
    (value) => value instanceof File,
    "Выберите файл документа",
  ),
  format_archive: z
    .string()
    .trim()
    .max(50, "Архивный формат не длиннее 50 символов"),
  change_number: z
    .string()
    .trim()
    .refine(
      (value) => value === "" || /^\d+$/.test(value),
      "Номер изменения — целое неотрицательное число",
    ),
})

type VersionFormValues = z.infer<typeof versionFormSchema>

const VERSION_FORM_DEFAULTS: VersionFormValues = {
  version: "",
  file: null,
  format_archive: "",
  change_number: "",
}

interface VersionFormProps {
  onSubmit: (payload: VersionFormPayload) => void | Promise<void>
  onCancel: () => void
  isPending: boolean
}

export function VersionForm({
  onSubmit,
  onCancel,
  isPending,
}: VersionFormProps) {
  const form = useForm<VersionFormValues>({
    resolver: zodResolver(versionFormSchema),
    // Страница монтирует форму по `key` — синхронизация эффектом не нужна.
    defaultValues: VERSION_FORM_DEFAULTS,
  })
  const busy = isPending || form.formState.isSubmitting
  const file = useWatch({ control: form.control, name: "file" })

  const handleSubmit = async (values: VersionFormValues) => {
    if (isPending) return
    const selectedFile = values.file
    // Схема гарантирует файл; проверка нужна только для сужения типа.
    if (!selectedFile) return

    // Ключ объекта, SHA-256 и размер считает сервер при загрузке.
    await onSubmit({
      version: values.version,
      file: selectedFile,
      format_archive: values.format_archive || null,
      change_number: values.change_number
        ? Number(values.change_number)
        : null,
    })
  }

  return (
    <Form {...form}>
      <form onSubmit={form.handleSubmit(handleSubmit)} noValidate>
        <Card>
          <CardHeader>
            <CardTitle>Новая версия</CardTitle>
          </CardHeader>

          <CardContent className="space-y-4">
            <FormField
              control={form.control}
              name="version"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Номер версии (обязательно)</FormLabel>
                  <FormControl>
                    <Input placeholder="v1.0" required {...field} />
                  </FormControl>
                  <FormMessage />
                </FormItem>
              )}
            />

            <FormField
              control={form.control}
              name="file"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Файл документа (обязательно)</FormLabel>
                  <FormControl>
                    <Input
                      type="file"
                      name={field.name}
                      ref={field.ref}
                      onBlur={field.onBlur}
                      onChange={(e) =>
                        field.onChange(e.target.files?.[0] ?? null)
                      }
                    />
                  </FormControl>
                  {file ? (
                    <p className="text-caption text-muted-foreground">
                      Выбран файл: {file.name}
                    </p>
                  ) : null}
                  <FormMessage />
                </FormItem>
              )}
            />

            <FormField
              control={form.control}
              name="format_archive"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Архивный формат</FormLabel>
                  <FormControl>
                    <Input placeholder="zip" {...field} />
                  </FormControl>
                  <FormMessage />
                </FormItem>
              )}
            />

            <FormField
              control={form.control}
              name="change_number"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Номер изменения</FormLabel>
                  <FormControl>
                    <Input
                      type="number"
                      min={0}
                      inputMode="numeric"
                      placeholder=""
                      {...field}
                    />
                  </FormControl>
                  <FormMessage />
                </FormItem>
              )}
            />
          </CardContent>

          <CardFooter className="gap-2">
            <Button type="submit" disabled={busy}>
              {busy ? "Загрузка…" : "Загрузить версию"}
            </Button>
            <Button
              variant="outline"
              type="button"
              onClick={onCancel}
              disabled={busy}
            >
              Отмена
            </Button>
          </CardFooter>
        </Card>
      </form>
    </Form>
  )
}
