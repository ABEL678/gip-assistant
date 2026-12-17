import { z } from "zod"
import {
  type Rfi,
  type RfiProposal,
  type RfiState,
} from "@/api/rfiApi"

/** Состояния RFI в порядке отображения. */
export const RFI_STATE_VALUES = [
  "open",
  "sent",
  "answered",
  "registered",
  "closed",
  "escalated",
] as const satisfies readonly RfiState[]

export interface RfiFormSchemaOptions {
  /** Причина обязательна — при создании RFI и утверждении предложения. */
  causeRequired: boolean
  /**
   * Срок обязателен: у существующего RFI он уже задан (очистить нельзя),
   * у предложения — обязателен по контракту `RfiProposalApprove`.
   */
  dueDateRequired: boolean
}

/**
 * Схема формы RFI (Спека §4.3): обязательный заголовок, длина — по DTO
 * `RfiCreate`/`RfiUpdate`; причина — ровно одна (решение XOR цель).
 */
export function rfiFormSchema({
  causeRequired,
  dueDateRequired,
}: RfiFormSchemaOptions) {
  return z
    .object({
      title: z
        .string()
        .trim()
        .min(1, "Укажите заголовок RFI")
        .max(1000, "Заголовок не длиннее 1000 символов"),
      causeType: z.enum(["decision", "goal"]),
      rfi_cause_decision_id: z.string(),
      rfi_cause_goal_id: z.string(),
      rfi_due_date: z.string(),
      rfi_state: z.enum(RFI_STATE_VALUES),
    })
    .superRefine((values, ctx) => {
      if (causeRequired) {
        const isDecision = values.causeType === "decision"
        const causeId = isDecision
          ? values.rfi_cause_decision_id
          : values.rfi_cause_goal_id
        if (!causeId) {
          ctx.addIssue({
            code: "custom",
            path: [isDecision ? "rfi_cause_decision_id" : "rfi_cause_goal_id"],
            message: isDecision ? "Выберите решение" : "Выберите цель",
          })
        }
      }
      if (dueDateRequired && !values.rfi_due_date) {
        ctx.addIssue({
          code: "custom",
          path: ["rfi_due_date"],
          message: "Укажите срок RFI",
        })
      }
    })
}

export type RfiFormValues = z.infer<ReturnType<typeof rfiFormSchema>>

/**
 * Начальные значения формы: edit — из `initialData`, утверждение
 * предложения — из `initialProposal`, создание — пустая форма.
 */
export function rfiFormDefaults(
  initialData: Rfi | null | undefined,
  initialProposal: RfiProposal | null,
): RfiFormValues {
  const proposal = initialData ? null : initialProposal
  const causeType: RfiFormValues["causeType"] =
    initialData?.rfi_cause_goal_id || proposal?.reason_goal_id
      ? "goal"
      : "decision"
  return {
    title: initialData?.title ?? proposal?.formulation ?? "",
    causeType,
    rfi_cause_decision_id:
      initialData?.rfi_cause_decision_id ?? proposal?.reason_decision_id ?? "",
    rfi_cause_goal_id:
      initialData?.rfi_cause_goal_id ?? proposal?.reason_goal_id ?? "",
    rfi_due_date: initialData?.rfi_due_date ?? proposal?.rfi_due_date ?? "",
    rfi_state: initialData?.rfi_state ?? "open",
  }
}
