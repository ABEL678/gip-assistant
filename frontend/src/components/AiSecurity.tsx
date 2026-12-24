import type { ReactNode } from "react"
import {
  CircleCheck,
  Globe,
  Server,
  ShieldAlert,
  ShieldCheck,
  ShieldQuestionMark,
  ShieldX,
  TriangleAlert,
} from "lucide-react"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { StatusBadge } from "@/components/StatusBadge"
import { useAuth } from "@/auth/AuthContext"
import { useLlmProviders, useLlmStatus } from "@/hooks/useAdminLlm"
import type { DataSecurityLevel } from "@/api/projectsApi"
import {
  PENDING_DATA_SECURITY_VIEW,
  describeDataSecurityLevel,
  describeLlmStatus,
  evaluateAiCall,
  resolveActiveLlmSettings,
  type AiCallVerdictKey,
  type DataSecurityLevelView,
  type DataSecurityStateKey,
  type LlmPlacementKey,
  type LlmSettingsLike,
  type LlmStatusLike,
  type PlacementView,
} from "@/lib/aiSecurity"
import { cn } from "@/lib/utils"

const LEVEL_ICONS: Record<DataSecurityStateKey, ReactNode> = {
  green: <ShieldCheck />,
  yellow: <ShieldAlert />,
  red: <ShieldX />,
  unset: <ShieldQuestionMark />,
}

const PLACEMENT_ICONS: Record<LlmPlacementKey | "unknown", ReactNode> = {
  local: <Server />,
  external: <Globe />,
  unknown: <ShieldQuestionMark />,
}

const VERDICT_ICONS: Record<AiCallVerdictKey, ReactNode> = {
  allowed: <CircleCheck />,
  forbidden: <ShieldX />,
  conditional: <TriangleAlert />,
  unknown: <ShieldQuestionMark />,
}

function levelViewOf(
  level: DataSecurityLevel | null | undefined,
  pending: boolean,
): DataSecurityLevelView {
  return pending ? PENDING_DATA_SECURITY_VIEW : describeDataSecurityLevel(level)
}

export interface DataSecurityLevelBadgeProps {
  /** `undefined` + `pending` — данные проекта ещё грузятся; `null` — «не задан». */
  level?: DataSecurityLevel | null
  pending?: boolean
  className?: string
}

/**
 * Бейдж светофора: текст + иконка + цвет (не только цвет). Доступная метка
 * `aria-label` дублирует уровень словами, `title` даёт расшифровку.
 */
export function DataSecurityLevelBadge({
  level,
  pending = false,
  className,
}: DataSecurityLevelBadgeProps) {
  const view = levelViewOf(level, pending)
  return (
    <span role="img" aria-label={view.ariaLabel} className="inline-flex">
      <StatusBadge
        tone={view.tone}
        icon={LEVEL_ICONS[view.key]}
        label={view.label}
        title={view.description}
        className={className}
      />
    </span>
  )
}

const WARNING_CLASSES: Record<"attention" | "review" | "wait", string> = {
  attention:
    "border-status-attention-solid/40 bg-status-attention-subtle text-status-attention-on [&>[data-slot=alert-description]]:text-status-attention-on",
  review:
    "border-status-review-solid/40 bg-status-review-subtle text-status-review-on [&>[data-slot=alert-description]]:text-status-review-on",
  wait: "border-border bg-surface-sunken text-foreground [&>[data-slot=alert-description]]:text-foreground",
}

export interface DataSecurityWarningProps {
  level?: DataSecurityLevel | null
  pending?: boolean
  className?: string
}

/**
 * Явное предупреждение по светофору: для `red` — о запрете внешней модели,
 * для `yellow` — о запрете внешнего вызова, для `null` — о том, что
 * классификация не выполнена и вызовы запрещены. Для `green` — ничего.
 */
export function DataSecurityWarning({
  level,
  pending = false,
  className,
}: DataSecurityWarningProps) {
  const view = levelViewOf(level, pending)
  if (!view.warning || !view.warningTone) return null
  return (
    <Alert className={cn(WARNING_CLASSES[view.warningTone], className)}>
      {view.warningTone === "wait" ? (
        <ShieldQuestionMark aria-hidden="true" />
      ) : (
        <TriangleAlert aria-hidden="true" />
      )}
      <AlertDescription>{view.warning}</AlertDescription>
    </Alert>
  )
}

/** Бейдж контура размещения (`local` / `external` / не задано). */
export function PlacementBadge({
  placement,
  className,
}: {
  placement: PlacementView
  className?: string
}) {
  return (
    <StatusBadge
      tone={placement.tone}
      icon={PLACEMENT_ICONS[placement.key]}
      label={placement.label}
      title={placement.description}
      className={className}
    />
  )
}

/** Справочная легенда светофора для админки LLM (у админки нет выбранного проекта). */
export function DataSecurityLegend() {
  const items: Array<DataSecurityLevel | null> = ["green", "yellow", "red", null]
  return (
    <ul className="space-y-3">
      {items.map((level) => {
        const view = describeDataSecurityLevel(level)
        return (
          <li
            key={view.key}
            className="flex flex-wrap items-start gap-2 sm:flex-nowrap"
          >
            <DataSecurityLevelBadge level={level} className="shrink-0" />
            <p className="text-body text-muted-foreground">{view.description}</p>
          </li>
        )
      })}
    </ul>
  )
}

interface ProposalAiContextProps {
  /** `undefined` — проект ещё грузится; `null` — уровень не задан. */
  dataSecurityLevel?: DataSecurityLevel | null
}

/**
 * Блок «рядом с ИИ-предложениями»: светофор данных проекта всегда; для
 * администратора — ещё активные настройки ИИ (провайдер/модель/контур)
 * и предварительная оценка допустимости вызова для этого уровня данных.
 *
 * Данные провайдера отдаёт только `/api/admin/llm/*`, поэтому для
 * не-администратора запрос не выполняется и показывается «нет данных»,
 * а не выдуманный разрешённый провайдер.
 */
export function ProposalAiContext({ dataSecurityLevel }: ProposalAiContextProps) {
  const pending = dataSecurityLevel === undefined
  const { isAdmin } = useAuth()
  const statusQuery = useLlmStatus({ enabled: isAdmin })
  const providersQuery = useLlmProviders({ enabled: isAdmin })

  return (
    <div className="space-y-2">
      <DataSecurityLevelBadge level={dataSecurityLevel} pending={pending} />
      <DataSecurityWarning level={dataSecurityLevel} pending={pending} />
      {!isAdmin ? (
        <p className="text-caption text-muted-foreground">
          Провайдер, модель и контур ИИ: нет данных — настройки ИИ доступны
          только администратору.
        </p>
      ) : statusQuery.isPending || providersQuery.isPending ? (
        <p className="text-caption text-muted-foreground">
          Настройки ИИ: загрузка…
        </p>
      ) : statusQuery.isError || providersQuery.isError ? (
        <p className="text-caption text-muted-foreground">
          Настройки ИИ: не удалось загрузить — провайдер, модель и контур
          неизвестны.
        </p>
      ) : (
        <AdminAiSettingsLine
          level={pending ? null : (dataSecurityLevel ?? null)}
          pending={pending}
          status={statusQuery.data}
          rows={providersQuery.data ?? []}
        />
      )}
    </div>
  )
}

function AdminAiSettingsLine({
  level,
  pending,
  status,
  rows,
}: {
  level: DataSecurityLevel | null
  pending: boolean
  status: LlmStatusLike | null | undefined
  rows: readonly LlmSettingsLike[]
}) {
  const view = describeLlmStatus(status, rows)
  const activeRow = resolveActiveLlmSettings(status, rows)
  const verdict = pending
    ? {
        key: "unknown" as const,
        label: "Неизвестно",
        tone: "wait" as const,
        reason:
          "Данные проекта ещё не загружены — допустимость вызова не определена.",
      }
    : evaluateAiCall(level, {
        provider: status?.provider ?? null,
        placement: activeRow?.placement ?? null,
      })

  return (
    // muted на sunken ниже 4,5:1 — весь текст остаётся foreground.
    <div className="space-y-1.5 rounded-md bg-surface-sunken px-3 py-2 text-caption text-foreground">
      <p className="font-medium text-foreground">
        Настройки ИИ (активный провайдер)
      </p>
      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
        <dt>Провайдер</dt>
        <dd>{view.providerLabel}</dd>
        <dt>Модель</dt>
        <dd className="break-all">{view.modelLabel}</dd>
        <dt>Контур</dt>
        <dd>
          <PlacementBadge placement={view.placement} />
        </dd>
        <dt>Статус</dt>
        <dd>{view.healthyLabel}</dd>
        <dt>Допустимость вызова</dt>
        <dd>
          <StatusBadge
            tone={verdict.tone}
            icon={VERDICT_ICONS[verdict.key]}
            label={verdict.label}
            title={verdict.reason}
          />
        </dd>
      </dl>
      <p>{verdict.reason}</p>
      <p>
        Предварительная оценка по данным API; окончательно каждый вызов
        проверяет сервер (fail-closed).
      </p>
    </div>
  )
}
