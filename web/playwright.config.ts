import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: 'e2e',
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  workers: process.env.CI ? 2 : 4,
  timeout: 30_000,
  expect: { timeout: 7_000 },
  use: {
    // Edge is on every Windows computer. Elsewhere, set BROWSER_CHANNEL to nothing to use Playwright's own browser.
    channel: (process.env.BROWSER_CHANNEL ?? 'msedge') || undefined,
    viewport: { width: 1366, height: 768 },
    colorScheme: 'light',
    screenshot: 'only-on-failure',
  },
})
