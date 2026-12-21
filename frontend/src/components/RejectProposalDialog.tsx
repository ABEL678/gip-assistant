import { useState } from "react"
import { ConfirmDialog } from "@/components/ConfirmDialog"
import { Textarea } from "@/components/ui/textarea"

const MAX_REASON_LENGTH = 2000

export interface RejectProposalDialogProps {
  open: boolean
  /** Что за предложение отклоняется — для заголовка и описания. */
  title: string
  description: string
  /** Идёт запрос отклонения: диалог не закрывается, кнопки недоступны. */
  pending?: boolean
  onConfirm: (reason: string | null) => void
  onCancel: () => void
}

/**
 * Диалог «Отклонить предложение» (G-B06): необязательная причина (до 2000
 * символов, как в `ProposalRejectIn`) и явное подтверждение. Отклонение
 * сохраняется на сервере (`POST .../proposals/reject`), причина попадает
 * в журнал решений.
 */
export function RejectProposalDialog({
  open,
  title,
  description,
  pending = false,
  onConfirm,
  onCancel,
}: RejectProposalDialogProps) {
  // Состояние причины живёт только пока диалог открыт: при повторном
  // открытии для другого предложения поле чистое.
  if (!open) return null
  return (
    <RejectProposalDialogForm
      title={title}
      description={description}
      pending={pending}
      onConfirm={onConfirm}
      onCancel={onCancel}
    />
  )
}

function RejectProposalDialogForm({
  title,
  description,
  pending,
  onConfirm,
  onCancel,
}: Omit<RejectProposalDialogProps, "open">) {
  const [reason, setReason] = useState("")

  const handleConfirm = () => {
    const trimmed = reason.trim()
    onConfirm(trimmed ? trimmed : null)
  }

  return (
    <ConfirmDialog
      open
      title={title}
      description={description}
      confirmLabel={pending ? "Отклоняю…" : "Отклонить предложение"}
      cancelLabel="Отмена"
      pending={pending}
      onConfirm={handleConfirm}
      onCancel={onCancel}
    >
      <div className="space-y-1.5">
        <label
          htmlFor="proposal-reject-reason"
          className="text-caption font-medium text-foreground"
        >
          Причина отклонения (необязательно)
        </label>
        <Textarea
          id="proposal-reject-reason"
          value={reason}
          onChange={(event) => {
            setReason(event.target.value)
          }}
          maxLength={MAX_REASON_LENGTH}
          rows={2}
          disabled={pending}
          placeholder="Например: дублирует уже принятое решение"
          aria-describedby="proposal-reject-reason-hint"
        />
        <p
          id="proposal-reject-reason-hint"
          className="text-caption text-muted-foreground"
        >
          До {MAX_REASON_LENGTH} символов. Причина, автор и время сохранятся
          на сервере — предложение вернётся с пометкой «отклонено».
        </p>
      </div>
    </ConfirmDialog>
  )
}
