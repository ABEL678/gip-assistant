/**
 * Ролевые гейты UI (ТЗ §5.4, §6.4, §6.6, §8.6; Спека §10).
 *
 * Сервер остаётся источником правды: UI лишь заранее скрывает действия,
 * которые OBSERVER выполнить не может (матрица `ROLE_OPERATIONS`, API.md §1.1).
 * Роли записи: GIP, GROUP_LEAD, ORG_HEAD, ADMIN (ТЗ §6.4, §6.6).
 *
 * G-F08 (P2-05): матрица сверена с фактическими проверками backend этого base:
 *  - `ROLE_GUARD` (`require_permission`; `POST` → `CREATE` по `ROLE_OPERATIONS`):
 *    `POST .../goals|decisions|rfis/from-proposal`, `POST .../proposals/reject`
 *    (цели/решения/RFI) и `POST .../agents/rfi/run` — ADMIN, ORG_HEAD, GIP,
 *    GROUP_LEAD; OBSERVER получает 403 («только чтение»);
 *  - `require_gip_or_admin`: `POST /api/rfis/{rfi_id}/escalate` (ручная
 *    эскалация) — только GIP/ADMIN;
 *  - `RfiAgentService._require_decider`: `POST .../agents/rfi/proposals/confirm`
 *    и `/reject` (подтверждение/отклонение эскалации RFI-агентом, D-04) —
 *    только GIP/ADMIN.
 *
 * Членство в проекте и организация (`enforce_ownership`, отказ 404) — отдельный
 * слой сервера: гейт по глобальной роли его не заменяет и не расширяет.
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

/**
 * Гейты действий вокруг предложений системы (G-F08/P2-05). Одна чистая
 * функция-источник для экранов целей, решений, RFI и канваса; каждая роль
 * видит ровно те действия, которые разрешает backend (см. шапку файла).
 */
export interface ProposalRoleGates {
  /** Запись проектных данных (CREATE/UPDATE/DELETE): создание, правка, удаление карточек. */
  readonly canWrite: boolean
  /** «Утвердить» предложение создания цели/решения/RFI — `POST .../from-proposal`. */
  readonly canApproveProposal: boolean
  /** «Править» предложение — форма сохраняет через `POST .../from-proposal`. */
  readonly canEditProposal: boolean
  /** «Отклонить» предложение — `POST .../proposals/reject`. */
  readonly canRejectProposal: boolean
  /** «Эскалировать» существующий RFI — `POST /api/rfis/{id}/escalate` (GIP/ADMIN). */
  readonly canManualEscalateRfi: boolean
  /** «Запустить агент» — `POST .../agents/rfi/run` (роли записи). */
  readonly canRunRfiAgent: boolean
  /** «Подтвердить/Отклонить эскалацию» агента RFI — confirm/reject, только GIP/ADMIN. */
  readonly canDecideRfiEscalation: boolean
}

/** Матрица «роль × действие вокруг предложений» (G-F08/P2-05). */
export function proposalRoleGates(
  role: string | null | undefined,
): ProposalRoleGates {
  const write = canWrite(role)
  const decider = canDecideEscalation(role)
  return {
    canWrite: write,
    canApproveProposal: write,
    canEditProposal: write,
    canRejectProposal: write,
    canManualEscalateRfi: decider,
    canRunRfiAgent: write,
    canDecideRfiEscalation: decider,
  }
}
