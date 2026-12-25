import { defineConfig, devices } from "@playwright/test"

/**
 * E2E рабочего места «Агенты» (волна 2.5, задача 6.4).
 *
 * Стенд — Vite dev-server на отдельном порту; весь `/api/**` замокан через
 * `page.route` в самом сценарии (реальный backend/СОД/LLM не поднимаются,
 * прод-`.env` не используется). Chromium: `npx playwright install chromium`.
 */
export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 90_000,
  expect: { timeout: 15_000 },
  reporter: [["list"]],
  use: {
    baseURL: "http://127.0.0.1:4317",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: {
    command: "npm run dev -- --host 127.0.0.1 --port 4317 --strictPort",
    url: "http://127.0.0.1:4317",
    reuseExistingServer: false,
    timeout: 120_000,
    env: { VITE_ENABLE_DEMO_ROUTES: "false" },
  },
})
