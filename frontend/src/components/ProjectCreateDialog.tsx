import { useEffect } from "react"
import { useForm } from "react-hook-form"
import { zodResolver } from "@hookform/resolvers/zod"
import { z } from "zod"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import {
  Form,
  FormControl,
  FormField,
  FormItem,
  FormLabel,
  FormMessage,
} from "@/components/ui/form"
import { Input } from "@/components/ui/input"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { useToast } from "@/components/ToastHost"
import { API_ERROR_MESSAGES, toApiError } from "@/lib/apiError"
import { useCreateProject } from "@/hooks/useProjects"
import type {
  DataSecurityLevel,
  Project,
  ProjectCreate,
} from "@/api/projectsApi"
import type { StageType } from "@/api/releaseStageApi"
import { STAGE_TYPE_LABELS } from "@/api/spineDictionary"

/** Поля формы = поля тела POST /api/projects (API.md §POST /api/projects). */
const projectFormSchema = z.object({
  name: z
    .string()
    .trim()
    .min(1, "Укажите название проекта")
    .max(500, "Название не длиннее 500 символов"),
  code: z
    .string()
    .trim()
    .min(1, "Укажите код проекта")
    .max(50, "Код не длиннее 50 символов"),
  stage: z.enum(["PP", "PD", "RD"]),
  client: z.string().trim().max(300, "Заказчик не длиннее 300 символов"),
  contract_number: z
    .string()
    .trim()
    .max(100, "Номер договора не длиннее 100 символов"),
  data_security_level: z.enum(["green", "yellow", "red"]),
})

type ProjectFormValues = z.infer<typeof projectFormSchema>
type ProjectField = keyof ProjectFormValues

const PROJECT_FIELDS: ProjectField[] = [
  "name",
  "code",
  "stage",
  "client",
  "contract_number",
  "data_security_level",
]

const EMPTY_FORM: ProjectFormValues = {
  name: "",
  code: "",
  stage: "PD",
  client: "",
  contract_number: "",
  data_security_level: "green",
}

const STAGE_OPTIONS: StageType[] = ["PP", "PD", "RD"]

const DATA_SECURITY_LABELS: Record<DataSecurityLevel, string> = {
  green: "Зелёный — обезличенные и открытые данные",
  yellow: "Жёлтый — спецификации, ВОР, сметы после обезличивания",
  red: "Красный — полные комплекты ПД, ПДн, договоры с суммами",
}

const DATA_SECURITY_OPTIONS: DataSecurityLevel[] = ["green", "yellow", "red"]

const FORBIDDEN_MESSAGE =
  "Недостаточно прав: создавать проекты могут ГИП, руководитель группы, руководитель организации и администратор."

export interface ProjectCreateDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  onCreated: (project: Project) => void
}

export function ProjectCreateDialog({
  open,
  onOpenChange,
  onCreated,
}: ProjectCreateDialogProps) {
  const createProject = useCreateProject()
  const toast = useToast()

  const form = useForm<ProjectFormValues>({
    resolver: zodResolver(projectFormSchema),
    defaultValues: EMPTY_FORM,
  })

  const isPending = createProject.isPending || form.formState.isSubmitting

  // Каждое открытие — чистая форма без прошлых ошибок и значений.
  useEffect(() => {
    if (open) {
      form.reset(EMPTY_FORM)
      form.clearErrors()
    }
  }, [open, form])

  const handleOpenChange = (nextOpen: boolean) => {
    // Пока идёт запрос, диалог не закрывается (Escape/крестик/оверлей).
    if (createProject.isPending) return
    onOpenChange(nextOpen)
  }

  const onSubmit = async (values: ProjectFormValues) => {
    if (createProject.isPending) return
    // Прошлая серверная ошибка не должна висеть при новой попытке.
    form.clearErrors("root")

    const payload: ProjectCreate = {
      name: values.name.trim(),
      code: values.code.trim(),
      stage: values.stage,
      client: values.client.trim() || null,
      contract_number: values.contract_number.trim() || null,
      data_security_level: values.data_security_level,
    }

    try {
      const created = await createProject.mutateAsync(payload)
      toast.success("Проект создан", `«${created.name}» готов к работе`)
      form.reset(EMPTY_FORM)
      onCreated(created)
    } catch (error) {
      const apiErr = toApiError(error)

      if (apiErr.status === 422) {
        let hasFieldError = false
        for (const issue of apiErr.fields) {
          if (
            (PROJECT_FIELDS as string[]).includes(issue.field)
          ) {
            form.setError(issue.field as ProjectField, {
              type: "server",
              message: issue.message || "Проверьте значение поля",
            })
            hasFieldError = true
          }
        }
        const message = API_ERROR_MESSAGES.validation
        form.setError("root", {
          type: "server",
          message: hasFieldError ? message : (apiErr.detail ?? message),
        })
        toast.error("Проект не создан", message)
        return
      }

      if (apiErr.status === 409) {
        const message =
          apiErr.detail ?? "Проект с таким кодом уже существует"
        form.setError("code", { type: "server", message })
        form.setError("root", { type: "server", message })
        toast.error("Проект не создан", message)
        return
      }

      if (apiErr.status === 403) {
        const message = apiErr.detail ?? FORBIDDEN_MESSAGE
        form.setError("root", { type: "server", message })
        toast.error("Проект не создан", message)
        return
      }

      const message =
        apiErr.detail ?? "Не удалось создать проект. Повторите попытку позже"
      form.setError("root", { type: "server", message })
      toast.error("Проект не создан", message)
    }
  }

  const rootError = form.formState.errors.root?.message

  return (
    <Dialog open={open} onOpenChange={handleOpenChange}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Создать проект</DialogTitle>
          <DialogDescription>
            Укажите основные сведения. Стадия определяет стартовый набор
            разделов проекта.
          </DialogDescription>
        </DialogHeader>

        <Form {...form}>
          <form
            onSubmit={form.handleSubmit(onSubmit)}
            noValidate
            className="grid gap-4"
          >
            {rootError ? (
              <Alert variant="destructive">
                <AlertDescription>{rootError}</AlertDescription>
              </Alert>
            ) : null}

            <FormField
              control={form.control}
              name="name"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Название проекта (обязательно)</FormLabel>
                  <FormControl>
                    <Input placeholder="Например, Жилой комплекс на ул. Мира" {...field} />
                  </FormControl>
                  <FormMessage />
                </FormItem>
              )}
            />

            <FormField
              control={form.control}
              name="code"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Код проекта (обязательно)</FormLabel>
                  <FormControl>
                    <Input placeholder="Например, P-001" {...field} />
                  </FormControl>
                  <FormMessage />
                </FormItem>
              )}
            />

            <FormField
              control={form.control}
              name="stage"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Стадия (обязательно)</FormLabel>
                  <Select value={field.value} onValueChange={field.onChange}>
                    <FormControl>
                      <SelectTrigger className="w-full">
                        <SelectValue placeholder="Выберите стадию" />
                      </SelectTrigger>
                    </FormControl>
                    <SelectContent>
                      {STAGE_OPTIONS.map((stage) => (
                        <SelectItem key={stage} value={stage}>
                          {STAGE_TYPE_LABELS[stage]}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                  <FormMessage />
                </FormItem>
              )}
            />

            <FormField
              control={form.control}
              name="client"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Заказчик</FormLabel>
                  <FormControl>
                    <Input placeholder="Необязательно" {...field} />
                  </FormControl>
                  <FormMessage />
                </FormItem>
              )}
            />

            <FormField
              control={form.control}
              name="contract_number"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Номер договора</FormLabel>
                  <FormControl>
                    <Input placeholder="Необязательно" {...field} />
                  </FormControl>
                  <FormMessage />
                </FormItem>
              )}
            />

            <FormField
              control={form.control}
              name="data_security_level"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Уровень защиты данных</FormLabel>
                  <Select value={field.value} onValueChange={field.onChange}>
                    <FormControl>
                      <SelectTrigger className="w-full">
                        <SelectValue />
                      </SelectTrigger>
                    </FormControl>
                    <SelectContent>
                      {DATA_SECURITY_OPTIONS.map((level) => (
                        <SelectItem key={level} value={level}>
                          {DATA_SECURITY_LABELS[level]}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                  <FormMessage />
                </FormItem>
              )}
            />

            <DialogFooter>
              <Button
                type="button"
                variant="outline"
                onClick={() => onOpenChange(false)}
                disabled={isPending}
              >
                Отмена
              </Button>
              <Button type="submit" disabled={isPending}>
                {isPending ? "Создаю…" : "Создать проект"}
              </Button>
            </DialogFooter>
          </form>
        </Form>
      </DialogContent>
    </Dialog>
  )
}
