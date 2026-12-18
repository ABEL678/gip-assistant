import { useForm } from "react-hook-form"
import { zodResolver } from "@hookform/resolvers/zod"
import { z } from "zod"
import { type DocumentLinkType } from "@/api/documentEnums"
import { useDocumentsByProject } from "@/hooks/useDocuments"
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
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"

const LINK_TYPE_VALUES = [
  "appendix",
  "reference",
  "replaces",
  "version_of",
] as const satisfies readonly DocumentLinkType[]

const LINK_TYPE_OPTIONS: { value: DocumentLinkType; label: string }[] = [
  { value: "appendix", label: "Приложение" },
  { value: "reference", label: "Ссылка" },
  { value: "replaces", label: "Заменяет" },
  { value: "version_of", label: "Версия" },
]

/**
 * Схема формы связи (Спека §4.3): обязательны целевой документ и тип связи.
 * Пустые значения проверяются superRefine — так Radix Select может держать
 * «ничего не выбрано» без недопустимого пустого пункта.
 */
const linkFormSchema = z
  .object({
    target_document_id: z.string(),
    link_type: z.string(),
  })
  .superRefine((values, ctx) => {
    if (!values.target_document_id) {
      ctx.addIssue({
        code: "custom",
        path: ["target_document_id"],
        message: "Выберите целевой документ",
      })
    }
    if (!LINK_TYPE_VALUES.includes(values.link_type as DocumentLinkType)) {
      ctx.addIssue({
        code: "custom",
        path: ["link_type"],
        message: "Выберите тип связи",
      })
    }
  })

type LinkFormValues = z.infer<typeof linkFormSchema>

const LINK_FORM_DEFAULTS: LinkFormValues = {
  target_document_id: "",
  link_type: "",
}

interface LinkFormProps {
  projectId: string
  currentDocumentId: string
  onSubmit: (payload: {
    target_document_id: string
    link_type: DocumentLinkType
  }) => void | Promise<void>
  onCancel: () => void
  isPending: boolean
}

export function LinkForm({
  projectId,
  currentDocumentId,
  onSubmit,
  onCancel,
  isPending,
}: LinkFormProps) {
  const { data: allDocuments } = useDocumentsByProject(projectId)

  const availableDocuments = (allDocuments ?? []).filter(
    (d) => d.id !== currentDocumentId,
  )
  const hasDocuments = availableDocuments.length > 0

  const form = useForm<LinkFormValues>({
    resolver: zodResolver(linkFormSchema),
    // Страница монтирует форму по `key` — синхронизация эффектом не нужна.
    defaultValues: LINK_FORM_DEFAULTS,
  })
  const busy = isPending || form.formState.isSubmitting

  const handleSubmit = async (values: LinkFormValues) => {
    if (isPending) return
    await onSubmit({
      target_document_id: values.target_document_id,
      link_type: values.link_type as DocumentLinkType,
    })
  }

  return (
    <Form {...form}>
      <form onSubmit={form.handleSubmit(handleSubmit)} noValidate>
        <Card>
          <CardHeader>
            <CardTitle>Новая связь</CardTitle>
          </CardHeader>

          <CardContent className="space-y-4">
            <FormField
              control={form.control}
              name="target_document_id"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Целевой документ (обязательно)</FormLabel>
                  <Select
                    value={field.value}
                    onValueChange={field.onChange}
                    disabled={!hasDocuments}
                  >
                    <FormControl>
                      <SelectTrigger className="w-full">
                        <SelectValue placeholder="Выберите документ" />
                      </SelectTrigger>
                    </FormControl>
                    <SelectContent>
                      {availableDocuments.map((doc) => (
                        <SelectItem key={doc.id} value={doc.id}>
                          {doc.document_name} ({doc.cipher})
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                  {!hasDocuments ? (
                    <p className="text-caption text-muted-foreground">
                      Нет других документов в проекте для связи
                    </p>
                  ) : null}
                  <FormMessage />
                </FormItem>
              )}
            />

            <FormField
              control={form.control}
              name="link_type"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Тип связи (обязательно)</FormLabel>
                  <Select
                    value={field.value}
                    onValueChange={field.onChange}
                    disabled={!hasDocuments}
                  >
                    <FormControl>
                      <SelectTrigger className="w-full">
                        <SelectValue placeholder="Выберите тип" />
                      </SelectTrigger>
                    </FormControl>
                    <SelectContent>
                      {LINK_TYPE_OPTIONS.map((opt) => (
                        <SelectItem key={opt.value} value={opt.value}>
                          {opt.label}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                  <FormMessage />
                </FormItem>
              )}
            />
          </CardContent>

          <CardFooter className="gap-2">
            <Button type="submit" disabled={busy || !hasDocuments}>
              {busy ? "Создание…" : "Создать связь"}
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
