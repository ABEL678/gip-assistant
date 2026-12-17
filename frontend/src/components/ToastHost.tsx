import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react"
import {
  Toast,
  ToastClose,
  ToastDescription,
  ToastProvider,
  ToastTitle,
  ToastViewport,
  type ToastTone,
} from "@/components/ui/toast"

/**
 * Императивный API тостов для экранов (закрывает пункт ревью шага 4:
 * `ToastProvider` был смонтирован без потребителей).
 *
 * Успех — done-tone, авто-закрытие 5 с; ошибка — attention-tone, 8 с
 * (Спека §4.6, ТЗ §7.6). Radix Toast сам даёт live-регион (`role="status"`).
 */
export interface ToastApi {
  success: (title: string, description?: string) => void
  error: (title: string, description?: string) => void
}

interface ToastItem {
  id: number
  tone: ToastTone
  title: string
  description?: string
}

const ToastContext = createContext<ToastApi | null>(null)

export function ToastHost({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([])
  const nextId = useRef(0)

  const push = useCallback(
    (tone: ToastTone, title: string, description?: string) => {
      nextId.current += 1
      setToasts((current) => [
        ...current,
        { id: nextId.current, tone, title, description },
      ])
    },
    [],
  )

  const remove = useCallback((id: number) => {
    setToasts((current) => current.filter((toast) => toast.id !== id))
  }, [])

  const api = useMemo<ToastApi>(
    () => ({
      success: (title, description) => push("success", title, description),
      error: (title, description) => push("error", title, description),
    }),
    [push],
  )

  return (
    <ToastContext.Provider value={api}>
      <ToastProvider>
        {children}
        <ToastViewport>
          {toasts.map((toast) => (
            <Toast
              key={toast.id}
              tone={toast.tone}
              open
              onOpenChange={(open) => {
                if (!open) remove(toast.id)
              }}
            >
              <div className="grid gap-1">
                <ToastTitle>{toast.title}</ToastTitle>
                {toast.description ? (
                  <ToastDescription>{toast.description}</ToastDescription>
                ) : null}
              </div>
              <ToastClose />
            </Toast>
          ))}
        </ToastViewport>
      </ToastProvider>
    </ToastContext.Provider>
  )
}

export function useToast(): ToastApi {
  const context = useContext(ToastContext)
  if (!context) {
    throw new Error("useToast должен использоваться внутри <ToastHost>")
  }
  return context
}
