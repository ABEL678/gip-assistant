import { useState } from "react"
import { Link } from "react-router-dom"
import { useForm, useWatch } from "react-hook-form"
import { zodResolver } from "@hookform/resolvers/zod"
import { z } from "zod"
import {
  CircleCheck,
  CircleX,
  Eye,
  EyeOff,
  Lock,
  Server,
  TriangleAlert,
} from "lucide-react"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import {
  Form,
  FormControl,
  FormDescription,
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
import { Skeleton } from "@/components/ui/skeleton"
import {
  Table,
  TableBody,
  TableCaption,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { ConfirmDialog } from "@/components/ConfirmDialog"
import { EmptyState } from "@/components/EmptyState"
import { RegistryError } from "@/components/RegistryError"
import { RegistrySkeleton } from "@/components/RegistrySkeleton"
import { StatusBadge } from "@/components/StatusBadge"
import {
  DataSecurityLegend,
  PlacementBadge,
} from "@/components/AiSecurity"
import { useToast } from "@/components/ToastHost"
import { type LLMProviderName, type LLMSettingsRead } from "@/api/adminLlmApi"
import { AUTH_LABELS } from "@/api/authDictionary"
import { useAuth } from "@/auth/AuthContext"
import {
  useCreateLlmSettings,
  useLlmProviders,
  useLlmStatus,
  useSwitchLlmProvider,
  useUpdateLlmSettings,
} from "@/hooks/useAdminLlm"
import { toApiError } from "@/lib/apiError"
import { jsonObjectField, parseJsonObject } from "@/lib/validation/common"
import {
  PROVIDER_LABELS,
  describeLlmSettings,
  describeLlmStatus,
} from "@/lib/aiSecurity"

/** Значения `LLMProviderName` в порядке отображения. */
const PROVIDER_VALUES = [
  "qwen",
  "openai_compatible",
] as const satisfies readonly LLMProviderName[]

function formatDate(value: string | null): string {
  if (!value) return "—"
  return new Date(value).toLocaleString("ru-RU")
}

/**
 * Текст ошибки мутации: 403 → «Нет доступа» (с текстом роли/операции из
 * `detail`), 404 → «Объект не найден», остальное — `detail` или фаблонный
 * текст экрана (Спека §4.7, §6.4).
 */
function mutationErrorText(error: unknown, fallback: string): string {
  const apiErr = toApiError(error)
  if (apiErr.status === 403) {
    return apiErr.detail ? `Нет доступа: ${apiErr.detail}` : "Нет доступа"
  }
  if (apiErr.status === 404) return "Объект не найден"
  return apiErr.detail ?? fallback
}

/** Раздел «Статус LLM»: независимый блок со своим состоянием (Спека §10). */
function StatusCard() {
  const { data: status, isPending, isError, error, refetch } = useLlmStatus()
  // `LLMStatusRead` не содержит placement — контур берём из активной строки
  // настроек; без неё/при null placement показываем «не задано (неизвестно)».
  const providersQuery = useLlmProviders()

  if (isPending) {
    return (
      <Card role="status" aria-busy="true" aria-label="Загрузка статуса LLM">
        <span className="sr-only">Загрузка статуса LLM…</span>
        <CardHeader>
          <Skeleton className="h-5 w-40" />
        </CardHeader>
        <CardContent className="space-y-3">
          <Skeleton className="h-4 w-1/2" />
          <Skeleton className="h-4 w-2/3" />
          <Skeleton className="h-4 w-1/3" />
        </CardContent>
      </Card>
    )
  }

  if (isError) {
    // 401 разбирает apiClient (refresh); экран его не показывает (Спека §6.4).
    if (toApiError(error).status === 401) return null
    return (
      <RegistryError
        error={error}
        fallbackTitle="Не удалось загрузить статус LLM"
        onRetry={() => {
          void refetch()
        }}
      />
    )
  }

  if (!status) return null

  const view = describeLlmStatus(status, providersQuery.data ?? [])
  const placementPending = providersQuery.isPending
  const placement = placementPending
    ? {
        key: "unknown" as const,
        label: "Загрузка…",
        tone: "wait" as const,
        description: "Список настроек провайдеров загружается.",
      }
    : view.placement

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-3">
          Статус LLM
          <StatusBadge
            tone={status.healthy ? "done" : "attention"}
            icon={status.healthy ? <CircleCheck /> : <CircleX />}
            label={status.healthy ? "Доступен" : "Недоступен"}
          />
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-3 text-body">
        <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1.5">
          <dt className="text-muted-foreground">Провайдер</dt>
          <dd>
            {status.provider ? (
              <Badge variant="secondary">{view.providerLabel}</Badge>
            ) : (
              <span>{view.providerLabel}</span>
            )}
          </dd>
          <dt className="text-muted-foreground">Модель</dt>
          <dd>
            {view.modelLabel !== "не задано" ? (
              <code className="break-all rounded-sm bg-muted px-1.5 py-0.5 font-mono text-caption">
                {view.modelLabel}
              </code>
            ) : (
              <span>{view.modelLabel}</span>
            )}
          </dd>
          <dt className="text-muted-foreground">Контур</dt>
          <dd>
            <PlacementBadge placement={placement} />
          </dd>
          <dt className="text-muted-foreground">Допустимый класс данных</dt>
          <dd>{placementPending ? "Загрузка…" : view.policy.allowedDataClasses}</dd>
          <dt className="text-muted-foreground">Доступность в РФ</dt>
          <dd>{view.policy.rfAvailability}</dd>
          {status.provider ? (
            <>
              <dt className="text-muted-foreground">Активна с</dt>
              <dd className="tabular-nums">{formatDate(status.updated_at)}</dd>
            </>
          ) : null}
        </dl>
        {!status.provider ? (
          <p className="text-muted-foreground">
            Активный провайдер не задан — провайдер, модель и контур не
            определены; LLM-вызовы запрещены (fail-closed).
          </p>
        ) : null}
      </CardContent>
    </Card>
  )
}

/**
 * Схема формы настройки (Спека §4.3): провайдер — из перечисления DTO,
 * модель обязательна, параметры — JSON-объект (пусто → `{}`), ключ и
 * base URL необязательны (пустой ключ = «не менять ключ»).
 */
const settingsFormSchema = z.object({
  provider: z.enum(PROVIDER_VALUES),
  modelName: z.string().trim().min(1, "Укажите модель"),
  baseUrl: z.string(),
  apiKey: z.string(),
  paramsText: jsonObjectField("Параметры должны быть валидным JSON"),
})

type SettingsFormValues = z.infer<typeof settingsFormSchema>

type SettingsField = keyof SettingsFormValues

/** Имена полей API → имена полей формы (маппинг 422 `detail[]`, Спека §4.3). */
const API_FIELD_TO_FORM: Record<string, SettingsField> = {
  provider: "provider",
  model_name: "modelName",
  base_url: "baseUrl",
  api_key: "apiKey",
  params: "paramsText",
}

/** Начальные значения: create — пустые, edit — из выбранной настройки. */
function settingsDefaults(row: LLMSettingsRead | null): SettingsFormValues {
  return {
    provider: row?.provider ?? "qwen",
    modelName: row?.model_name ?? "",
    baseUrl: row?.base_url ?? "",
    apiKey: "",
    paramsText: JSON.stringify(row?.params ?? {}),
  }
}

interface SettingsFormProps {
  /** Редактируемая настройка; `null` — создание новой. */
  editing: LLMSettingsRead | null
  /** Сохранено/отменено — страница сбрасывает выбор настройки (форма монтируется по `key`). */
  onDone: () => void
}

/**
 * Форма настройки провайдера/модели (Спека §4.3, §5.5).
 *
 * RHF+zod через `ui/form`; DTO и payload прежние (`LLMSettingsCreate` /
 * `LLMSettingsUpdate`), 422 `detail[]` мапится в поля, двойной submit
 * блокируется. Значение секретного поля не показывается; раскрытие — по
 * явному действию (глаз), после сохранения видны только последние 4 символа.
 */
function SettingsForm({ editing, onDone }: SettingsFormProps) {
  const toast = useToast()
  const createMutation = useCreateLlmSettings()
  const updateMutation = useUpdateLlmSettings()
  const [serverError, setServerError] = useState<string | null>(null)
  const [showKey, setShowKey] = useState(false)

  const form = useForm<SettingsFormValues>({
    resolver: zodResolver(settingsFormSchema),
    // Страница монтирует форму по `key` выбранной настройки — синхронизация
    // значений эффектом не нужна.
    defaultValues: settingsDefaults(editing),
  })
  const selectedProvider = useWatch({ control: form.control, name: "provider" })
  const busy =
    createMutation.isPending ||
    updateMutation.isPending ||
    form.formState.isSubmitting

  const handleSubmit = async (values: SettingsFormValues) => {
    // Пока запрос в полёте, кнопка disabled (`isSubmitting`/`isPending`).
    if (busy) return
    setServerError(null)

    // JSON уже проверен схемой: пустая строка → {}, иначе распарсенный объект.
    const params = parseJsonObject(values.paramsText.trim()) ?? {}
    const payload = {
      provider: values.provider,
      model_name: values.modelName.trim(),
      base_url: values.baseUrl.trim() || null,
      params,
      // Пустой ключ = «не менять ключ».
      api_key: values.apiKey.trim() || null,
    }
    const description = `${PROVIDER_LABELS[payload.provider]} · ${payload.model_name}`

    try {
      if (editing) {
        await updateMutation.mutateAsync({ settingsId: editing.id, payload })
        toast.success("Настройка изменена", description)
      } else {
        await createMutation.mutateAsync(payload)
        toast.success("Настройка создана", description)
      }
      form.reset(settingsDefaults(null))
      setShowKey(false)
      onDone()
    } catch (err) {
      for (const item of toApiError(err).fields) {
        const field = API_FIELD_TO_FORM[item.field]
        if (field) form.setError(field, { type: "server", message: item.message })
      }
      const message = mutationErrorText(err, "Не удалось сохранить настройки")
      setServerError(message)
      toast.error("Настройки не сохранены", message)
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>
          {editing ? "Изменить настройку" : "Новая настройка"}
        </CardTitle>
        <CardDescription>
          Провайдер, модель и параметры. Ключ хранится в зашифрованном виде и
          не показывается после сохранения.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <Form {...form}>
          <form
            className="space-y-4"
            onSubmit={form.handleSubmit(handleSubmit)}
            noValidate
          >
            {serverError ? (
              <Alert variant="destructive">
                <AlertDescription>{serverError}</AlertDescription>
              </Alert>
            ) : null}

            {/* G-F03/FR-22: смена провайдера — изменение аттестованного контура. */}
            {editing && selectedProvider !== editing.provider ? (
              <Alert>
                <TriangleAlert aria-hidden="true" />
                <AlertDescription>
                  Провайдер изменён: смена провайдера требует повторной
                  аттестации нового контура (FR-22).
                </AlertDescription>
              </Alert>
            ) : null}

            <FormField
              control={form.control}
              name="provider"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Провайдер</FormLabel>
                  <Select value={field.value} onValueChange={field.onChange}>
                    <FormControl>
                      <SelectTrigger className="w-full">
                        <SelectValue />
                      </SelectTrigger>
                    </FormControl>
                    <SelectContent>
                      {PROVIDER_VALUES.map((value) => (
                        <SelectItem key={value} value={value}>
                          {PROVIDER_LABELS[value]}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                  <FormDescription>
                    Контур (локальный или внешний) определяется размещением
                    настройки; пока оно не задано, контур отображается как
                    «неизвестно». Смена провайдера или модели требует
                    повторной аттестации (FR-22).
                  </FormDescription>
                  <FormMessage />
                </FormItem>
              )}
            />

            <FormField
              control={form.control}
              name="modelName"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Модель (обязательно)</FormLabel>
                  <FormControl>
                    <Input placeholder="qwen2.5:7b" {...field} />
                  </FormControl>
                  <FormMessage />
                </FormItem>
              )}
            />

            <FormField
              control={form.control}
              name="baseUrl"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Base URL</FormLabel>
                  <FormControl>
                    <Input placeholder="https://api.provod.ai/v1" {...field} />
                  </FormControl>
                  <FormDescription>
                    Обязателен для OpenAI-совместимого провайдера
                  </FormDescription>
                  <FormMessage />
                </FormItem>
              )}
            />

            <FormField
              control={form.control}
              name="apiKey"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>API-ключ</FormLabel>
                  <div className="relative">
                    <FormControl>
                      <Input
                        type={showKey ? "text" : "password"}
                        placeholder="пусто — не менять"
                        autoComplete="new-password"
                        className="pr-10"
                        {...field}
                      />
                    </FormControl>
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon-sm"
                      className="absolute right-1 top-1/2 -translate-y-1/2"
                      aria-label={showKey ? "Скрыть ключ" : "Показать ключ"}
                      aria-pressed={showKey}
                      onClick={() => setShowKey((visible) => !visible)}
                    >
                      {showKey ? (
                        <EyeOff aria-hidden="true" />
                      ) : (
                        <Eye aria-hidden="true" />
                      )}
                    </Button>
                  </div>
                  <FormDescription>
                    Пустое поле — ключ не меняется; после сохранения видны
                    только последние 4 символа.
                  </FormDescription>
                  <FormMessage />
                </FormItem>
              )}
            />

            <FormField
              control={form.control}
              name="paramsText"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Параметры (JSON)</FormLabel>
                  <FormControl>
                    <Input placeholder='{"temperature": 0.2}' {...field} />
                  </FormControl>
                  <FormDescription>
                    JSON-объект; пустое поле — без параметров.
                  </FormDescription>
                  <FormMessage />
                </FormItem>
              )}
            />

            <div className="flex flex-wrap gap-2">
              <Button type="submit" disabled={busy}>
                {busy ? "Сохранение…" : "Сохранить"}
              </Button>
              {editing ? (
                <Button
                  type="button"
                  variant="outline"
                  disabled={busy}
                  onClick={onDone}
                >
                  Отмена
                </Button>
              ) : null}
            </div>
          </form>
        </Form>
      </CardContent>
    </Card>
  )
}

interface ProvidersTableProps {
  rows: LLMSettingsRead[]
  onEdit: (row: LLMSettingsRead) => void
  onSwitch: (row: LLMSettingsRead) => void
}

function ProvidersTable({ rows, onEdit, onSwitch }: ProvidersTableProps) {
  return (
    <Table>
      <TableCaption className="sr-only">Настройки провайдеров LLM</TableCaption>
      <TableHeader>
        <TableRow className="bg-surface-sunken hover:bg-surface-sunken">
          <TableHead scope="col">Провайдер</TableHead>
          <TableHead scope="col">Контур и допустимый класс данных</TableHead>
          <TableHead scope="col">Модель</TableHead>
          <TableHead scope="col">Base URL</TableHead>
          <TableHead scope="col">Ключ</TableHead>
          <TableHead scope="col">Активна</TableHead>
          <TableHead scope="col">Обновлена</TableHead>
          <TableHead scope="col">
            <span className="sr-only">Действия</span>
          </TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((row) => {
          const view = describeLlmSettings(row)
          return (
            <TableRow key={row.id}>
              <TableCell>{view.providerLabel}</TableCell>
              <TableCell>
                <div className="min-w-[15rem] space-y-1">
                  <PlacementBadge placement={view.placement} />
                  <p className="text-caption text-muted-foreground">
                    Допустимый класс данных: {view.policy.allowedDataClasses}
                  </p>
                  <p className="text-caption text-muted-foreground">
                    Доступность в РФ: {view.policy.rfAvailability}
                  </p>
                </div>
              </TableCell>
              <TableCell>
                <code className="font-mono text-caption">
                  {view.modelLabel}
                </code>
              </TableCell>
              <TableCell className="text-muted-foreground">
                {row.base_url ?? "—"}
              </TableCell>
              <TableCell>
                {row.api_key_last4 ? `•••• ${row.api_key_last4}` : "—"}
              </TableCell>
              <TableCell>
                {row.is_active ? (
                  <StatusBadge
                    tone="done"
                    icon={<CircleCheck />}
                    label="Активна"
                  />
                ) : (
                  <span className="text-muted-foreground">нет</span>
                )}
              </TableCell>
              <TableCell className="text-muted-foreground tabular-nums">
                {formatDate(row.updated_at)}
              </TableCell>
              <TableCell>
                <div className="flex gap-2">
                  <Button
                    variant="outline"
                    size="sm"
                    aria-label={`Изменить настройку: ${view.modelLabel}`}
                    onClick={() => onEdit(row)}
                  >
                    Изменить
                  </Button>
                  {!row.is_active ? (
                    <Button
                      size="sm"
                      aria-label={`Сделать активной настройку: ${view.modelLabel}`}
                      onClick={() => onSwitch(row)}
                    >
                      Сделать активным
                    </Button>
                  ) : null}
                </div>
              </TableCell>
            </TableRow>
          )
        })}
      </TableBody>
    </Table>
  )
}

function AdminLlmContent() {
  const toast = useToast()
  const providersQuery = useLlmProviders()
  const switchMutation = useSwitchLlmProvider()
  const [editing, setEditing] = useState<LLMSettingsRead | null>(null)
  const [switchTarget, setSwitchTarget] = useState<LLMSettingsRead | null>(null)

  const providers = providersQuery.data ?? []

  // Переключение активного провайдера — с подтверждением последствий
  // (Спека §5.5): меняется модель, через которую пойдут новые запросы.
  const confirmSwitch = async () => {
    const target = switchTarget
    if (!target || switchMutation.isPending) return
    try {
      await switchMutation.mutateAsync(target.id)
      toast.success(
        "Активный провайдер изменён",
        `${PROVIDER_LABELS[target.provider]} · ${target.model_name}`,
      )
    } catch (err) {
      toast.error(
        "Провайдер не переключён",
        mutationErrorText(err, "Не удалось переключить провайдера"),
      )
    } finally {
      setSwitchTarget(null)
    }
  }

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <h1 className="text-display">Админка LLM</h1>

      {/* G-F03: у админки нет выбранного проекта — показываем легенду
          светофора, по которой уровень проекта ограничивает вызовы LLM. */}
      <Card>
        <CardHeader>
          <CardTitle>Светофор данных проекта</CardTitle>
          <CardDescription>
            Уровень данных проекта определяет, какие LLM-вызовы допустимы.
            Проверка выполняется сервером до вызова (fail-closed); маркировка
            в интерфейсе её не заменяет.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <DataSecurityLegend />
        </CardContent>
      </Card>

      <StatusCard />

      <Card>
        <CardHeader>
          <CardTitle>Провайдеры</CardTitle>
          <CardDescription>
            Настройки провайдеров и моделей. Активной может быть только одна
            настройка.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {providersQuery.isPending ? (
            <RegistrySkeleton rows={3} cols={8} />
          ) : providersQuery.isError ? (
            <RegistryError
              error={providersQuery.error}
              fallbackTitle="Не удалось загрузить провайдеров"
              onRetry={() => {
                void providersQuery.refetch()
              }}
            />
          ) : providers.length === 0 ? (
            <EmptyState
              icon={<Server />}
              title="Настройки не заведены"
              hint="Создайте настройку в форме ниже — после этого её можно будет сделать активной."
            />
          ) : (
            <ProvidersTable
              rows={providers}
              onEdit={setEditing}
              onSwitch={setSwitchTarget}
            />
          )}
        </CardContent>
      </Card>

      <SettingsForm
        key={editing?.id ?? "new"}
        editing={editing}
        onDone={() => setEditing(null)}
      />

      <ConfirmDialog
        open={switchTarget !== null}
        title={
          switchTarget
            ? `Сделать провайдера «${switchTarget.model_name}» активным?`
            : "Сменить активного провайдера?"
        }
        description="Новые запросы к модели пойдут через эту настройку. Прежняя настройка останется в списке, но перестанет быть активной. Смена провайдера или модели — изменение аттестованного контура ИИ: убедитесь, что новая настройка прошла аттестацию (FR-22)."
        confirmLabel="Сделать активным"
        pending={switchMutation.isPending}
        onConfirm={() => {
          void confirmSwitch()
        }}
        onCancel={() => {
          if (!switchMutation.isPending) setSwitchTarget(null)
        }}
      />
    </div>
  )
}

/**
 * Админка LLM. Доступ — только `is_admin` (глобальная сессия).
 * Штатный guard — AdminRoute; здесь дублирующая проверка на 403.
 */
export function AdminLLMPage() {
  const { isAdmin } = useAuth()

  if (!isAdmin) {
    return (
      <EmptyState
        icon={<Lock />}
        title="Нет доступа"
        hint={AUTH_LABELS.adminRequired}
        action={
          <Button asChild variant="outline">
            <Link to="/">К списку проектов</Link>
          </Button>
        }
      />
    )
  }

  return <AdminLlmContent />
}
