import { useState } from "react"
import axios from "axios"
import { useMutation } from "@tanstack/react-query"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { type LLMProviderName, type LLMSettingsRead } from "@/api/adminLlmApi"
import { login } from "@/api/authApi"
import { clearStoredToken, getStoredToken } from "@/api/client"
import {
  useCreateLlmSettings,
  useLlmProviders,
  useLlmStatus,
  useSwitchLlmProvider,
  useUpdateLlmSettings,
} from "@/hooks/useAdminLlm"

const PROVIDER_LABELS: Record<LLMProviderName, string> = {
  qwen: "Qwen (локальная)",
  openai_compatible: "OpenAI-совместимый",
}

function formatDate(value: string | null): string {
  if (!value) return "—"
  return new Date(value).toLocaleString("ru-RU")
}

function isUnauthorized(error: unknown): boolean {
  return axios.isAxiosError(error) && error.response?.status === 401
}

/**
 * Временная мини-форма входа (до полноценного UI логина вехи 6):
 * email/password → POST /api/auth/login → токен в localStorage "gip_token".
 */
function AdminLoginForm({ onSuccess }: { onSuccess: () => void }) {
  const [email, setEmail] = useState("")
  const [password, setPassword] = useState("")

  const mutation = useMutation({
    mutationFn: () => login(email.trim(), password),
    onSuccess: () => onSuccess(),
  })

  return (
    <div className="mx-auto max-w-sm py-12">
      <Card>
        <CardHeader>
          <CardTitle>Вход в админку LLM</CardTitle>
        </CardHeader>
        <CardContent>
          <form
            className="space-y-4"
            onSubmit={(e) => {
              e.preventDefault()
              if (email.trim() && password) {
                mutation.mutate()
              }
            }}
          >
            <div>
              <Label>Email</Label>
              <Input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="admin@example.com"
                autoComplete="username"
              />
            </div>
            <div>
              <Label>Пароль</Label>
              <Input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete="current-password"
              />
            </div>

            {mutation.isError && (
              <Alert variant="destructive">
                <AlertDescription>Неверный email или пароль</AlertDescription>
              </Alert>
            )}

            <Button type="submit" disabled={mutation.isPending}>
              {mutation.isPending ? "Вход..." : "Войти"}
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  )
}

function StatusCard() {
  const { data: status, isLoading, isError, error } = useLlmStatus()

  if (isLoading) {
    return <div className="text-muted-foreground">Загрузка статуса...</div>
  }

  if (isError) {
    if (isUnauthorized(error)) return null
    return (
      <Alert variant="destructive">
        <AlertDescription>Ошибка статуса LLM</AlertDescription>
      </Alert>
    )
  }

  if (!status) return null

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-3">
          Статус LLM
          <Badge variant={status.healthy ? "default" : "destructive"}>
            {status.healthy ? "Доступен" : "Недоступен"}
          </Badge>
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-2 text-sm">
        {status.provider ? (
          <>
            <div>
              <span className="text-muted-foreground">Провайдер: </span>
              <Badge variant="secondary">
                {PROVIDER_LABELS[status.provider] ?? status.provider}
              </Badge>
            </div>
            <div>
              <span className="text-muted-foreground">Модель: </span>
              <code className="rounded bg-muted px-1.5 py-0.5 font-mono text-xs">
                {status.model_name}
              </code>
            </div>
            <div>
              <span className="text-muted-foreground">Активна с: </span>
              {formatDate(status.updated_at)}
            </div>
          </>
        ) : (
          <div className="text-muted-foreground">
            Активный провайдер не настроен
          </div>
        )}
      </CardContent>
    </Card>
  )
}

interface SettingsFormState {
  editingId: string | null
  provider: LLMProviderName
  modelName: string
  baseUrl: string
  apiKey: string
  paramsText: string
}

const EMPTY_FORM: SettingsFormState = {
  editingId: null,
  provider: "qwen",
  modelName: "",
  baseUrl: "",
  apiKey: "",
  paramsText: "{}",
}

function SettingsForm({ form, setForm }: {
  form: SettingsFormState
  setForm: (form: SettingsFormState) => void
}) {
  const createMutation = useCreateLlmSettings()
  const updateMutation = useUpdateLlmSettings()
  const [paramsError, setParamsError] = useState<string | null>(null)

  const isPending = createMutation.isPending || updateMutation.isPending
  const mutationError = createMutation.error ?? updateMutation.error

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    if (!form.modelName.trim()) return

    let params: Record<string, unknown>
    try {
      params = form.paramsText.trim()
        ? (JSON.parse(form.paramsText) as Record<string, unknown>)
        : {}
    } catch {
      setParamsError("Параметры должны быть валидным JSON")
      return
    }
    setParamsError(null)

    const onSuccess = () => setForm(EMPTY_FORM)

    if (form.editingId) {
      updateMutation.mutate(
        {
          settingsId: form.editingId,
          payload: {
            provider: form.provider,
            model_name: form.modelName.trim(),
            base_url: form.baseUrl.trim() || null,
            params,
            // Пустой ключ = «не менять ключ».
            api_key: form.apiKey.trim() || null,
          },
        },
        { onSuccess },
      )
      return
    }

    createMutation.mutate(
      {
        provider: form.provider,
        model_name: form.modelName.trim(),
        base_url: form.baseUrl.trim() || null,
        params,
        api_key: form.apiKey.trim() || null,
      },
      { onSuccess },
    )
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>
          {form.editingId ? "Изменить настройку" : "Новая настройка"}
        </CardTitle>
      </CardHeader>
      <CardContent>
        <form className="space-y-4" onSubmit={handleSubmit}>
          <div>
            <Label>Провайдер</Label>
            <Select
              value={form.provider}
              onValueChange={(value) =>
                setForm({ ...form, provider: value as LLMProviderName })
              }
            >
              <SelectTrigger className="w-full">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="qwen">Qwen (локальная)</SelectItem>
                <SelectItem value="openai_compatible">
                  OpenAI-совместимый
                </SelectItem>
              </SelectContent>
            </Select>
          </div>

          <div>
            <Label>Модель *</Label>
            <Input
              value={form.modelName}
              onChange={(e) => setForm({ ...form, modelName: e.target.value })}
              placeholder="qwen2.5:7b"
            />
          </div>

          <div>
            <Label>Base URL</Label>
            <Input
              value={form.baseUrl}
              onChange={(e) => setForm({ ...form, baseUrl: e.target.value })}
              placeholder="https://api.provod.ai/v1"
            />
            <p className="mt-1 text-xs text-muted-foreground">
              Обязателен для OpenAI-совместимого провайдера
            </p>
          </div>

          <div>
            <Label>API-ключ</Label>
            <Input
              type="password"
              value={form.apiKey}
              onChange={(e) => setForm({ ...form, apiKey: e.target.value })}
              placeholder="пусто — не менять"
              autoComplete="new-password"
            />
          </div>

          <div>
            <Label>Параметры (JSON)</Label>
            <Input
              value={form.paramsText}
              onChange={(e) => setForm({ ...form, paramsText: e.target.value })}
              placeholder='{"temperature": 0.2}'
            />
          </div>

          {paramsError && (
            <Alert variant="destructive">
              <AlertDescription>{paramsError}</AlertDescription>
            </Alert>
          )}

          {mutationError && (
            <Alert variant="destructive">
              <AlertDescription>
                {axios.isAxiosError(mutationError)
                  ? String(mutationError.response?.data?.detail ?? mutationError.message)
                  : "Не удалось сохранить настройки"}
              </AlertDescription>
            </Alert>
          )}

          <div className="flex gap-2">
            <Button type="submit" disabled={isPending}>
              {isPending ? "Сохранение..." : "Сохранить"}
            </Button>
            {form.editingId && (
              <Button
                type="button"
                variant="outline"
                onClick={() => setForm(EMPTY_FORM)}
              >
                Отмена
              </Button>
            )}
          </div>
        </form>
      </CardContent>
    </Card>
  )
}

function ProvidersTable({
  rows,
  onEdit,
}: {
  rows: LLMSettingsRead[]
  onEdit: (row: LLMSettingsRead) => void
}) {
  const switchMutation = useSwitchLlmProvider()

  if (rows.length === 0) {
    return (
      <div className="py-6 text-center text-muted-foreground">
        Провайдеры не настроены
      </div>
    )
  }

  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Провайдер</TableHead>
          <TableHead>Модель</TableHead>
          <TableHead>Base URL</TableHead>
          <TableHead>Ключ</TableHead>
          <TableHead>Активна</TableHead>
          <TableHead>Обновлена</TableHead>
          <TableHead />
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((row) => (
          <TableRow key={row.id}>
            <TableCell>{PROVIDER_LABELS[row.provider] ?? row.provider}</TableCell>
            <TableCell>
              <code className="font-mono text-xs">{row.model_name}</code>
            </TableCell>
            <TableCell className="text-muted-foreground">
              {row.base_url ?? "—"}
            </TableCell>
            <TableCell>
              {row.api_key_last4 ? `•••• ${row.api_key_last4}` : "—"}
            </TableCell>
            <TableCell>
              {row.is_active ? (
                <Badge>Активна</Badge>
              ) : (
                <span className="text-muted-foreground">нет</span>
              )}
            </TableCell>
            <TableCell className="text-muted-foreground">
              {formatDate(row.updated_at)}
            </TableCell>
            <TableCell className="flex gap-2">
              <Button variant="outline" size="sm" onClick={() => onEdit(row)}>
                Изменить
              </Button>
              {!row.is_active && (
                <Button
                  size="sm"
                  disabled={switchMutation.isPending}
                  onClick={() => switchMutation.mutate(row.id)}
                >
                  Сделать активным
                </Button>
              )}
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}

export function AdminLLMPage() {
  const [hasToken, setHasToken] = useState(() => Boolean(getStoredToken()))
  const [form, setForm] = useState<SettingsFormState>(EMPTY_FORM)

  const providersQuery = useLlmProviders()

  if (!hasToken || isUnauthorized(providersQuery.error)) {
    return (
      <AdminLoginForm
        onSuccess={() => {
          setHasToken(true)
          void providersQuery.refetch()
        }}
      />
    )
  }

  const handleEdit = (row: LLMSettingsRead) => {
    setForm({
      editingId: row.id,
      provider: row.provider,
      modelName: row.model_name,
      baseUrl: row.base_url ?? "",
      apiKey: "",
      paramsText: JSON.stringify(row.params ?? {}),
    })
  }

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold">Админка LLM</h1>
        <Button
          variant="outline"
          size="sm"
          onClick={() => {
            clearStoredToken()
            setHasToken(false)
          }}
        >
          Выйти
        </Button>
      </div>

      <StatusCard />

      <Card>
        <CardHeader>
          <CardTitle>Провайдеры</CardTitle>
        </CardHeader>
        <CardContent>
          {providersQuery.isLoading ? (
            <div className="text-muted-foreground">Загрузка...</div>
          ) : (
            <ProvidersTable
              rows={providersQuery.data ?? []}
              onEdit={handleEdit}
            />
          )}
        </CardContent>
      </Card>

      <SettingsForm form={form} setForm={setForm} />
    </div>
  )
}
