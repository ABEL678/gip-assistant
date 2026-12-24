/**
 * Светофор данных проекта и маркировка ИИ-настроек (G-F03, FR-13, 152-ФЗ).
 *
 * Чистый модуль без React и без рантайм-импортов: его используют бейджи
 * интерфейса и unit-тесты `node --test`. Источник фактов — только поля API:
 * - `Project.data_security_level` (`green | yellow | red | null`);
 * - `LLMSettingsRead.provider / model_name / placement` (`local | external | null`);
 * - `LLMStatusRead.provider / model_name / is_active / healthy` (placement в
 *   статусе не отдаётся — контур берётся только из активной строки настроек).
 *
 * Правила отображения:
 * - `null`/неизвестный уровень — «не задан / классификация не выполнена»,
 *   никогда не зелёный и не «разрешён»;
 * - `placement = null` — «не задано (неизвестно)», не подменяется на local
 *   и не считается разрешённым;
 * - «доступность в РФ» API не отдаёт — показывается как «нет данных», а не
 *   как подтверждённый признак;
 * - оценка допустимости вызова — предварительная (зеркалит fail-closed
 *   политику G-B01 по доступным UI полям), окончательно решает сервер.
 */
import type { StatusTone } from "@/components/StatusBadge"

// ====== Светофор данных проекта ======

export type DataSecurityLevelKey = "green" | "yellow" | "red"
export type DataSecurityStateKey = DataSecurityLevelKey | "unset"

export interface DataSecurityLevelView {
  key: DataSecurityStateKey
  /** Видимая текстовая метка бейджа (уровень не передаётся одним цветом). */
  label: string
  shortLabel: string
  tone: StatusTone
  description: string
  /** Явное предупреждение для красного/жёлтого/незаданного уровня; у green — null. */
  warning: string | null
  warningTone: "attention" | "review" | "wait" | null
  ariaLabel: string
}

const GREEN_VIEW: DataSecurityLevelView = {
  key: "green",
  label: "Периметр данных: зелёный",
  shortLabel: "Зелёный",
  tone: "done",
  description:
    "Зелёный уровень: обезличенные и открытые данные. Локальный вызов допустим; внешний — только через https-endpoint из разрешённого перечня.",
  warning: null,
  warningTone: null,
  ariaLabel:
    "Уровень периметра данных проекта: зелёный — обезличенные и открытые данные",
}

const YELLOW_VIEW: DataSecurityLevelView = {
  key: "yellow",
  label: "Периметр данных: жёлтый",
  shortLabel: "Жёлтый",
  tone: "review",
  description:
    "Жёлтый уровень: спецификации, ВОР, сметы после обезличивания. Внешняя модель запрещена — обезличивание не предусмотрено; допустим только локальный контур.",
  warning:
    "Жёлтый уровень данных: внешняя модель запрещена — обезличивание не предусмотрено, допустим только локальный контур.",
  warningTone: "review",
  ariaLabel:
    "Уровень периметра данных проекта: жёлтый — спецификации, ВОР, сметы после обезличивания; внешняя модель запрещена",
}

const RED_VIEW: DataSecurityLevelView = {
  key: "red",
  label: "Периметр данных: красный",
  shortLabel: "Красный",
  tone: "attention",
  description:
    "Красный уровень: полные комплекты ПД, ПДн, договоры с суммами. Внешняя модель запрещена; допустим только локальный контур (локальный qwen).",
  warning:
    "Красный уровень данных: внешняя модель запрещена. LLM-вызовы с данными проекта допустимы только в локальном контуре (локальный qwen).",
  warningTone: "attention",
  ariaLabel:
    "Уровень периметра данных проекта: красный — полные комплекты ПД, персональные данные, договоры с суммами; внешняя модель запрещена",
}

const UNSET_VIEW: DataSecurityLevelView = {
  key: "unset",
  label: "Периметр данных: не задан",
  shortLabel: "Не задан",
  tone: "wait",
  description:
    "Уровень данных проекта не задан или не распознан — классификация не выполнена. LLM-вызовы с данными проекта запрещены (fail-closed), пока уровень не задан.",
  warning:
    "Уровень данных проекта не задан — классификация не выполнена. LLM-вызовы с данными проекта запрещены (fail-closed).",
  warningTone: "wait",
  ariaLabel:
    "Уровень периметра данных проекта не задан — классификация не выполнена",
}

/** Уровень ещё не пришёл с сервера (запрос проекта в полёте) — не «не задан» и не зелёный. */
export const PENDING_DATA_SECURITY_VIEW: DataSecurityLevelView = {
  key: "unset",
  label: "Периметр данных: загрузка…",
  shortLabel: "Загрузка…",
  tone: "wait",
  description:
    "Данные проекта ещё не загружены — уровень данных неизвестен, вызовы LLM не считаются разрешёнными.",
  warning: null,
  warningTone: null,
  ariaLabel: "Уровень периметра данных проекта: данные ещё не загружены",
}

/**
 * Фактический `Project.data_security_level` → представление для UI.
 * Любое значение вне `green/yellow/red` (включая `null`/`undefined`) — «не задан».
 */
export function describeDataSecurityLevel(level: unknown): DataSecurityLevelView {
  if (level === "green") return GREEN_VIEW
  if (level === "yellow") return YELLOW_VIEW
  if (level === "red") return RED_VIEW
  return UNSET_VIEW
}

export function isKnownDataSecurityLevel(
  level: unknown,
): level is DataSecurityLevelKey {
  return level === "green" || level === "yellow" || level === "red"
}

// ====== Провайдер, модель, placement ======

export type LlmProviderKey = "qwen" | "openai_compatible"
export type LlmPlacementKey = "local" | "external"

export const PROVIDER_LABELS: Record<LlmProviderKey, string> = {
  qwen: "Qwen (локальная)",
  openai_compatible: "OpenAI-совместимый",
}

/** Признак «доступен в РФ» backend DTO не отдаёт — не выдумываем подтверждение. */
export const RF_AVAILABILITY_NO_DATA =
  "нет данных (API не отдаёт признак)"

export interface PlacementView {
  key: LlmPlacementKey | "unknown"
  label: string
  tone: StatusTone
  description: string
}

/**
 * `LLMSettingsRead.placement` → бейдж контура. `null`/неизвестное значение —
 * «Не задано (неизвестно)»: не local и не разрешено.
 */
export function describePlacement(placement: unknown): PlacementView {
  if (placement === "local") {
    return {
      key: "local",
      label: "Локальный контур",
      tone: "progress",
      description:
        "Модель исполняется в локальном контуре (петлевой или локальный хост организации).",
    }
  }
  if (placement === "external") {
    return {
      key: "external",
      label: "Внешний контур",
      tone: "review",
      description:
        "Модель исполняется на внешнем endpoint: допустим только зелёный уровень данных и https-хост из разрешённого перечня.",
    }
  }
  return {
    key: "unknown",
    label: "Не задано (неизвестно)",
    tone: "wait",
    description:
      "Размещение провайдера не задано или не распознано — не считается локальным и не считается разрешённым.",
  }
}

function normalizedString(value: unknown): string {
  return typeof value === "string" ? value.trim() : ""
}

/** Провайдер из DTO: известные — человекочитаемо, пусто — «не задано», прочие — «неизвестный». */
export function providerLabel(provider: unknown): string {
  const key = normalizedString(provider)
  if (!key) return "не задано"
  if (key === "qwen" || key === "openai_compatible") return PROVIDER_LABELS[key]
  return `неизвестный провайдер (${key})`
}

export interface ProviderPolicyNotes {
  allowedContour: string
  allowedDataClasses: string
  rfAvailability: string
}

/**
 * Справочная маркировка провайдера по фактическим полям DTO и fail-closed
 * политике G-B01 (класс данных × контур × провайдер). Не является решением
 * сервера: allowlist endpoint и локальные хосты организации UI не знает.
 */
export function describeProviderPolicy(
  provider: unknown,
  placement: unknown,
): ProviderPolicyNotes {
  const key = normalizedString(provider)
  const placementView = describePlacement(placement)
  const rfAvailability = RF_AVAILABILITY_NO_DATA

  if (key === "qwen") {
    if (placementView.key === "local") {
      return {
        allowedContour: "Локальный контур",
        allowedDataClasses:
          "red, yellow, green — только локальный контур",
        rfAvailability,
      }
    }
    if (placementView.key === "external") {
      return {
        allowedContour: "Внешний контур",
        allowedDataClasses:
          "green — только https-endpoint из разрешённого перечня; red и yellow — запрещено",
        rfAvailability,
      }
    }
    return {
      allowedContour: "неизвестно",
      allowedDataClasses:
        "неизвестно: размещение не задано — до проверки endpoint вызов не считается разрешённым",
      rfAvailability,
    }
  }

  if (key === "openai_compatible") {
    if (placementView.key === "local") {
      return {
        allowedContour: "Локальный контур",
        allowedDataClasses:
          "green, yellow — локальный контур; red — запрещено (в красной зоне разрешён только локальный qwen)",
        rfAvailability,
      }
    }
    if (placementView.key === "external") {
      return {
        allowedContour: "Внешний контур",
        allowedDataClasses:
          "green — только https-endpoint из разрешённого перечня; red и yellow — запрещено",
        rfAvailability,
      }
    }
    return {
      allowedContour: "неизвестно",
      allowedDataClasses:
        "неизвестно: размещение не задано — до проверки endpoint вызов не считается разрешённым",
      rfAvailability,
    }
  }

  return {
    allowedContour: "неизвестно",
    allowedDataClasses: key
      ? `неизвестно: провайдер «${key}» не поддерживается`
      : "неизвестно: провайдер не задан",
    rfAvailability,
  }
}

/** Минимальная форма строки `LLMSettingsRead`, нужная для отображения. */
export interface LlmSettingsLike {
  provider?: string | null
  model_name?: string | null
  placement?: string | null
  is_active?: boolean | null
  base_url?: string | null
}

export interface LlmSettingsView {
  providerLabel: string
  modelLabel: string
  placement: PlacementView
  policy: ProviderPolicyNotes
  active: boolean
}

/** Строка настройки LLM → подписи; `null`-поля не подменяются значениями по умолчанию. */
export function describeLlmSettings(
  row: LlmSettingsLike | null | undefined,
): LlmSettingsView {
  const source = row ?? {}
  const model = normalizedString(source.model_name)
  return {
    providerLabel: providerLabel(source.provider),
    modelLabel: model || "не задано",
    placement: describePlacement(source.placement),
    policy: describeProviderPolicy(source.provider, source.placement),
    active: source.is_active === true,
  }
}

/** Минимальная форма `LLMStatusRead`; `placement` — на случай, если DTO его добавит. */
export interface LlmStatusLike {
  provider?: string | null
  model_name?: string | null
  placement?: string | null
  is_active?: boolean | null
  healthy?: boolean | null
}

/** Активная строка настроек, соответствующая статусу; без совпадения — null. */
export function resolveActiveLlmSettings<T extends LlmSettingsLike>(
  status: LlmStatusLike | null | undefined,
  rows: readonly T[] | null | undefined,
): T | null {
  const provider = normalizedString(status?.provider)
  if (!provider || !Array.isArray(rows)) return null
  const activeRows = rows.filter((row) => row?.is_active === true)
  const statusModel = normalizedString(status?.model_name)
  return (
    activeRows.find(
      (row) =>
        row.provider === provider &&
        (!statusModel || row.model_name === statusModel),
    ) ??
    activeRows.find((row) => row.provider === provider) ??
    null
  )
}

export interface LlmStatusView {
  configured: boolean
  providerLabel: string
  modelLabel: string
  placement: PlacementView
  policy: ProviderPolicyNotes
  healthyLabel: "Доступен" | "Недоступен"
  healthyTone: StatusTone
}

/**
 * `GET /api/admin/llm/status` (+ строки настроек для placement) → подписи.
 * `placement` в статусе нет: берётся только из активной строки настроек;
 * если строки нет или поле null — «Не задано (неизвестно)».
 */
export function describeLlmStatus(
  status: LlmStatusLike | null | undefined,
  rows?: readonly LlmSettingsLike[] | null,
): LlmStatusView {
  const healthy = status?.healthy === true
  const healthyLabel: "Доступен" | "Недоступен" = healthy
    ? "Доступен"
    : "Недоступен"
  const healthyTone: StatusTone = healthy ? "done" : "attention"
  const provider = normalizedString(status?.provider)

  if (!status || !provider) {
    return {
      configured: false,
      providerLabel: "не задано",
      modelLabel: "не задано",
      placement: describePlacement(null),
      policy: describeProviderPolicy(null, null),
      healthyLabel,
      healthyTone,
    }
  }

  const row = resolveActiveLlmSettings(status, rows)
  const placementRaw = row?.placement ?? status.placement ?? null
  const model = normalizedString(status.model_name) || normalizedString(row?.model_name)
  return {
    configured: true,
    providerLabel: providerLabel(provider),
    modelLabel: model || "не задано",
    placement: describePlacement(placementRaw),
    policy: describeProviderPolicy(provider, placementRaw),
    healthyLabel,
    healthyTone,
  }
}

// ====== Предварительная оценка допустимости вызова ======

export type AiCallVerdictKey = "allowed" | "forbidden" | "conditional" | "unknown"

export interface AiCallVerdict {
  key: AiCallVerdictKey
  label: string
  tone: StatusTone
  reason: string
}

const VERDICT_ALLOWED: Omit<AiCallVerdict, "reason"> = {
  key: "allowed",
  label: "Разрешён",
  tone: "done",
}
const VERDICT_FORBIDDEN: Omit<AiCallVerdict, "reason"> = {
  key: "forbidden",
  label: "Запрещён",
  tone: "attention",
}
const VERDICT_CONDITIONAL: Omit<AiCallVerdict, "reason"> = {
  key: "conditional",
  label: "Требует проверки endpoint",
  tone: "review",
}
const VERDICT_UNKNOWN: Omit<AiCallVerdict, "reason"> = {
  key: "unknown",
  label: "Неизвестно",
  tone: "wait",
}

/**
 * Предварительная оценка «допустим ли LLM-вызов для данных проекта» по
 * уровню проекта и активной настройке (provider + placement). Зеркалит
 * fail-closed правила G-B01; allowlist endpoint проверяет сервер, поэтому
 * для green + external возвращается «Требует проверки endpoint», а не
 * безусловное «Разрешён». Неизвестные/пустые поля никогда не дают «Разрешён».
 */
export function evaluateAiCall(
  level: unknown,
  settings: { provider?: string | null; placement?: string | null } | null | undefined,
): AiCallVerdict {
  const levelView = describeDataSecurityLevel(level)
  if (levelView.key === "unset") {
    return {
      ...VERDICT_FORBIDDEN,
      reason:
        "Уровень данных проекта не задан — классификация не выполнена, LLM-вызовы запрещены (fail-closed).",
    }
  }

  const provider = normalizedString(settings?.provider)
  if (!provider) {
    return {
      ...VERDICT_FORBIDDEN,
      reason: "Активный провайдер не задан — вызов запрещён.",
    }
  }
  if (provider !== "qwen" && provider !== "openai_compatible") {
    return {
      ...VERDICT_FORBIDDEN,
      reason: "Провайдер не распознан — вызов запрещён (fail-closed).",
    }
  }

  const placement = describePlacement(settings?.placement)
  if (placement.key === "unknown") {
    return {
      ...VERDICT_UNKNOWN,
      reason:
        "Размещение провайдера не задано — до проверки endpoint сервером вызов не считается разрешённым.",
    }
  }

  if (placement.key === "local") {
    if (levelView.key === "red" && provider !== "qwen") {
      return {
        ...VERDICT_FORBIDDEN,
        reason:
          "Красная зона: в локальном контуре разрешён только qwen.",
      }
    }
    return {
      ...VERDICT_ALLOWED,
      reason: "Локальный контур: вызов допустим для этого уровня данных.",
    }
  }

  // Внешний контур: red/yellow наружу запрещены полностью (fail-closed).
  if (levelView.key === "red") {
    return {
      ...VERDICT_FORBIDDEN,
      reason: "Красная зона: внешняя модель запрещена.",
    }
  }
  if (levelView.key === "yellow") {
    return {
      ...VERDICT_FORBIDDEN,
      reason:
        "Жёлтая зона: внешний вызов запрещён — обезличивание не предусмотрено.",
    }
  }
  return {
    ...VERDICT_CONDITIONAL,
    reason:
      "Зелёная зона: внешний вызов допустим только для https-endpoint из разрешённого перечня — проверяет сервер.",
  }
}
