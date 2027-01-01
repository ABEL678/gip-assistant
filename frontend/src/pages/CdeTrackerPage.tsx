import { useCallback, useMemo } from "react"
import { Link, useParams, useSearchParams } from "react-router-dom"
import { useQuery } from "@tanstack/react-query"
import { ArrowLeft } from "lucide-react"
import { projectsApi } from "@/api/projectsApi"
import {
  type CdeCategory,
  type CdeComment,
} from "@/api/cdeApi"
import { useAuth } from "@/auth/AuthContext"
import { useToast } from "@/components/ToastHost"
import { CdeFilterBar } from "@/components/cde/CdeFilterBar"
import { CdeCommentsTable } from "@/components/cde/CdeCommentsTable"
import { CdeExportButtons } from "@/components/cde/CdeExportButtons"
import { CdePlanTab } from "@/components/cde/CdePlanTab"
import {
  useCdeAuthors,
  useCdeComments,
  useCdeDeadlines,
  useCdeDynamics,
  useCdeFilters,
  useCdeMeta,
  useCdeSummary,
  useCdeSync,
  useCdeSyncLog,
  useCdeUpdateCategory,
} from "@/hooks/useCde"
import {
  EMPTY_CDE_FILTERS,
  cdeFiltersToApi,
  cdeFiltersToSearchParams,
  parseCdeFilters,
  type CdeFilterState,
} from "@/lib/cdeFilters"
import { nextCdeSort, type CdeSortOrder } from "@/lib/cdeTable"
import { toApiError } from "@/lib/apiError"
import { canWrite } from "@/lib/permissions"
import { Badge } from "@/components/ui/badge"
import { Button, buttonVariants } from "@/components/ui/button"
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import { Skeleton } from "@/components/ui/skeleton"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { EmptyState } from "@/components/EmptyState"
import { ErrorState } from "@/components/ErrorState"

/**
 * Раздел «CDE-tracker» проекта: `/projects/:id/cde`.
 *
 * Вкладки — `?tab=registry|summary|dynamics|authors|deadlines|management`
 * (по умолчанию `registry`). Фильтры хранятся в URL (`?discipline=…&q=…`),
 * ссылка воспроизводит вид раздела. Доступ к проекту — существующий
 * `GET /api/projects/{id}` (как у «Агентов»); права записи — `canWrite`.
 *
 * Все цифры/страницы приходят готовыми с сервера (`/api/cde/*`):
 * реестр — серверная пагинация, аналитика — единый фильтр-бар.
 */

const TABS = [
  { key: "registry", label: "Замечания" },
  { key: "plan", label: "План выдачи" },
  { key: "summary", label: "Сводка" },
  { key: "dynamics", label: "Динамика" },
  { key: "authors", label: "Авторы" },
  { key: "deadlines", label: "Сроки" },
  { key: "management", label: "Управление" },
] as const

type TabKey = (typeof TABS)[number]["key"]

function isTabKey(value: string): value is TabKey {
  return TABS.some((t) => t.key === value)
}

function PageSkeleton() {
  return (
    <div className="space-y-4" role="status" aria-live="polite">
      <span className="sr-only">Загрузка CDE-tracker</span>
      <Skeleton className="h-8 w-56" />
      <Skeleton className="h-4 w-96 max-w-full" />
      <Skeleton className="h-14 w-full" />
      <Skeleton className="h-64 w-full" />
    </div>
  )
}

function ApiErrorBlock({
  error,
  onRetry,
  title,
}: {
  error: unknown
  onRetry?: () => void
  title?: string
}) {
  const apiErr = toApiError(error)
  return (
    <ErrorState
      message={title ?? apiErr.detail ?? "Не удалось загрузить данные CDE-tracker"}
      detail={apiErr.status ? `HTTP ${apiErr.status}` : undefined}
      onRetry={onRetry}
    />
  )
}

// ---------- Реестр замечаний ----------

function RegistryTab({
  projectId,
  filters,
  page,
  sort,
  order,
  onPageChange,
  onSortChange,
  allowWrite,
}: {
  projectId: string
  filters: CdeFilterState
  page: number
  sort: string
  order: "asc" | "desc"
  onPageChange: (page: number) => void
  onSortChange: (sort: string, order: "asc" | "desc") => void
  allowWrite: boolean
}) {
  const toast = useToast()
  const apiFilters = useMemo(() => cdeFiltersToApi(filters), [filters])
  const pageSize = 50
  const query = useCdeComments(projectId, {
    ...apiFilters,
    page,
    page_size: pageSize,
    sort,
    order,
  })
  const updateCategory = useCdeUpdateCategory(projectId)

  const handleCategory = useCallback(
    (comment: CdeComment, category: CdeCategory) => {
      updateCategory.mutate(
        {
          commentId: comment.id,
          category,
          version: comment.category_version,
        },
        {
          onSuccess: () => {
            toast.success("Категория сохранена")
          },
          onError: (err) => {
            const apiErr = toApiError(err)
            if (apiErr.status === 409) {
              toast.error(
                "Конфликт версий",
                apiErr.detail ??
                  "Замечание изменено другим пользователем. Перезагрузите данные.",
              )
              void query.refetch()
              return
            }
            toast.error(
              "Не удалось сохранить категорию",
              apiErr.detail ?? "Повторите попытку позже",
            )
          },
        },
      )
    },
    [query, toast, updateCategory],
  )

  if (query.isPending) return <PageSkeleton />
  if (query.isError) {
    return <ApiErrorBlock error={query.error} onRetry={() => void query.refetch()} />
  }

  const data = query.data
  if (!data || data.items.length === 0) {
    return (
      <EmptyState
        title="Замечаний нет"
        hint="Измените фильтры или выполните синхронизацию в разделе «Управление»."
      />
    )
  }

  return (
    <div className="space-y-2">
      <div className="flex justify-end">
        <CdeExportButtons
          projectId={projectId}
          filters={filters}
          kind="comments"
          label="Экспорт замечаний"
        />
      </div>
      <CdeCommentsTable
        items={data.items}
        total={data.total}
        page={data.page}
        pageSize={data.page_size}
        sort={sort}
        order={order}
        allowWrite={allowWrite}
        onSortChange={(columnId) => {
          const next = nextCdeSort({ sort, order }, columnId)
          onSortChange(next.sort, next.order)
        }}
        onCategoryChange={handleCategory}
        onPageChange={onPageChange}
      />
    </div>
  )
}

// ---------- Сводка (5 секций) ----------

function StatRow({ label, value }: { label: string; value: number | string }) {
  return (
    <div className="flex items-center justify-between gap-4 text-body">
      <span className="text-muted-foreground">{label}</span>
      <span className="font-medium tabular-nums">{value}</span>
    </div>
  )
}

function SummaryTab({
  projectId,
  filters,
}: {
  projectId: string
  filters: CdeFilterState
}) {
  const apiFilters = useMemo(() => cdeFiltersToApi(filters), [filters])
  const query = useCdeSummary(projectId, apiFilters)
  if (query.isPending) return <PageSkeleton />
  if (query.isError) {
    return <ApiErrorBlock error={query.error} onRetry={() => void query.refetch()} />
  }
  const s = query.data

  return (
    <div className="space-y-3">
      <div className="flex justify-end">
        <CdeExportButtons
          projectId={projectId}
          filters={filters}
          kind="summary"
          summaryKind="discipline"
          label="Экспорт сводки"
        />
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Масштаб проекта</CardTitle>
          </CardHeader>
        <CardContent className="space-y-1">
          <StatRow label="Всего замечаний" value={s.scale.total_all} />
          <StatRow label="Закрыто" value={s.scale.closed} />
          <StatRow label="Выполнено" value={s.scale.completed} />
          <StatRow label="Аннулировано" value={s.scale.annulled} />
          <StatRow label="Без статуса" value={s.scale.no_status} />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Листы</CardTitle>
          <CardDescription>Уникальные листы (последняя ревизия)</CardDescription>
        </CardHeader>
        <CardContent className="space-y-1">
          <StatRow label="Всего листов" value={s.sheets.total} />
          {Object.entries(s.sheets.by_group)
            .filter(([, v]) => v > 0)
            .map(([k, v]) => (
              <StatRow key={k} label={k} value={v} />
            ))}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Замечания на стороне АТП ТЛП</CardTitle>
        </CardHeader>
        <CardContent className="space-y-1">
          <StatRow label="Всего у АТП ТЛП" value={s.ours.total} />
          <StatRow label="Новое" value={s.ours.new} />
          <StatRow label="Принято в работу" value={s.ours.in_work} />
          <StatRow label="Не принято" value={s.ours.rejected} />
          <StatRow label="К обсуждению" value={s.ours.discussion} />
          <StatRow label="Срок ответа не превышен (≤10)" value={s.ours.in_time} />
          <StatRow label="Просрочено (>10 р.д.)" value={s.ours.overdue} />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Замечания на стороне Заказчика</CardTitle>
        </CardHeader>
        <CardContent className="space-y-1">
          <StatRow label="Всего" value={s.customer.total} />
          <StatRow label="В срок (≤10)" value={s.customer.in_time} />
          <StatRow label="Просрочено (>10 р.д.)" value={s.customer.overdue} />
          <StatRow label="Листы A (customer_a)" value={s.customer.customer_a} />
          <StatRow label="Аннулировано" value={s.customer.annulled} />
        </CardContent>
      </Card>

      <Card className="lg:col-span-2">
        <CardHeader>
          <CardTitle>Категории замечаний (оценка АТП ТЛП)</CardTitle>
        </CardHeader>
        <CardContent className="space-y-1">
          <StatRow label="Всего (наша сторона)" value={s.categories.total} />
          {Object.entries(s.categories.by_category).map(([k, v]) => (
            <StatRow key={k} label={k} value={v} />
          ))}
          <StatRow label="Без категории" value={s.categories.none} />
        </CardContent>
      </Card>
      </div>
    </div>
  )
}

// ---------- Динамика ----------

function DynamicsTab({
  projectId,
  filters,
}: {
  projectId: string
  filters: CdeFilterState
}) {
  const apiFilters = useMemo(() => cdeFiltersToApi(filters), [filters])
  const query = useCdeDynamics(projectId, apiFilters)
  if (query.isPending) return <PageSkeleton />
  if (query.isError) {
    return <ApiErrorBlock error={query.error} onRetry={() => void query.refetch()} />
  }
  const months = query.data.months
  if (months.length === 0) {
    return <EmptyState title="Нет данных динамики" hint="Измените фильтры." />
  }
  return (
    <div className="space-y-2">
      <div className="flex justify-end">
        <CdeExportButtons
          projectId={projectId}
          filters={filters}
          kind="analytics"
          analyticsKind="dynamics"
          label="Экспорт динамики"
        />
      </div>
      <Card>
        <CardHeader>
          <CardTitle>Динамика по месяцам</CardTitle>
          <CardDescription>Поступление, ответ, закрытие</CardDescription>
        </CardHeader>
      <CardContent>
        <table className="w-full text-body">
          <thead>
            <tr className="border-b text-left text-caption text-muted-foreground">
              <th className="py-1 pr-4">Месяц</th>
              <th className="py-1 pr-4">Поступление</th>
              <th className="py-1 pr-4">Ответ</th>
              <th className="py-1">Закрытие</th>
            </tr>
          </thead>
          <tbody>
            {months.map((m) => (
              <tr key={m.month} className="border-b border-hairline last:border-0">
                <td className="py-1 pr-4 tabular-nums">{m.month}</td>
                <td className="py-1 pr-4 tabular-nums">{m.created}</td>
                <td className="py-1 pr-4 tabular-nums">{m.answers}</td>
                <td className="py-1 tabular-nums">{m.closed}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </CardContent>
    </Card>
    </div>
  )
}

// ---------- Авторы ----------

function AuthorsTab({
  projectId,
  filters,
}: {
  projectId: string
  filters: CdeFilterState
}) {
  const apiFilters = useMemo(() => cdeFiltersToApi(filters), [filters])
  const query = useCdeAuthors(projectId, apiFilters)
  if (query.isPending) return <PageSkeleton />
  if (query.isError) {
    return <ApiErrorBlock error={query.error} onRetry={() => void query.refetch()} />
  }
  const { items, total_authors } = query.data
  if (items.length === 0) {
    return <EmptyState title="Нет авторов" hint="Измените фильтры." />
  }
  return (
    <div className="space-y-2">
      <div className="flex justify-end">
        <CdeExportButtons
          projectId={projectId}
          filters={filters}
          kind="analytics"
          analyticsKind="authors"
          label="Экспорт авторов"
        />
      </div>
      <Card>
        <CardHeader>
          <CardTitle>Авторы замечаний</CardTitle>
          <CardDescription>Всего авторов: {total_authors}</CardDescription>
        </CardHeader>
      <CardContent>
        <table className="w-full text-body">
          <thead>
            <tr className="border-b text-left text-caption text-muted-foreground">
              <th className="py-1 pr-4">Автор</th>
              <th className="py-1 pr-4">Всего</th>
              <th className="py-1 pr-4">Наши</th>
              <th className="py-1">Заказчик</th>
            </tr>
          </thead>
          <tbody>
            {items.map((a) => (
              <tr key={a.author} className="border-b border-hairline last:border-0">
                <td className="py-1 pr-4">{a.author}</td>
                <td className="py-1 pr-4 tabular-nums">{a.total}</td>
                <td className="py-1 pr-4 tabular-nums">{a.ours}</td>
                <td className="py-1 tabular-nums">{a.customer}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </CardContent>
    </Card>
    </div>
  )
}

// ---------- Сроки ----------

function BucketTable({
  title,
  buckets,
}: {
  title: string
  buckets: Record<string, number>
}) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-1">
        {Object.entries(buckets).map(([k, v]) => (
          <StatRow key={k} label={`${k} раб. д.`} value={v} />
        ))}
      </CardContent>
    </Card>
  )
}

function DeadlinesTab({
  projectId,
  filters,
}: {
  projectId: string
  filters: CdeFilterState
}) {
  const apiFilters = useMemo(() => cdeFiltersToApi(filters), [filters])
  const query = useCdeDeadlines(projectId, apiFilters)
  if (query.isPending) return <PageSkeleton />
  if (query.isError) {
    return <ApiErrorBlock error={query.error} onRetry={() => void query.refetch()} />
  }
  const d = query.data
  return (
    <div className="space-y-2">
      <div className="flex justify-end">
        <CdeExportButtons
          projectId={projectId}
          filters={filters}
          kind="analytics"
          analyticsKind="lagging"
          label="Экспорт сроков"
        />
      </div>
      <div className="grid gap-4 lg:grid-cols-3">
      <Card>
        <CardHeader>
          <CardTitle>Статусы листов</CardTitle>
        </CardHeader>
        <CardContent className="space-y-1">
          {Object.entries(d.sheet_groups)
            .filter(([, v]) => v > 0)
            .map(([k, v]) => (
              <StatRow key={k} label={k} value={v} />
            ))}
        </CardContent>
      </Card>
      <BucketTable title="Сроки ответа — наша сторона" buckets={d.our_buckets} />
      <BucketTable
        title="Сроки ответа — заказчик"
        buckets={d.customer_buckets}
      />
      </div>
    </div>
  )
}

// ---------- Управление (синхронизация) ----------

function ManagementTab({
  projectId,
  meta,
  allowWrite,
}: {
  projectId: string
  meta: { enabled: boolean; source: string; ready: boolean; sync_enabled: boolean } | undefined
  allowWrite: boolean
}) {
  const toast = useToast()
  const logQuery = useCdeSyncLog(projectId)
  const syncMutation = useCdeSync(projectId)
  const disabled = !allowWrite || !meta?.ready || syncMutation.isPending

  const run = (mode: "incremental" | "full") => {
    syncMutation.mutate(mode, {
      onSuccess: (entry) => {
        toast.success(
          `Синхронизация: ${entry.status}`,
          entry.message ?? undefined,
        )
      },
      onError: (err) => {
        const apiErr = toApiError(err)
        toast.error(
          "Не удалось запустить синхронизацию",
          apiErr.detail ?? undefined,
        )
      },
    })
  }

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader>
          <CardTitle>Синхронизация источников</CardTitle>
          <CardDescription>
            Источник: {meta?.source ?? "—"} · расписание:{" "}
            {meta?.sync_enabled ? "включено" : "выключено"} · готовность:{" "}
            {meta?.ready ? "да" : "нет"}
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-wrap items-center gap-2">
          <Button
            type="button"
            disabled={disabled}
            onClick={() => run("incremental")}
          >
            Синхронизировать (инкрементально)
          </Button>
          <Button
            type="button"
            variant="outline"
            disabled={disabled}
            onClick={() => run("full")}
          >
            Полная синхронизация
          </Button>
          {!allowWrite && (
            <span className="text-caption text-muted-foreground">
              Только чтение: запуск синхронизации недоступен наблюдателю
            </span>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Журнал синхронизаций</CardTitle>
        </CardHeader>
        <CardContent>
          {logQuery.isPending ? (
            <Skeleton className="h-24 w-full" />
          ) : logQuery.isError ? (
            <ApiErrorBlock error={logQuery.error} onRetry={() => void logQuery.refetch()} />
          ) : logQuery.data.items.length === 0 ? (
            <EmptyState title="Журнал пуст" hint="Синхронизаций ещё не было." />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-body">
                <thead>
                  <tr className="border-b text-left text-caption text-muted-foreground">
                    <th className="py-1 pr-4">Начало</th>
                    <th className="py-1 pr-4">Источник</th>
                    <th className="py-1 pr-4">Режим</th>
                    <th className="py-1 pr-4">Статус</th>
                    <th className="py-1 pr-4">Создано</th>
                    <th className="py-1 pr-4">Обновлено</th>
                    <th className="py-1 pr-4">Ошибки</th>
                    <th className="py-1">Сообщение</th>
                  </tr>
                </thead>
                <tbody>
                  {logQuery.data.items.map((entry, idx) => (
                    <tr key={entry.id ?? idx} className="border-b border-hairline last:border-0">
                      <td className="py-1 pr-4 tabular-nums">
                        {(entry.started_at ?? "").replace("T", " ").slice(0, 19) || "—"}
                      </td>
                      <td className="py-1 pr-4">{entry.source}</td>
                      <td className="py-1 pr-4">{entry.mode}</td>
                      <td className="py-1 pr-4">
                        <Badge
                          variant={entry.status === "OK" ? "secondary" : "destructive"}
                        >
                          {entry.status}
                        </Badge>
                      </td>
                      <td className="py-1 pr-4 tabular-nums">{entry.created}</td>
                      <td className="py-1 pr-4 tabular-nums">{entry.updated}</td>
                      <td className="py-1 pr-4 tabular-nums">{entry.errors}</td>
                      <td className="py-1">{entry.message ?? "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  )
}

// ---------- Страница ----------

export function CdeTrackerPage() {
  const { id: projectId } = useParams<{ id: string }>()
  const [searchParams, setSearchParams] = useSearchParams()
  const { user } = useAuth()
  const allowWrite = canWrite(user?.role)
  const toast = useToast()

  const projectQuery = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => projectsApi.getById(projectId!),
    enabled: !!projectId,
  })
  const metaQuery = useCdeMeta()
  const filtersQuery = useCdeFilters(projectId!)

  const tabParam = searchParams.get("tab") ?? "registry"
  const tab: TabKey = isTabKey(tabParam) ? tabParam : "registry"
  const filters = useMemo(() => parseCdeFilters(searchParams), [searchParams])
  const page = Math.max(1, Number(searchParams.get("page") ?? "1") || 1)
  const sort = searchParams.get("sort") ?? "id"
  const order: CdeSortOrder = searchParams.get("order") === "desc" ? "desc" : "asc"

  const updateParams = useCallback(
    (next: {
      tab?: TabKey
      page?: number
      filters?: CdeFilterState
      sort?: string
      order?: CdeSortOrder
    }) => {
      const params = new URLSearchParams()
      const nextTab = next.tab ?? tab
      if (nextTab !== "registry") params.set("tab", nextTab)
      const f = next.filters ?? filters
      for (const [k, v] of Object.entries(cdeFiltersToSearchParams(f))) {
        params.set(k, v)
      }
      const nextSort = next.sort ?? sort
      const nextOrder = next.order ?? order
      if (nextSort !== "id") params.set("sort", nextSort)
      if (nextOrder !== "asc") params.set("order", nextOrder)
      const nextPage = next.page ?? page
      if (nextPage > 1 && !next.filters) params.set("page", String(nextPage))
      setSearchParams(params, { replace: true })
    },
    [filters, order, page, sort, setSearchParams, tab],
  )

  if (!projectId) {
    return <ErrorState message="Проект не выбран" />
  }

  if (projectQuery.isPending) {
    return (
      <div className="container mx-auto max-w-7xl px-4 py-4">
        <PageSkeleton />
      </div>
    )
  }
  if (projectQuery.isError) {
    const err = projectQuery.error
    const apiErr = toApiError(err)
    if (apiErr.status === 403 || apiErr.status === 404) {
      toast.error("Нет доступа к проекту")
    }
    return (
      <div className="container mx-auto max-w-7xl px-4 py-4">
        <ApiErrorBlock
          error={err}
          title="Проект недоступен"
          onRetry={() => void projectQuery.refetch()}
        />
      </div>
    )
  }

  const project = projectQuery.data
  const options = filtersQuery.data

  return (
    <div className="container mx-auto max-w-7xl space-y-4 px-4 py-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="space-y-1">
          <Link
            to={`/projects/${projectId}`}
            className="inline-flex items-center gap-1 text-caption text-muted-foreground hover:text-foreground"
          >
            <ArrowLeft aria-hidden="true" className="size-3.5" />
            {project.name}
          </Link>
          <h1 className="text-h1">CDE-tracker</h1>
        </div>
        <div className="flex items-center gap-2">
          {metaQuery.data && (
            <Badge variant={metaQuery.data.enabled ? "secondary" : "outline"}>
              {metaQuery.data.enabled
                ? `источник: ${metaQuery.data.source}`
                : "выключен"}
            </Badge>
          )}
          <Link to={`/projects/${projectId}`} className={buttonVariants({ variant: "outline", size: "sm" })}>
            Обзор проекта
          </Link>
          <CdeExportButtons
            projectId={projectId}
            filters={filters}
            kind="report"
            reportKind="all"
            label="Форматированный отчёт"
          />
        </div>
      </div>

      {metaQuery.data && !metaQuery.data.enabled && (
        <div className="rounded-lg border border-line bg-surface p-3 text-body text-muted-foreground">
          CDE-tracker выключен в настройках (CDE_ENABLED=false) — данные доступны
          только на чтение до включения.
        </div>
      )}

      <CdeFilterBar
        options={options}
        value={filters}
        onChange={(next) => updateParams({ filters: next, page: 1 })}
        showCategory={tab !== "management"}
      />

      <Tabs
        value={tab}
        onValueChange={(v) => {
          if (isTabKey(v)) updateParams({ tab: v, page: 1 })
        }}
      >
        <TabsList>
          {TABS.map((t) => (
            <TabsTrigger key={t.key} value={t.key}>
              {t.label}
            </TabsTrigger>
          ))}
        </TabsList>

        <TabsContent value="registry">
          <RegistryTab
            projectId={projectId}
            filters={filters}
            page={page}
            sort={sort}
            order={order}
            onPageChange={(p) => updateParams({ page: p })}
            onSortChange={(nextSort, nextOrder) =>
              updateParams({ sort: nextSort, order: nextOrder, page: 1 })
            }
            allowWrite={allowWrite}
          />
        </TabsContent>
        <TabsContent value="plan">
          <CdePlanTab
            projectId={projectId}
            filters={filters}
            allowWrite={allowWrite}
          />
        </TabsContent>
        <TabsContent value="summary">
          <SummaryTab projectId={projectId} filters={filters} />
        </TabsContent>
        <TabsContent value="dynamics">
          <DynamicsTab projectId={projectId} filters={filters} />
        </TabsContent>
        <TabsContent value="authors">
          <AuthorsTab projectId={projectId} filters={filters} />
        </TabsContent>
        <TabsContent value="deadlines">
          <DeadlinesTab projectId={projectId} filters={filters} />
        </TabsContent>
        <TabsContent value="management">
          <ManagementTab
            projectId={projectId}
            meta={metaQuery.data}
            allowWrite={allowWrite}
          />
        </TabsContent>
      </Tabs>
    </div>
  )
}

// вспомогательная ссылка на пустые фильтры для потенциального импорта
export { EMPTY_CDE_FILTERS }
