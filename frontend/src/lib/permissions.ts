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

/**
 * Подтверждение/отклонение эскалации RFI-агентом (G-B05, D-04): только
 * `GIP` или `ADMIN`. Сервер проверяет это же правило в домене (403 иначе);
 * UI лишь скрывает недоступные действия. Запуск анализа (`run`) доступен
 * шире — см. `canWrite`.
 */
export const RFI_ESCALATION_DECIDER_ROLES = ["GIP", "ADMIN"] as const

export const CAN_DECIDE_ESCALATION_ROLES: ReadonlySet<string> = new Set(
  RFI_ESCALATION_DECIDER_ROLES,
)

export function canDecideEscalation(role: string | null | undefined): boolean {
  return CAN_DECIDE_ESCALATION_ROLES.has(role ?? "")
}
