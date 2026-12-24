/**
 * G-F08 (P2-05): что видит роль на экранах предложений и какими словами UI
 * описывает право решения. Чистый модуль без React/DOM — покрывается
 * `node --test`.
 *
 * Источник правды — backend этого base (сверено построчно):
 *  - `backend/src/domain/value_objects/permissions.py`: `ROLE_OPERATIONS`,
 *    `OPERATION_BY_METHOD` (`POST` → `CREATE`); `ROLE_GUARD` на роутерах
 *    `goals.py`, `decisions.py`, `rfis.py`, `agent_proposals.py`;
 *  - `POST .../goals|decisions|rfis/from-proposal`, `POST .../proposals/reject`
 *    (цели/решения/RFI) — только `ROLE_GUARD` (CREATE): ADMIN, ORG_HEAD, GIP,
 *    GROUP_LEAD; OBSERVER — 403;
 *  - `POST /api/rfis/{rfi_id}/escalate` — `require_gip_or_admin` поверх
 *    `ROLE_GUARD`: только GIP/ADMIN (GROUP_LEAD/ORG_HEAD — 403);
 *  - `POST .../agents/rfi/run` — `ROLE_GUARD` (CREATE): роли записи;
 *  - `POST .../agents/rfi/proposals/confirm|reject` — `RfiAgentService.
 *    _require_decider`: только GIP/ADMIN (D-04).
 *
 * Тексты вынесены сюда, чтобы тест мог сверить формулировку с матрицей, а
 * компоненты не держали расходящиеся копии «решает ГИП».
 */
import { proposalRoleGates } from "./permissions.ts"

/** Экраны, где показываются предложения системы. */
export type ProposalScreen = "goals" | "decisions" | "rfi" | "canvas"

/** Действия, которые роль видит на конкретном экране (G-F08/P2-05). */
export interface ProposalScreenVisibility {
  /** «Создать цель/решение/RFI» — POST .../goals|decisions|rfis (CREATE). */
  readonly createEntity: boolean
  /** Правка карточек реестра и связей канваса — PATCH (UPDATE). */
  readonly editEntity: boolean
  /** Удаление карточек/узлов — DELETE. */
  readonly deleteEntity: boolean
  /** «Утвердить» у предложения создания — POST .../from-proposal (CREATE). */
  readonly approveProposal: boolean
  /** «Править» у предложения — форма сохраняет через POST .../from-proposal. */
  readonly editProposal: boolean
  /** «Отклонить» у предложения — POST .../proposals/reject (CREATE). */
  readonly rejectProposal: boolean
  /** «Эскалировать» у предложения эскалации — POST /api/rfis/{id}/escalate (GIP/ADMIN). */
  readonly manualEscalateRfi: boolean
  /** «Запустить агент» в панели агента RFI — POST .../agents/rfi/run (CREATE). */
  readonly runRfiAgent: boolean
  /** «Подтвердить эскалацию» агента RFI — POST .../proposals/confirm (GIP/ADMIN). */
  readonly confirmRfiEscalation: boolean
  /** «Отклонить предложение» агента RFI — POST .../proposals/reject (GIP/ADMIN). */
  readonly rejectRfiEscalation: boolean
}

/**
 * Видимость действий на экране для роли. Действия, которых на экране нет
 * (эскалация/агент — только на RFI), всегда false: например, на Goals,
 * Decisions и Canvas кнопка «Эскалировать» не показывается ни одной роли.
 */
export function proposalScreenVisibility(
  screen: ProposalScreen,
  role: string | null | undefined,
): ProposalScreenVisibility {
  const gates = proposalRoleGates(role)
  const common = {
    createEntity: gates.canWrite,
    editEntity: gates.canWrite,
    deleteEntity: gates.canWrite,
    approveProposal: gates.canApproveProposal,
    editProposal: gates.canEditProposal,
    rejectProposal: gates.canRejectProposal,
  }
  if (screen === "rfi") {
    return {
      ...common,
      manualEscalateRfi: gates.canManualEscalateRfi,
      runRfiAgent: gates.canRunRfiAgent,
      confirmRfiEscalation: gates.canDecideRfiEscalation,
      rejectRfiEscalation: gates.canDecideRfiEscalation,
    }
  }
  return {
    ...common,
    manualEscalateRfi: false,
    runRfiAgent: false,
    confirmRfiEscalation: false,
    rejectRfiEscalation: false,
  }
}

// ---------------------------------------------------------------------------
// Формулировки (единый источник для компонентов и тестов)
// ---------------------------------------------------------------------------

/**
 * Роли с правом записи проектных данных по `ROLE_OPERATIONS` (API.md §1.1):
 * ADMIN — полный доступ, ORG_HEAD/GIP/GROUP_LEAD — чтение и запись (CREATE,
 * UPDATE, DELETE); границу проекта держит членство/организация на сервере.
 */
export const WRITE_ROLES_TEXT =
  "ГИП, руководитель группы, руководитель организации или администратор"

/** Роли, которым backend отдаёт решение по эскалации RFI (GIP/ADMIN). */
export const ESCALATION_DECIDER_ROLES_TEXT = "ГИП или администратору"

/**
 * Подсказка под заголовком списка предложений. Для from-proposal (создание
 * цели/решения/RFI из предложения) и отклонения перечислены все роли записи;
 * для эскалации существующего RFI — только ГИП/ADMIN (require_gip_or_admin).
 */
export const PROPOSAL_POLICY_HINTS: Readonly<
  Record<"goal" | "decision" | "rfi", string>
> = {
  goal:
    `Предложения не являются утверждёнными целями: утвердить, поправить или отклонить предложение вправе уполномоченная роль — ${WRITE_ROLES_TEXT}.`,
  decision:
    `Предложения не являются утверждёнными решениями: утвердить, поправить или отклонить предложение вправе уполномоченная роль — ${WRITE_ROLES_TEXT}.`,
  rfi:
    `Предложения не являются утверждёнными RFI: создать RFI из предложения, поправить или отклонить предложение вправе уполномоченная роль — ${WRITE_ROLES_TEXT}. Эскалация существующего RFI доступна только ${ESCALATION_DECIDER_ROLES_TEXT}. Система не создаёт RFI сама.`,
}

/**
 * Пояснение на канвасе для роли без права записи: структуру наполняют все
 * роли с правом записи, а не только ГИП и руководители групп.
 */
export const CANVAS_READ_ONLY_STRUCTURE_HINT =
  `У вашей роли только чтение: структуру наполняют роли с правом записи — ГИП, руководитель группы, руководитель организации и администратор.`

/**
 * Дисклеймер карточки доказательства предложения: до утверждения это не
 * утверждённая сущность; утверждает уполномоченная роль (любая из ролей
 * записи), а не только ГИП.
 */
export const PROPOSAL_NOT_APPROVED_NOTE =
  `Предложение не является утверждённой сущностью проекта: утвердить его вправе уполномоченная роль — ${WRITE_ROLES_TEXT}; окончательную проверку доказательства выполняет человек.`
