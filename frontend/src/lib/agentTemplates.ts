import type { AgentBuilderTemplate } from "@/api/agentBuilderApi"

/**
 * Источники шаблонов К7 (`GET .../templates/`):
 * - `builtin:` — глобальные встроенные шаблоны СОД;
 * - `institute:` — шаблоны должностей «Агенты института» (волна 2 СОД, 24 шт.);
 * - прочие/неизвестные id — не отбрасываются, показываются отдельной группой.
 */
export type AgentTemplateOrigin = "builtin" | "institute" | "other"

export interface AgentTemplateSection {
  origin: AgentTemplateOrigin
  title: string
  templates: AgentBuilderTemplate[]
}

const SECTION_TITLES: Record<AgentTemplateOrigin, string> = {
  builtin: "Встроенные шаблоны СОД",
  institute: "Агенты института (шаблоны должностей)",
  other: "Прочие шаблоны",
}

const ORIGIN_ORDER: readonly AgentTemplateOrigin[] = ["builtin", "institute", "other"]

export function templateOrigin(template: Pick<AgentBuilderTemplate, "id">): AgentTemplateOrigin {
  if (template.id.startsWith("institute:")) return "institute"
  if (template.id.startsWith("builtin:")) return "builtin"
  return "other"
}

/** Короткая метка источника для карточки шаблона. */
export function templateSourceLabel(template: Pick<AgentBuilderTemplate, "id">): string {
  const origin = templateOrigin(template)
  if (origin === "institute") return "Институт"
  if (origin === "builtin") return "СОД"
  return "Шаблон"
}

/** Подпись шаблона в списке целей запуска: источник виден в названии. */
export function templateOptionLabel(
  template: Pick<AgentBuilderTemplate, "id" | "name">,
): string {
  const source = templateOrigin(template) === "institute" ? " (Институт)" : ""
  return `Шаблон${source}: ${template.name}`
}

/**
 * Группировка без потерь: порядок групп фиксирован (builtin → institute →
 * other), элементы внутри групп сохраняют исходный порядок ответа К7,
 * пустые группы не показываются.
 */
export function groupAgentTemplates(templates: AgentBuilderTemplate[]): AgentTemplateSection[] {
  const buckets: Record<AgentTemplateOrigin, AgentBuilderTemplate[]> = {
    builtin: [],
    institute: [],
    other: [],
  }
  for (const template of templates) {
    buckets[templateOrigin(template)].push(template)
  }
  return ORIGIN_ORDER.filter((origin) => buckets[origin].length > 0).map((origin) => ({
    origin,
    title: SECTION_TITLES[origin],
    templates: buckets[origin],
  }))
}
