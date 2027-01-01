import { fileURLToPath, URL } from "node:url"
import react from "@vitejs/plugin-react"
import { defineConfig } from "vitest/config"

// Vitest + RTL для компонентных тестов фронтенда GIP (волна 2.4B):
// существующие тесты `tests/*.test.ts` остаются на `node --test`
// (`npm run test:unit`), здесь — компонентные тесты `tests/**/*.test.tsx`
// (agent-builder и CDE-tracker).
export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      "@": fileURLToPath(new URL("./src", import.meta.url)),
    },
  },
  test: {
    environment: "jsdom",
    include: ["tests/**/*.test.tsx"],
    setupFiles: ["./tests/agent-builder/setup.ts"],
    css: false,
    restoreMocks: true,
  },
})
