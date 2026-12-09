import { QueryClient } from "@tanstack/react-query"

/**
 * Единственный экземпляр QueryClient приложения.
 * Вынесен из main.tsx, чтобы AuthContext мог вызывать `clear()`
 * при login/logout (план 6.1 §6.2).
 */
export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
})
