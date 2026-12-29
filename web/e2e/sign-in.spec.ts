import { readFile } from 'node:fs/promises'

import { expect, signIn, startApp, test } from './fixtures'

test('a new inventory asks for a password first', async ({ browser }) => {
  const [app, stop] = await startApp('--new')
  const page = await browser.newPage()
  await page.goto(app.url + '/settings')
  await expect(page.getByRole('heading', { name: 'Choose a password' })).toBeVisible()
  const save = page.getByRole('button', { name: 'Save and open the inventory' })
  await page.getByLabel('Password', { exact: true }).fill('a long password')
  await page.getByLabel('Password again').fill('another password')
  await save.click()
  await expect(page.getByRole('alert')).toContainText('not the same')
  await page.getByLabel('Password again').fill('a long password')
  await save.click()
  // It goes on to the page that was opened.
  await expect(page.getByRole('heading', { name: 'Settings', exact: true })).toBeVisible()
  await page.goto(app.url)
  await expect(page.getByRole('heading', { name: /^Parts/ })).toBeVisible()
  await page.close()
  await stop()
})

test('a server asks for its setup code, and shows the settings on every device', async ({ browser }) => {
  const [app, stop] = await startApp('--new', '--server')
  const page = await browser.newPage()
  await page.goto(app.url)
  await page.getByLabel('Setup code').fill('AAAA-AAAA-AAAA')
  await page.getByLabel('Password', { exact: true }).fill('a long password')
  await page.getByLabel('Password again').fill('a long password')
  await page.getByRole('button', { name: 'Save and open the inventory' }).click()
  await expect(page.getByRole('alert')).toContainText('setup code is not right')
  await page.getByLabel('Setup code').fill(app.code.toLowerCase())
  await page.getByRole('button', { name: 'Save and open the inventory' }).click()
  await expect(page.getByRole('heading', { name: /^Parts/ })).toBeVisible()
  await page.goto(app.url + '/settings')
  await expect(page.getByRole('region', { name: 'Password', exact: true })).toBeVisible()
  await expect(page.getByRole('tab', { name: 'Suppliers' })).toBeVisible()
  // What a server listens on is not chosen in the app.
  const network = page.getByRole('region', { name: 'Open on other devices' })
  await expect(network).toContainText('compose.yaml')
  await expect(network.getByRole('switch')).toHaveCount(0)
  await page.close()
  await stop()
})

test('nothing is shown or answered without the password', async ({ page, app, expected }) => {
  expected.errors.push(/401|403/)
  await page.goto(app.url + '/parts?selected=SS14')
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
  await expect(page.getByText('SS14')).toHaveCount(0)
  for (const path of ['overview', 'parts', 'part?id=SS14', 'settings', 'refill', 'part/datasheet?id=STM32F103C8T6']) {
    expect((await page.request.get(`${app.url}/api/${path}`)).status(), path).toBe(401)
  }
  await page.getByLabel('Password').fill('a wrong password')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('alert')).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
})

test('signing in opens the page that was asked for, and signing out closes everything', async ({ page, app }) => {
  await page.goto(app.url + '/refill')
  await page.getByLabel('Password').fill(app.password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { name: 'Refill list' })).toBeVisible()
  const other = await page.context().newPage()
  await other.goto(app.url + '/library')
  await expect(other.getByRole('heading', { name: 'KiCad library' })).toBeVisible()
  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
  expect((await page.request.get(`${app.url}/api/parts`)).status()).toBe(401)
  // The other tab notices it as soon as it asks for something.
  await other.getByRole('link', { name: 'Refill list' }).click()
  await expect(other.getByRole('heading', { name: 'Sign in' })).toBeVisible()
})

test('the password can be changed, which signs out other devices', async ({ browser }) => {
  const [app, stop] = await startApp()
  const [one, other] = await Promise.all([browser.newContext(), browser.newContext()])
  const [page, otherPage] = [await one.newPage(), await other.newPage()]
  await signIn(page, app)
  await signIn(otherPage, app)
  await page.goto(app.url + '/settings')
  const section = page.getByRole('region', { name: 'Password', exact: true })
  await section.getByLabel('Current password').fill(app.password)
  await section.getByLabel('New password').fill('a newer password')
  await section.getByRole('button', { name: 'Change password' }).click()
  await expect(section.getByLabel('New password')).toHaveValue('')
  await otherPage.reload()
  await expect(otherPage.getByRole('heading', { name: 'Sign in' })).toBeVisible()
  await signIn(otherPage, { ...app, password: 'a newer password' })
  await section.getByRole('button', { name: 'Sign out all other devices' }).click()
  await expect(page.getByText(/signed out/i).first()).toBeVisible()
  await otherPage.reload()
  await expect(otherPage.getByRole('heading', { name: 'Sign in' })).toBeVisible()
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Settings', exact: true })).toBeVisible()
  await Promise.all([one.close(), other.close()])
  await stop()
})

test('a saved datasheet opens in the browser', async ({ page, open, app }) => {
  await open('/parts/details?selected=STM32F103C8T6')
  const link = page.getByRole('link', { name: 'Open datasheet' })
  const reply = await page.request.get(new URL((await link.getAttribute('href'))!, app.url).href)
  expect(reply.headers()['content-type']).toBe('application/pdf')
  expect(await reply.body()).toEqual(await readFile(`${app.folder}/samples/datasheet.pdf`))
})
