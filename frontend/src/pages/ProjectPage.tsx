import { useParams, Link } from "react-router-dom"
import { useQuery } from "@tanstack/react-query"
import { projectsApi } from "@/api/projectsApi"
import { premiseApi } from "@/api/premiseApi"
import { goalApi } from "@/api/goalApi"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { ArrowLeft, Upload, Grid3x3, Plus, FileUp, Network, CalendarRange } from "lucide-react"
import { TaskList } from "@/components/TaskList"
import { useDocumentsByProject } from "@/hooks/useDocuments"
import { resultApi } from "@/api/resultApi"
import { actionApi } from "@/api/actionApi"
import { useDecisions } from "@/hooks/useDecisions"
import { useRfis } from "@/hooks/useRfis"
import { projectStandardApi } from "@/api/projectStandardApi"
import { RFI_STATE_LABELS, formatIsoDate } from "@/api/rfiApi"
import { useReleaseStages } from "@/hooks/useReleaseStage"
import {
  RELEASE_STAGE_STATUS_LABELS,
  RELEASE_STAGE_STATUS_TONE,
  STAGE_TYPE_LABELS,
  STATUS_TONE,
  dictionaryLabel,
} from "@/api/spineDictionary"

import { DocumentCard } from "@/components/DocumentCard"
import { AssignmentPanel } from "@/components/AssignmentPanel"
import { PriorityMatrixPanel } from "@/components/PriorityMatrixPanel"

export function ProjectPage() {
  const { id } = useParams<{ id: string }>()

  const { data: project, isLoading, isError } = useQuery({
    queryKey: ["project", id],
    queryFn: () => projectsApi.getById(id!),
    enabled: !!id,
  })

  const { data: documents, isLoading: documentsLoading } = useDocumentsByProject(id!)

  const { data: premises, isLoading: premisesLoading } = useQuery({
    queryKey: ["premises", id],
    queryFn: () => premiseApi.fetchPremises(id!),
    enabled: !!id,
  })

  const { data: goals } = useQuery({
    queryKey: ["goals", id],
    queryFn: () => goalApi.fetchGoals(id!),
    enabled: !!id,
  })

  const { data: actions, isLoading: actionsLoading } = useQuery({
    queryKey: ["actions", id],
    queryFn: () => actionApi.fetchActions(id!),
    enabled: !!id,
  })

  const { data: results, isLoading: resultsLoading } = useQuery({
    queryKey: ["results", id],
    queryFn: () => resultApi.fetchResults(id!),
    enabled: !!id,
  })

  const { data: allStandards } = useQuery({
    queryKey: ["all-standards", id],
    queryFn: async () => {
      if (!premises) return []
      const all: Awaited<ReturnType<typeof projectStandardApi.fetchStandards>>[] =
        await Promise.all(premises.map((p) => projectStandardApi.fetchStandards(p.id)))
      return all.flat()
    },
    enabled: !!premises,
  })

  const { data: decisions, isLoading: decisionsLoading } = useDecisions(id!)

  const { data: rfis, isLoading: rfisLoading } = useRfis(id!)

  const { data: releaseStages, isLoading: releaseStagesLoading } =
    useReleaseStages(id!)

  if (isLoading) {
    return <div className="text-muted-foreground">Загрузка проекта...</div>
  }

  if (isError || !project) {
    return (
      <div>
        <p className="text-destructive mb-4">Проект не найден.</p>
        <Link to="/">
          <Button variant="outline">← К списку проектов</Button>
        </Link>
      </div>
    )
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-4">
        <Link to="/">
          <Button variant="ghost" size="icon">
            <ArrowLeft className="h-4 w-4" />
          </Button>
        </Link>
        <div className="min-w-0">
          <h1 className="text-2xl font-bold">{project.name}</h1>
          <p className="text-sm text-muted-foreground">
            Код: {project.code} • Стадия:{" "}
            {dictionaryLabel(STAGE_TYPE_LABELS, project.stage)}
          </p>
        </div>
        <Badge className="ml-auto" variant="secondary" title={project.stage}>
          {dictionaryLabel(STAGE_TYPE_LABELS, project.stage)}
        </Badge>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Импорт Excel</CardTitle>
          </CardHeader>
          <CardContent className="text-sm text-muted-foreground">
            Загрузите Excel-файл с задачами проекта.
            <div className="mt-4">
              <Link to={`/projects/${id}/import`}>
                <Button>
                  <Upload className="h-4 w-4 mr-2" />
                  Импорт Excel
                </Button>
              </Link>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Матрица смежников</CardTitle>
          </CardHeader>
          <CardContent className="text-sm text-muted-foreground">
            Просмотр заданий между разделами.
            <div className="mt-4">
              <Link to={`/projects/${id}/matrix`}>
                <Button>
                  <Grid3x3 className="h-4 w-4 mr-2" />
                  Открыть матрицу
                </Button>
              </Link>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Канвас проекта</CardTitle>
          </CardHeader>
          <CardContent className="text-sm text-muted-foreground">
            Визуализация связей между вводными и целями.
            <div className="mt-4">
              <Link to={`/projects/${id}/canvas`}>
                <Button>
                  <Network className="h-4 w-4 mr-2" />
                  Открыть канвас
                </Button>
              </Link>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Ось времени</CardTitle>
          </CardHeader>
          <CardContent className="text-sm text-muted-foreground">
            План-график задач: сроки, просрочки и критический путь.
            <div className="mt-4">
              <Link to={`/projects/${id}/timeline`}>
                <Button>
                  <CalendarRange className="h-4 w-4 mr-2" />
                  Открыть график
                </Button>
              </Link>
            </div>
          </CardContent>
        </Card>
      </div>

      <div className="space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="text-xl font-semibold">
            Релиз-этапы{" "}
            <span className="text-muted-foreground">
              ({releaseStages?.length ?? 0})
            </span>
          </h2>
        </div>

        {releaseStagesLoading ? (
          <p className="text-muted-foreground">Загрузка...</p>
        ) : !releaseStages || releaseStages.length === 0 ? (
          <div className="text-center py-8 text-muted-foreground">
            Этапов пока нет
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {releaseStages.map((stage) => (
              <Link key={stage.id} to={`/projects/${id}/stages/${stage.id}`}>
                <Card className="h-full transition-colors hover:bg-muted/50">
                  <CardHeader>
                    <CardTitle className="text-base">{stage.name}</CardTitle>
                  </CardHeader>
                  <CardContent className="space-y-2 text-sm">
                    <div className="flex items-center gap-2">
                      <Badge
                        className={
                          STATUS_TONE[
                            RELEASE_STAGE_STATUS_TONE[stage.status] ?? "neutral"
                          ]
                        }
                      >
                        {dictionaryLabel(
                          RELEASE_STAGE_STATUS_LABELS,
                          stage.status,
                        )}
                      </Badge>
                      <span className="text-muted-foreground">
                        {dictionaryLabel(STAGE_TYPE_LABELS, stage.stage)}
                      </span>
                    </div>
                    <div className="text-xs text-muted-foreground">
                      План: {formatIsoDate(stage.planned_start_date)} —{" "}
                      {formatIsoDate(stage.planned_end_date)}
                    </div>
                  </CardContent>
                </Card>
              </Link>
            ))}
          </div>
        )}
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Задачи проекта</CardTitle>
        </CardHeader>
        <CardContent>
          <TaskList projectId={id!} />
        </CardContent>
      </Card>

      {/* Проекция Эйзенхауэра (пакет 1 методик, шаг 1.4) — read-only, без ручного ввода */}
      <PriorityMatrixPanel projectId={id!} />

      {/* Г11, §3.7: разовое задание в СОД — исключение, а не штатный поток. */}
      <AssignmentPanel projectCode={project.code} projectId={id} />

      <div className="space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="text-xl font-semibold">Документы</h2>
          <div className="flex gap-2">
            <Link to={`/projects/${id}/documents`}>
              <Button variant="outline">Все документы</Button>
            </Link>
            <Link to={`/projects/${id}/documents/new`}>
              <Button>
                <Plus className="h-4 w-4 mr-2" />
                Создать документ
              </Button>
            </Link>
          </div>
        </div>

        {documentsLoading ? (
          <p className="text-muted-foreground">Загрузка...</p>
        ) : !documents || documents.length === 0 ? (
          <div className="text-center py-8 text-muted-foreground">
            Пока нет документов
            <div className="mt-4">
              <Link to={`/projects/${id}/documents/new`}>
                <Button variant="outline">Создать первый документ</Button>
              </Link>
            </div>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {documents.slice(0, 6).map((doc) => (
              <DocumentCard key={doc.id} document={doc} />
            ))}
          </div>
        )}
      </div>

      <div className="space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="text-xl font-semibold">
            Вводные <span className="text-muted-foreground">({premises?.length ?? 0})</span>
          </h2>
          <div className="flex gap-2">
            <Link to={`/projects/${id}/premises`}>
              <Button variant="outline">Все вводные</Button>
            </Link>
            <Link to={`/projects/${id}/premises`}>
              <Button>
                <Plus className="h-4 w-4 mr-2" />
                Добавить вводную
              </Button>
            </Link>
          </div>
        </div>

        {premisesLoading ? (
          <p className="text-muted-foreground">Загрузка...</p>
        ) : !premises || premises.length === 0 ? (
          <div className="text-center py-8 text-muted-foreground">
            Пока нет вводных
            <div className="mt-4">
              <Link to={`/projects/${id}/premises`}>
                <Button variant="outline">Добавить вводную</Button>
              </Link>
            </div>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {premises.slice(0, 3).map((p) => (
              <div key={p.id} className="border rounded-lg p-3">
                <div className="font-medium">{p.name}</div>
                <div className="text-sm text-muted-foreground">{p.category}</div>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="text-xl font-semibold">
            Результаты <span className="text-muted-foreground">({results?.length ?? 0})</span>
          </h2>
          <Link to={`/projects/${id}/results`}>
            <Button variant="outline">Все результаты</Button>
          </Link>
        </div>

        {resultsLoading ? (
          <p className="text-muted-foreground">Загрузка...</p>
        ) : !results || results.length === 0 ? (
          <div className="text-center py-8 text-muted-foreground">
            Пока нет результатов
            <div className="mt-4">
              <Link to={`/projects/${id}/results`}>
                <Button variant="outline">Перейти к результатам</Button>
              </Link>
            </div>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {results.slice(0, 3).map((r) => (
              <div key={r.id} className="border rounded-lg p-3">
                <div className="font-medium">{r.formulation}</div>
                {r.source && (
                  <div className="text-sm text-muted-foreground">{r.source}</div>
                )}
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="text-xl font-semibold">
            Стандарты проекта <span className="text-muted-foreground">({allStandards?.length ?? 0})</span>
          </h2>
          <Link to={`/projects/${id}/standards`}>
            <Button variant="outline">Все стандарты</Button>
          </Link>
        </div>

        {resultsLoading ? (
          <p className="text-muted-foreground">Загрузка...</p>
        ) : !allStandards || allStandards.length === 0 ? (
          <div className="text-center py-8 text-muted-foreground">
            Пока нет стандартов
            <div className="mt-4">
              <Link to={`/projects/${id}/standards`}>
                <Button variant="outline">Перейти к стандартам</Button>
              </Link>
            </div>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {allStandards.slice(0, 3).map((s) => (
              <div key={s.id} className="border rounded-lg p-3">
                <div className="font-medium">{s.type}</div>
                <div className="text-sm text-muted-foreground">{s.premise_id.slice(0, 8)}</div>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="text-xl font-semibold">Исходники</h2>
          <Link to={`/projects/${id}/upload`}>
            <Button variant="outline">Загрузить</Button>
          </Link>
        </div>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Файлы-исходники</CardTitle>
          </CardHeader>
          <CardContent className="text-sm text-muted-foreground">
            Загрузите договор, ТЗ, требования и другие исходные документы.
            <div className="mt-4">
              <Link to={`/projects/${id}/upload`}>
                <Button>
                  <FileUp className="h-4 w-4 mr-2" />
                  Загрузить исходники
                </Button>
              </Link>
            </div>
          </CardContent>
        </Card>
      </div>

      <div className="space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="text-xl font-semibold">
            Цели <span className="text-muted-foreground">({goals?.length ?? 0})</span>
          </h2>
          <Link to={`/projects/${id}/goals`}>
            <Button variant="outline">Все цели</Button>
          </Link>
        </div>

        {premisesLoading ? (
          <p className="text-muted-foreground">Загрузка...</p>
        ) : !goals || goals.length === 0 ? (
          <div className="text-center py-8 text-muted-foreground">
            Пока нет целей
            <div className="mt-4">
              <Link to={`/projects/${id}/goals`}>
                <Button variant="outline">Перейти к целям</Button>
              </Link>
            </div>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {goals.slice(0, 3).map((g) => (
              <div key={g.id} className="border rounded-lg p-3">
                <div className="font-medium">{g.formulation}</div>
                <div className="text-sm text-muted-foreground">{g.state}</div>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="text-xl font-semibold">
            Действия <span className="text-muted-foreground">({actions?.length ?? 0})</span>
          </h2>
          <Link to={`/projects/${id}/actions`}>
            <Button variant="outline">Все действия</Button>
          </Link>
        </div>

        {actionsLoading ? (
          <p className="text-muted-foreground">Загрузка...</p>
        ) : !actions || actions.length === 0 ? (
          <div className="text-center py-8 text-muted-foreground">
            Пока нет действий
            <div className="mt-4">
              <Link to={`/projects/${id}/actions`}>
                <Button variant="outline">Перейти к действиям</Button>
              </Link>
            </div>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {actions.slice(0, 3).map((a) => (
              <div key={a.id} className="border rounded-lg p-3">
                <div className="font-medium">{a.formulation}</div>
                <div className="text-sm text-muted-foreground">{a.state}</div>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="text-xl font-semibold">
            Решения <span className="text-muted-foreground">({decisions?.length ?? 0})</span>
          </h2>
          <Link to={`/projects/${id}/decisions`}>
            <Button variant="outline">Все решения</Button>
          </Link>
        </div>

        {decisionsLoading ? (
          <p className="text-muted-foreground">Загрузка...</p>
        ) : !decisions || decisions.length === 0 ? (
          <div className="text-center py-8 text-muted-foreground">
            Пока нет решений
            <div className="mt-4">
              <Link to={`/projects/${id}/decisions`}>
                <Button variant="outline">Перейти к решениям</Button>
              </Link>
            </div>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {decisions.slice(0, 3).map((d) => (
              <div key={d.id} className="border rounded-lg p-3">
                <div className="font-medium line-clamp-2">{d.formulation}</div>
                <div className="text-sm text-muted-foreground">{d.state}</div>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="text-xl font-semibold">
            RFI <span className="text-muted-foreground">({rfis?.length ?? 0})</span>
          </h2>
          <Link to={`/projects/${id}/rfis`}>
            <Button variant="outline">Все RFI</Button>
          </Link>
        </div>

        {rfisLoading ? (
          <p className="text-muted-foreground">Загрузка...</p>
        ) : !rfis || rfis.length === 0 ? (
          <div className="text-center py-8 text-muted-foreground">
            Пока нет RFI
            <div className="mt-4">
              <Link to={`/projects/${id}/rfis`}>
                <Button variant="outline">Перейти к RFI</Button>
              </Link>
            </div>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {rfis.slice(0, 3).map((r) => (
              <div key={r.id} className="border rounded-lg p-3">
                <div className="font-medium line-clamp-2">{r.title}</div>
                <div className="text-sm text-muted-foreground">
                  {RFI_STATE_LABELS[r.rfi_state]}
                </div>
                {r.rfi_due_date && (
                  <div className="text-xs text-muted-foreground">
                    Срок: {formatIsoDate(r.rfi_due_date)}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
