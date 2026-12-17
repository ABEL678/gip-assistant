import { useState } from "react"
import { Link, useNavigate } from "react-router-dom"
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  FileCheck2,
  FileText,
  FolderOpen,
  Lightbulb,
} from "lucide-react"
import {
  createColumnHelper,
  createSortedRowModel,
  rowSortingFeature,
  sortFn_alphanumeric,
  sortFn_text,
  tableFeatures,
  useTable,
} from "@tanstack/react-table"
import { Button } from "@/components/ui/button"
import {
  Table,
  TableBody,
  TableCaption,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { StatusBadge, type StatusTone } from "@/components/StatusBadge"
import { EmptyState } from "@/components/EmptyState"
import { ErrorState } from "@/components/ErrorState"
import { RegistrySkeleton } from "@/components/RegistrySkeleton"
import { ProjectCreateDialog } from "@/components/ProjectCreateDialog"
import { useAuth } from "@/auth/AuthContext"
import { useProjects } from "@/hooks/useProjects"
import { toApiError } from "@/lib/apiError"
import { STAGE_TYPE_LABELS } from "@/api/spineDictionary"
import type { Project } from "@/api/projectsApi"
import type { StageType } from "@/api/releaseStageApi"

/** Роли с правом создания проекта (API.md §1.1; OBSERVER — только чтение). */
const CREATE_PROJECT_ROLES = new Set(["GIP", "GROUP_LEAD", "ORG_HEAD", "ADMIN"])

const EMPTY_PROJECTS: Project[] = []

/**
 * Стадия — не статус, поэтому тон локальный: только для различимости
 * этапов PP → PD → RD в реестре (один смысл — один цвет не нарушается).
 */
const STAGE_META: Record<StageType, { tone: StatusTone; icon: typeof Lightbulb }> = {
  PP: { tone: "wait", icon: Lightbulb },
  PD: { tone: "progress", icon: FileText },
  RD: { tone: "review", icon: FileCheck2 },
}

const projectTableFeatures = tableFeatures({
  rowSortingFeature,
  sortedRowModel: createSortedRowModel(),
  sortFns: { alphanumeric: sortFn_alphanumeric, text: sortFn_text },
})

const columnHelper = createColumnHelper<typeof projectTableFeatures, Project>()

function StageCell({ project }: { project: Project }) {
  const stage = project.stage as StageType | null
  const meta = stage ? STAGE_META[stage] : undefined

  if (!stage || !meta) {
    // Терпимый список (API.md §GET /api/projects): stage=null, код в stage_raw.
    return (
      <span className="text-caption text-muted-foreground">
        {project.stage_raw ?? "—"}
      </span>
    )
  }

  const Icon = meta.icon
  const label = STAGE_TYPE_LABELS[stage] ?? stage

  return (
    <StatusBadge
      tone={meta.tone}
      icon={<Icon />}
      label={label}
      title={label}
    />
  )
}

const columns = columnHelper.columns([
  columnHelper.accessor("name", {
    header: "Проект",
    cell: (info) => (
      <Link
        to={`/projects/${info.row.original.id}`}
        className="rounded-sm font-medium text-foreground underline-offset-4 after:absolute after:inset-0 hover:underline focus-visible:outline-none focus-visible:shadow-ring"
      >
        {info.getValue()}
      </Link>
    ),
  }),
  columnHelper.accessor("code", {
    header: "Код",
    cell: (info) => <span className="tabular-nums">{info.getValue()}</span>,
  }),
  columnHelper.accessor("client", {
    header: "Заказчик",
    cell: (info) => info.getValue() || "—",
  }),
  columnHelper.accessor("stage", {
    header: "Стадия",
    cell: (info) => <StageCell project={info.row.original} />,
  }),
])

function SortIndicator({ direction }: { direction: false | "asc" | "desc" }) {
  if (direction === "asc") {
    return <ArrowUp aria-hidden="true" className="size-3.5" />
  }
  if (direction === "desc") {
    return <ArrowDown aria-hidden="true" className="size-3.5" />
  }
  return (
    <ArrowUpDown
      aria-hidden="true"
      className="size-3.5 text-muted-foreground"
    />
  )
}

function ProjectsTable({ projects }: { projects: Project[] }) {
  const table = useTable({
    features: projectTableFeatures,
    columns,
    data: projects,
  })

  return (
    <div className="rounded-lg bg-card ring-1 ring-foreground/10">
      <Table>
        <TableCaption className="sr-only">Реестр проектов</TableCaption>
        <TableHeader>
          {table.getHeaderGroups().map((headerGroup) => (
            <TableRow
              key={headerGroup.id}
              className="bg-surface-sunken hover:bg-surface-sunken"
            >
              {headerGroup.headers.map((header) => {
                const sorted = header.column.getIsSorted()
                const label =
                  typeof header.column.columnDef.header === "string"
                    ? header.column.columnDef.header
                    : header.column.id
                return (
                  <TableHead
                    key={header.id}
                    scope="col"
                    aria-sort={
                      sorted === "asc"
                        ? "ascending"
                        : sorted === "desc"
                          ? "descending"
                          : "none"
                    }
                  >
                    {header.isPlaceholder ? null : header.column.getCanSort() ? (
                      <button
                        type="button"
                        onClick={header.column.getToggleSortingHandler()}
                        className="inline-flex items-center gap-1 rounded-sm text-caption font-medium focus-visible:outline-none focus-visible:shadow-ring"
                      >
                        {label}
                        <SortIndicator direction={sorted} />
                      </button>
                    ) : (
                      label
                    )}
                  </TableHead>
                )
              })}
            </TableRow>
          ))}
        </TableHeader>
        <TableBody>
          {table.getRowModel().rows.map((row) => (
            <TableRow key={row.id} className="relative hover:bg-row-hover">
              {row.getAllCells().map((cell) => (
                <TableCell key={cell.id}>
                  <table.FlexRender cell={cell} />
                </TableCell>
              ))}
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  )
}

export function ProjectsPage() {
  const { user } = useAuth()
  const navigate = useNavigate()
  const { data: projects, isPending, isError, error, refetch } = useProjects()
  const [createOpen, setCreateOpen] = useState(false)

  const rows = projects ?? EMPTY_PROJECTS
  const count = rows.length
  const canCreate = CREATE_PROJECT_ROLES.has(user?.role ?? "")

  const handleCreated = (project: Project) => {
    setCreateOpen(false)
    navigate(`/projects/${project.id}`)
  }

  const apiErr = isError ? toApiError(error) : null
  const errorDetail = apiErr
    ? [
        apiErr.status ? `Код ${apiErr.status}` : null,
        apiErr.detail,
      ]
        .filter(Boolean)
        .join(": ")
    : undefined

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-baseline gap-2">
          <h1 className="text-display">Проекты</h1>
          {!isPending && !isError ? (
            <span
              className="text-body text-muted-foreground tabular-nums"
              aria-label={`Всего проектов: ${count}`}
            >
              {count}
            </span>
          ) : null}
        </div>
        {canCreate ? (
          <Button onClick={() => setCreateOpen(true)}>Создать проект</Button>
        ) : null}
      </div>

      {isPending ? (
        <RegistrySkeleton rows={6} cols={4} />
      ) : isError ? (
        <ErrorState
          message="Не удалось загрузить проекты"
          detail={errorDetail}
          onRetry={() => {
            void refetch()
          }}
        />
      ) : count === 0 ? (
        <EmptyState
          icon={<FolderOpen />}
          title="Проектов пока нет"
          hint={
            canCreate
              ? "Создайте первый проект, чтобы начать работу с вводными, целями и документами."
              : "Создание проекта доступно ГИП, руководителю группы, руководителю организации и администратору."
          }
          action={
            canCreate ? (
              <Button onClick={() => setCreateOpen(true)}>Создать проект</Button>
            ) : undefined
          }
        />
      ) : (
        <ProjectsTable projects={rows} />
      )}

      {canCreate ? (
        <ProjectCreateDialog
          open={createOpen}
          onOpenChange={setCreateOpen}
          onCreated={handleCreated}
        />
      ) : null}
    </div>
  )
}
