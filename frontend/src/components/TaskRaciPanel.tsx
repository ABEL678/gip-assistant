import { useMemo, useState } from "react"
import axios from "axios"
import { Trash2 } from "lucide-react"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import {
  RACI_ROLE_LABELS,
  RACI_ROLE_SHORT,
  type RaciAssignmentInput,
  type RaciProposal,
  type RaciRole,
  type TaskRoles,
} from "@/api/tasksApi"
import {
  PROJECT_MEMBER_ROLE_LABELS,
  type ProjectMember,
} from "@/api/projectsApi"
import { useProjectMembers } from "@/hooks/useProjects"
import { useReplaceTaskRoles, useTaskRoles } from "@/hooks/useTasks"

/**
 * Блок «Ответственность (RACI)» в карточке-строке задачи (пакет 1 методик,
 * шаг 1.2 плана).
 *
 * - R — существующий ответственный задачи (`assignee_id`), в таблицу ролей не
 *   пишется (решение владельца Д1);
 * - A/C/I — строки `raci_assignments`, приходят с `GET /tasks/{id}/roles`;
 * - `suggestions` — автопредложение: показывается с причиной, кнопка
 *   «Применить предложение» кладёт строку **только в локальную форму**;
 * - сохраняет набор целиком `PUT /tasks/{id}/roles` (ровно один `accountable`);
 * - 422 — текст нарушения инварианта от backend, без подмены «сбой сети».
 */

const ROLES: RaciRole[] = ["accountable", "consulted", "informed"]

type SubjectKind = "user" | "section"

interface DraftRow {
  key: string
  role: RaciRole
  subject: SubjectKind
  user_id: string
  section_code: string
}

let draftKeySeq = 0
function nextDraftKey(): string {
  draftKeySeq += 1
  return `raci-draft-${draftKeySeq}`
}

function shortId(id: string | null): string {
  return id ? id.slice(0, 8) : "—"
}

function draftFromRoles(roles: TaskRoles): DraftRow[] {
  return roles.assignments.map((a) => ({
    key: `saved-${a.id}`,
    role: a.role,
    subject: a.user_id ? "user" : "section",
    user_id: a.user_id ?? "",
    section_code: a.section_code ?? "",
  }))
}

function subjectText(
  userId: string | null,
  sectionCode: string | null,
  members: ProjectMember[],
): string {
  if (userId) {
    const member = members.find((m) => m.user_id === userId)
    const role = member
      ? PROJECT_MEMBER_ROLE_LABELS[member.role_in_project] ?? member.role_in_project
      : null
    return `Пользователь ${shortId(userId)}${role ? ` · ${role}` : ""}`
  }
  if (sectionCode) return `Раздел ${sectionCode}`
  return "субъект не задан"
}

/** Текст ошибки: 422 — доменный инвариант от backend, остальное — статус/сеть. */
function describeError(error: unknown): string {
  if (axios.isAxiosError(error)) {
    const status = error.response?.status
    const data = error.response?.data as { detail?: unknown } | undefined
    const detail = data?.detail
    if (typeof detail === "string" && detail.trim().length > 0) return detail
    if (Array.isArray(detail)) {
      const parts = detail
        .map((item) => {
          if (typeof item === "object" && item !== null) {
            const record = item as { loc?: unknown; msg?: unknown }
            const loc = Array.isArray(record.loc) ? record.loc.join(".") : ""
            return `${loc}: ${String(record.msg ?? "")}`.trim()
          }
          return String(item)
        })
        .filter((part) => part.length > 0)
      if (parts.length > 0) return parts.join("; ")
    }
    if (status === 403) return "Недостаточно прав для изменения ролей"
    if (status === 404) return "Задача не найдена"
    return `Ошибка сохранения ролей (${status ?? "сеть"}): ${error.message}`
  }
  return error instanceof Error ? error.message : "Неизвестная ошибка"
}

interface TaskRaciPanelProps {
  taskId: string
  projectId: string
  /** R = `assignee_id` задачи (приходит из `TaskRead`). */
  responsibleId: string | null
  /** Коды разделов проекта для подсказки ввода `section_code`. */
  knownSections?: string[]
}

export function TaskRaciPanel({
  taskId,
  projectId,
  responsibleId,
  knownSections = [],
}: TaskRaciPanelProps) {
  const { data: roles, isPending, isError, error } = useTaskRoles(taskId)
  const { data: members } = useProjectMembers(projectId)
  const replaceRoles = useReplaceTaskRoles(taskId)

  // Правки формы: `null` — показываем сохранённый набор ролей как есть.
  // Так refetch (возврат фокуса окна) не затирает несохранённые правки.
  const [draftOverride, setDraftOverride] = useState<DraftRow[] | null>(null)
  const [errorText, setErrorText] = useState<string | null>(null)
  const [savedNotice, setSavedNotice] = useState(false)
  const sectionListId = `raci-section-codes-${taskId}`
  const draft: DraftRow[] = draftOverride ?? (roles ? draftFromRoles(roles) : [])

  const sectionOptions = useMemo(() => {
    const set = new Set<string>(knownSections)
    roles?.assignments.forEach((a) => {
      if (a.section_code) set.add(a.section_code)
    })
    roles?.suggestions.forEach((s) => {
      if (s.section_code) set.add(s.section_code)
    })
    return Array.from(set).sort()
  }, [knownSections, roles])

  const memberOptions = useMemo(() => {
    return (members ?? []).map((m) => ({
      value: m.user_id,
      label: `${shortId(m.user_id)} · ${
        PROJECT_MEMBER_ROLE_LABELS[m.role_in_project] ?? m.role_in_project
      }`,
    }))
  }, [members])

  const updateRow = (key: string, patch: Partial<DraftRow>) => {
    setSavedNotice(false)
    setDraftOverride(draft.map((row) => (row.key === key ? { ...row, ...patch } : row)))
  }

  const removeRow = (key: string) => {
    setSavedNotice(false)
    setDraftOverride(draft.filter((row) => row.key !== key))
  }

  const addRow = () => {
    setSavedNotice(false)
    setDraftOverride([
      ...draft,
      {
        key: nextDraftKey(),
        role: "consulted",
        subject: "section",
        user_id: "",
        section_code: "",
      },
    ])
  }

  const applySuggestion = (proposal: RaciProposal) => {
    setSavedNotice(false)
    setDraftOverride([
      ...draft,
      {
        key: nextDraftKey(),
        role: proposal.role,
        subject: proposal.user_id ? "user" : "section",
        user_id: proposal.user_id ?? "",
        section_code: proposal.section_code ?? "",
      },
    ])
  }

  const isSuggestionInDraft = (proposal: RaciProposal): boolean =>
    draft.some((row) =>
      row.role === proposal.role &&
      (proposal.user_id
        ? row.subject === "user" && row.user_id === proposal.user_id
        : row.subject === "section" &&
          row.section_code.trim() === (proposal.section_code ?? "").trim()),
    )

  const accountableCount = draft.filter((r) => r.role === "accountable").length
  const hasIncompleteRow = draft.some((r) =>
    r.subject === "user" ? !r.user_id : !r.section_code.trim(),
  )
  const canSave = accountableCount === 1 && !hasIncompleteRow && !replaceRoles.isPending

  const handleSave = () => {
    setErrorText(null)
    setSavedNotice(false)
    const assignments: RaciAssignmentInput[] = draft.map((row) =>
      row.subject === "user"
        ? { role: row.role, user_id: row.user_id }
        : { role: row.role, section_code: row.section_code.trim() },
    )
    replaceRoles.mutate(assignments, {
      onSuccess: () => {
        // Сохранённый набор приходит в кэш ["task-roles", taskId] — форма
        // снова показывает его как есть.
        setDraftOverride(null)
        setErrorText(null)
        setSavedNotice(true)
      },
      onError: (err) => {
        setErrorText(describeError(err))
      },
    })
  }

  if (isPending) {
    return <div className="text-muted-foreground text-xs py-2">Загрузка ролей...</div>
  }

  if (isError) {
    return (
      <div className="text-destructive text-xs py-2">
        Ошибка загрузки ролей: {(error as Error).message}
      </div>
    )
  }

  if (!roles) {
    return <div className="text-muted-foreground text-xs py-2">Роли не получены.</div>
  }

  return (
    <div className="space-y-3 text-sm">
      <div className="space-y-1">
        <p className="text-xs font-semibold text-muted-foreground">
          Ответственность (RACI)
        </p>
        <div className="flex flex-wrap gap-1.5">
          <Badge variant="secondary" className="text-xs">
            R · {responsibleId ? `Пользователь ${shortId(responsibleId)}` : "не назначен"}
          </Badge>
          {roles.assignments.map((a) => (
            <Badge key={a.id} variant="outline" className="text-xs">
              {RACI_ROLE_SHORT[a.role]} · {subjectText(a.user_id, a.section_code, members ?? [])}
            </Badge>
          ))}
          {roles.assignments.length === 0 && (
            <span className="text-xs text-muted-foreground">роли A/C/I не назначены</span>
          )}
        </div>
        <p className="text-[11px] text-muted-foreground">
          R — ответственный исполнитель задачи (решение Д1: хранится в поле
          «Исполнитель»), поэтому в наборе ниже он не редактируется.
        </p>
      </div>

      {roles.suggestions.length > 0 && (
        <div className="space-y-1.5">
          <p className="text-xs font-semibold text-muted-foreground">
            Автопредложение по разделам (не сохранено)
          </p>
          {roles.suggestions.map((proposal, index) => {
            const added = isSuggestionInDraft(proposal)
            return (
              <div
                key={`${proposal.role}-${proposal.user_id ?? proposal.section_code ?? index}`}
                className="flex flex-col gap-1.5 rounded-md border p-2 sm:flex-row sm:items-center"
              >
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-1.5 text-xs">
                    <Badge variant="outline" className="text-xs">
                      {RACI_ROLE_SHORT[proposal.role]} · {RACI_ROLE_LABELS[proposal.role]}
                    </Badge>
                    <span className="font-medium">
                      {subjectText(proposal.user_id, proposal.section_code, members ?? [])}
                    </span>
                  </div>
                  <p className="text-xs text-muted-foreground mt-0.5">{proposal.reason}</p>
                </div>
                <Button
                  variant="outline"
                  size="sm"
                  className="h-7 text-xs"
                  disabled={added}
                  onClick={() => applySuggestion(proposal)}
                >
                  {added ? "Уже в форме" : "Применить предложение"}
                </Button>
              </div>
            )
          })}
        </div>
      )}

      <div className="space-y-1.5">
        <p className="text-xs font-semibold text-muted-foreground">
          Роли A/C/I (A — ровно один)
        </p>
        {draft.length === 0 && (
          <p className="text-xs text-muted-foreground">
            Роли не заданы. Добавьте роль или примените предложение.
          </p>
        )}
        {draft.map((row) => {
          const rowMemberOptions = memberOptions.some(
            (option) => option.value === row.user_id,
          )
            ? memberOptions
            : row.user_id
              ? [
                  { value: row.user_id, label: `Пользователь ${shortId(row.user_id)}` },
                  ...memberOptions,
                ]
              : memberOptions
          return (
            <div
              key={row.key}
              className="grid gap-2 rounded-md border p-2 sm:grid-cols-[190px_150px_minmax(0,1fr)_auto] sm:items-center"
            >
              <Select
                value={row.role}
                onValueChange={(value) => updateRow(row.key, { role: value as RaciRole })}
              >
                <SelectTrigger className="h-8 w-full" aria-label="Роль RACI">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {ROLES.map((role) => (
                    <SelectItem key={role} value={role}>
                      {RACI_ROLE_LABELS[role]}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>

              <Select
                value={row.subject}
                onValueChange={(value) =>
                  updateRow(row.key, {
                    subject: value as SubjectKind,
                    user_id: "",
                    section_code: "",
                  })
                }
              >
                <SelectTrigger className="h-8 w-full" aria-label="Субъект роли">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="user">Участник проекта</SelectItem>
                  <SelectItem value="section">Раздел проекта</SelectItem>
                </SelectContent>
              </Select>

              {row.subject === "user" ? (
                rowMemberOptions.length > 0 ? (
                  <Select
                    value={row.user_id}
                    onValueChange={(value) => updateRow(row.key, { user_id: value })}
                  >
                    <SelectTrigger className="h-8 w-full" aria-label="Участник проекта">
                      <SelectValue placeholder="Выберите участника" />
                    </SelectTrigger>
                    <SelectContent>
                      {rowMemberOptions.map((option) => (
                        <SelectItem key={option.value} value={option.value}>
                          {option.label}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                ) : (
                  <Input
                    className="h-8"
                    placeholder="UUID пользователя"
                    value={row.user_id}
                    onChange={(event) =>
                      updateRow(row.key, { user_id: event.target.value.trim() })
                    }
                  />
                )
              ) : (
                <>
                  <Input
                    className="h-8"
                    list={sectionListId}
                    maxLength={20}
                    placeholder="Код раздела (например, АР)"
                    value={row.section_code}
                    onChange={(event) =>
                      updateRow(row.key, { section_code: event.target.value })
                    }
                  />
                  <datalist id={sectionListId}>
                    {sectionOptions.map((code) => (
                      <option key={code} value={code} />
                    ))}
                  </datalist>
                </>
              )}

              <Button
                variant="ghost"
                size="sm"
                className="h-8 justify-self-start"
                onClick={() => removeRow(row.key)}
                aria-label="Удалить роль"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </Button>
            </div>
          )
        })}

        {members && members.length === 0 && (
          <p className="text-xs text-muted-foreground">
            В проекте нет участников: выберите субъект «Раздел проекта» или укажите UUID.
          </p>
        )}

        <div className="flex flex-wrap items-center gap-2 pt-1">
          <Button variant="outline" size="sm" className="h-7 text-xs" onClick={addRow}>
            Добавить роль
          </Button>
          <Button
            size="sm"
            className="h-7 text-xs"
            disabled={!canSave}
            onClick={handleSave}
          >
            {replaceRoles.isPending ? "Сохранение..." : "Сохранить роли"}
          </Button>
          {accountableCount !== 1 && (
            <span className="text-xs text-amber-700">
              Нужен ровно один A (accountable)
            </span>
          )}
          {accountableCount === 1 && hasIncompleteRow && (
            <span className="text-xs text-amber-700">
              У каждой роли должен быть один субъект
            </span>
          )}
        </div>
      </div>

      {savedNotice && (
        <p className="text-xs text-green-700">Роли сохранены.</p>
      )}
      {errorText && (
        <Alert variant="destructive">
          <AlertDescription>{errorText}</AlertDescription>
        </Alert>
      )}
    </div>
  )
}
