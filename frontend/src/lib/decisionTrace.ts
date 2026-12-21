/**
 * След решений человека (G-B05/G-B06): форматирование меток времени и
 * идентификаторов акторов для журналов, отклонённых предложений и карточек
 * «утверждено из предложения».
 *
 * Бэкенд отдаёт только UUID актора (`rejected_by`, `decided_by`,
 * `actor_user_id`, `proposal_approved_by`) и роль (`actor_role`) — имён
 * пользователей в контракте нет, поэтому UI показывает роль и UUID, а не
 * выдуманное имя.
 */

/** ISO-datetime → локальные дата и время `DD.MM.YYYY, HH:MM`. */
export function formatDecisionTimestamp(
  value: string | null | undefined,
): string {
  if (!value) return "—"
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) return value
  return parsed.toLocaleString("ru-RU", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  })
}

/** UUID актора из контракта: пусто → «нет данных», иначе — как есть. */
export function formatActor(
  actorId: string | null | undefined,
  actorRole?: string | null,
): string {
  if (!actorId) return "нет данных"
  return actorRole ? `${actorId} (роль ${actorRole})` : actorId
}

/**
 * Статус предложения (G-B06): `active | rejected`. Неизвестное значение
 * трактуем как активное только если оно не `rejected` — вызывающий код
 * сравнивает явно.
 */
export function isRejectedProposal(
  proposal: { status?: string | null } | null | undefined,
): boolean {
  return proposal?.status === "rejected"
}
