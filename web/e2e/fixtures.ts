import { test as base, expect, type Page } from '@playwright/test'
import { spawn, type ChildProcess } from 'node:child_process'
import { fileURLToPath } from 'node:url'

const ROOT = fileURLToPath(new URL('../..', import.meta.url))

export interface App {
  url: string
  folder: string
  password: string
  /** What a server prints for the first password. */
  code: string
}

/** Starts the real app with made-up parts and without a connection to any website. */
export async function startApp(...options: string[]): Promise<[App, () => Promise<void>]> {
  const program: ChildProcess = spawn(
    process.env.PYTHON ?? 'uv',
    [...(process.env.PYTHON ? [] : ['run', '--no-sync', 'python']), 'web/e2e/server.py', '0', '--until-closed', ...options],
    { cwd: ROOT, stdio: ['pipe', 'pipe', 'pipe'], env: { ...process.env, PYTHONIOENCODING: 'utf-8' } },
  )
  let errors = ''
  program.stderr!.on('data', (data) => (errors += data))
  const line = await new Promise<string>((resolve, reject) => {
    let text = ''
    program.stdout!.on('data', (data) => {
      text += data
      if (text.includes('\n')) resolve(text.split('\n')[0])
    })
    program.on('exit', (code) => reject(new Error(`The app stopped with ${code}: ${errors}`)))
  })
  const { port, folder, password, code } = JSON.parse(line)
  const stop = async () => {
    const isDone = new Promise((resolve) => program.on('exit', resolve))
    // The app stops when nobody holds its input any more, so that no process is left behind.
    program.stdin!.end()
    await isDone
  }
  return [{ url: `http://127.0.0.1:${port}`, folder, password, code }, stop]
}

export async function signIn(page: Page, app: App) {
  await page.goto(app.url)
  await page.getByLabel('Password').fill(app.password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { name: 'Home', exact: true })).toBeVisible()
}

interface Fixtures {
  open: (path: string) => Promise<void>
  expected: { errors: RegExp[] }
}

export const test = base.extend<Fixtures, { app: App; cookies: Awaited<ReturnType<ReturnType<Page['context']>['cookies']>> }>({
  app: [
    // Playwright insists on this form.
    // oxlint-disable-next-line no-empty-pattern
    async ({}, use) => {
      const [app, stop] = await startApp()
      await use(app)
      await stop()
    },
    { scope: 'worker', timeout: 60_000 },
  ],
  // Signs in once for all tests of a worker, because checking a password is slow on purpose.
  cookies: [
    async ({ app, browser }, use) => {
      const page = await browser.newPage()
      await signIn(page, app)
      await use(await page.context().cookies())
      await page.close()
    },
    { scope: 'worker' },
  ],
  // A test that causes an error on purpose says so here.
  // oxlint-disable-next-line no-empty-pattern
  expected: async ({}, use) => use({ errors: [] }),
  // Fails a test when the page logs an error, breaks its own security rules, or asks another website for anything.
  page: async ({ page, app, expected }, use) => {
    const problems: string[] = []
    page.on('pageerror', (error) => problems.push(error.message))
    page.on('console', (message) => {
      if (message.type() === 'error') problems.push(message.text())
    })
    page.on('request', (request) => {
      if (!/^(data|blob|about):/.test(request.url()) && !request.url().startsWith('http://127.0.0.1:')) {
        problems.push(`Asked ${request.url()}`)
      }
    })
    await use(page)
    void app
    expect(problems.filter((problem) => !expected.errors.some((pattern) => pattern.test(problem)))).toEqual([])
  },
  open: async ({ page, app, cookies }, use) => {
    await page.context().addCookies(cookies)
    await use(async (path) => {
      await page.goto(app.url + path)
    })
  },
})

export { expect }
