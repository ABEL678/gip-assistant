/**
 * Доступность раздела «Агенты» по проекту (волна 2.5, задача 6.5).
 *
 * Источник — `GET /api/agent-builder/meta` (`enabled`) после подтверждённого
 * доступа к проекту. Страница «Агенты» публикует результат здесь, а лента
 * разделов проекта (`ProjectSectionNav`) скрывает вкладку «Агенты», когда
 * интеграция выключена. Пока флаг неизвестен (meta ещё не запрашивалась или
 * ответ был ошибкой), вкладка остаётся видимой — раздел сам покажет сообщение.
 *
 * Лёгкое внешнее хранилище (без сети и без состояния React): подписка —
 * `useSyncExternalStore`, снимок — `boolean | undefined`.
 */

type Listener = () => void

const availability = new Map<string, boolean>()
const listeners = new Set<Listener>()

function emit(): void {
  for (const listener of listeners) listener()
}

export function setAgentBuilderAvailability(projectId: string, enabled: boolean): void {
  if (availability.get(projectId) === enabled) return
  availability.set(projectId, enabled)
  emit()
}

export function getAgentBuilderAvailability(projectId: string): boolean | undefined {
  return availability.get(projectId)
}

export function subscribeAgentBuilderAvailability(listener: Listener): () => void {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

/** Сброс состояния (только для тестов). */
export function resetAgentBuilderAvailability(): void {
  availability.clear()
  emit()
}
