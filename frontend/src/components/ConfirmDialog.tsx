import { useRef, type ReactNode } from "react"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Button } from "@/components/ui/button"

type ConfirmButtonVariant = "destructive" | "default" | "outline" | "secondary"

export interface ConfirmDialogProps {
  open: boolean
  /** Заголовок с именем объекта: «Удалить вводную „ГПЗУ“?» (ТЗ §7.4, Спека §4.6). */
  title: string
  description?: string
  /** Текст подтверждающей кнопки (разрушительное действие). */
  confirmLabel?: string
  /**
   * Вариант подтверждающей кнопки. По умолчанию `destructive` (удаление);
   * для управленческих переходов — `default`: действие подтверждается
   * явно, но красная кнопка «удалить» здесь не уместна.
   */
  confirmVariant?: ConfirmButtonVariant
  /** Текст кнопки отказа (по умолчанию «Отмена»). */
  cancelLabel?: string
  /** Идёт действие: диалог не закрывается (Escape/оверлей игнорируются). */
  pending?: boolean
  /** Необязательное содержимое между описанием и кнопками (например, причина). */
  children?: ReactNode
  onConfirm: () => void
  onCancel: () => void
}

/**
 * Подтверждение разрушительного действия (ТЗ §7.4–7.5, Спека §4.6).
 *
 * Dialog без canvas-специфики: имя объекта в заголовке, первая кнопка —
 * безопасное действие и фокус по умолчанию на «Отмена», Escape закрывает с
 * возвратом фокуса (Radix Dialog), во время `pending` диалог не закрывается.
 */
export function ConfirmDialog({
  open,
  title,
  description,
  confirmLabel = "Удалить",
  confirmVariant = "destructive",
  cancelLabel = "Отмена",
  pending = false,
  children,
  onConfirm,
  onCancel,
}: ConfirmDialogProps) {
  const cancelRef = useRef<HTMLButtonElement>(null)

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (next) return
        if (pending) return
        onCancel()
      }}
    >
      <DialogContent
        className="sm:max-w-[425px]"
        onOpenAutoFocus={(event) => {
          // Фокус по умолчанию — на безопасном действии, а не на «Удалить».
          event.preventDefault()
          cancelRef.current?.focus()
        }}
      >
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          {description ? (
            <DialogDescription>{description}</DialogDescription>
          ) : null}
        </DialogHeader>
        {children}
        <DialogFooter>
          <Button
            ref={cancelRef}
            variant="outline"
            onClick={onCancel}
            disabled={pending}
          >
            {cancelLabel}
          </Button>
          <Button variant={confirmVariant} onClick={onConfirm} disabled={pending}>
            {confirmLabel}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
