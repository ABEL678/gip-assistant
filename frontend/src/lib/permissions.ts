/**
 * Ролевые гейты UI (ТЗ §5.4, §6.4, §6.6, §8.6; Спека §10).
 *
 * Сервер остаётся источником правды: UI лишь заранее скрывает действия,
 * которые OBSERVER выполнить не может (матрица `ROLE_OPERATIONS`, API.md §1.1).
 * Роли записи: GIP, GROUP_LEAD, ORG_HEAD, ADMIN (ТЗ §6.4, §6.6).
 */

export const WRITE_ROLES = ["GIP", "GROUP_LEAD", "ORG_HEAD", "ADMIN"] as const

export type WriteRole = (typeof WRITE_ROLES)[number]

export const CAN_WRITE_ROLES: ReadonlySet<string> = new Set(WRITE_ROLES)

/** Право записи по роли: OBSERVER и неизвестная роль — только чтение. */
export function canWrite(role: string | null | undefined): boolean {
  return CAN_WRITE_ROLES.has(role ?? "")
}
