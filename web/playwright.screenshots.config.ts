import { defineConfig } from '@playwright/test'

import base from './playwright.config'

// Takes the screenshots of the documentation. See e2e/screenshots.take.ts.
export default defineConfig({ ...base, testMatch: 'screenshots.take.ts', workers: 1, fullyParallel: false, retries: 0 })
