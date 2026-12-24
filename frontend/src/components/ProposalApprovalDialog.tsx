import { TriangleAlert } from "lucide-react"
import { ConfirmDialog } from "@/components/ConfirmDialog"
import {
  describeProposalApproval,
  type KeyValueLine,
  type ProposalKind,
} from "@/lib/managementActions"

interface ProposalApprovalDialogProps {
  /** goal / decision / rfi — утверждение предложения; rfi_escalation — эскалация RFI. */
  kind: ProposalKind
  /** Название предложения (формулировка/заголовок) для заголовка и последствий. */
  label: string
  /** Утверждение идёт из формы «Править» — в диалекте учитываются правки. */
  edited?: boolean
  /** Основание из карточки предложения: правило, срок, причина, вводные. */
  basis?: KeyValueLine[]
  open: boolean
  pending: boolean
  onConfirm: () => void
  onCancel: () => void
}

/**
 * G-F04: подтверждение утверждения предложения цели/решения/RFI или эскалации
 * RFI. Показывает основание, последствия и явную необратимость; мутация
 * вызывается только из `onConfirm` после нажатия подтверждающей кнопки.
 * Отмена/закрытие/Escape ничего не меняют.
 */
export function ProposalApprovalDialog({
  kind,
  label,
  edited = false,
  basis = [],
  open,
  pending,
  onConfirm,
  onCancel,
}: ProposalApprovalDialogProps) {
  const desc = describeProposalApproval(kind, label, edited)

  return (
    <ConfirmDialog
      open={open}
      title={desc.title}
      description={desc.summary}
      confirmLabel={pending ? desc.pendingLabel : desc.confirmLabel}
      confirmVariant="default"
      pending={pending}
      onConfirm={onConfirm}
      onCancel={onCancel}
    >
      <div className="max-h-[55vh] space-y-3 overflow-y-auto pr-1">
        {basis.length > 0 ? (
          <div className="space-y-1 rounded-md bg-surface-sunken px-3 py-2 text-caption text-foreground">
            <p className="font-medium">Основание</p>
            <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
              {basis.map((line) => (
                <div key={line.label} className="contents">
                  <dt>{line.label}</dt>
                  <dd className="break-words">{line.value}</dd>
                </div>
              ))}
            </dl>
          </div>
        ) : null}

        <div className="space-y-1">
          <p className="text-caption font-medium">Последствия подтверждения</p>
          <ul className="list-disc space-y-1 pl-4 text-caption text-muted-foreground">
            {desc.consequences.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </div>

        <p
          role="note"
          className="flex items-start gap-1.5 rounded-md border border-status-attention bg-status-attention-subtle px-3 py-2 text-caption text-status-attention-on"
        >
          <TriangleAlert
            aria-hidden="true"
            className="mt-0.5 size-4 shrink-0"
          />
          <span>{desc.irreversibilityNote}</span>
        </p>
      </div>
    </ConfirmDialog>
  )
}
