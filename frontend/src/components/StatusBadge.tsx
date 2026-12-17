import type { ReactNode } from "react"
import { cn } from "@/lib/utils"

/**
 * Семь смысловых статусов (Спека §2.3, §4.5).
 *
 * Бейдж — всегда «иконка + текст»: subtle-фон, on-текст, solid-иконка.
 * Статус никогда не передаётся только цветом (ТЗ §8.1.2).
 */
export type StatusTone =
  | "wait"
  | "progress"
  | "review"
  | "attention"
  | "done"
  | "closed"
  | "canceled"

const toneStyles: Record<StatusTone, { badge: string; icon: string }> = {
  wait: {
    badge: "bg-status-wait-subtle text-status-wait-on",
    icon: "text-status-wait",
  },
  progress: {
    badge: "bg-status-progress-subtle text-status-progress-on",
    icon: "text-status-progress",
  },
  review: {
    badge: "bg-status-review-subtle text-status-review-on",
    icon: "text-status-review",
  },
  attention: {
    badge: "bg-status-attention-subtle text-status-attention-on",
    icon: "text-status-attention",
  },
  done: {
    badge: "bg-status-done-subtle text-status-done-on",
    icon: "text-status-done",
  },
  closed: {
    badge: "bg-status-closed-subtle text-status-closed-on",
    icon: "text-status-closed",
  },
  canceled: {
    badge: "bg-status-canceled-subtle text-status-canceled-on",
    icon: "text-status-canceled",
  },
}

export interface StatusBadgeProps {
  /** Тон статуса. Неизвестный/отсутствующий код — fallback на `wait`. */
  tone?: StatusTone
  icon: ReactNode
  label: string
  className?: string
  /** Расшифровка статуса (опциональный tooltip нативного title). */
  title?: string
}

export function StatusBadge({
  tone,
  icon,
  label,
  className,
  title,
}: StatusBadgeProps) {
  // Неизвестный код статуса не должен ронять экран (ТЗ §8.7): тон и подпись
  // терпимы к значению, которого нет в словаре тонов.
  const resolvedTone: StatusTone =
    tone && tone in toneStyles ? tone : "wait"
  const styles = toneStyles[resolvedTone]

  return (
    <span
      data-slot="status-badge"
      data-tone={resolvedTone}
      title={title}
      className={cn(
        "inline-flex h-5 w-fit shrink-0 items-center justify-center gap-1 rounded-pill px-2 py-0.5 text-caption whitespace-nowrap",
        styles.badge,
        className,
      )}
    >
      <span
        aria-hidden="true"
        data-slot="status-badge-icon"
        className={cn(
          "inline-flex shrink-0 items-center [&>svg]:size-3",
          styles.icon,
        )}
      >
        {icon}
      </span>
      <span>{label}</span>
    </span>
  )
}
