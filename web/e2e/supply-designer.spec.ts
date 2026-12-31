import type { Page } from '@playwright/test'

import { expect, signIn, startApp, test } from './fixtures'

/** Sends a request like the app does, and returns the answer. */
async function send(page: Page, method: string, path: string, data: object = {}) {
  const url = new URL(`/api/${path}`, page.url()).href
  const response = await page.request.fetch(url, { method, headers: { 'X-Inventory': '1' }, ...(method === 'GET' ? {} : { data }) })
  expect(response.ok(), await response.text()).toBe(true)
  return response.json()
}

const designs = (page: Page) => page.getByRole('region', { name: /ways? to power it/ })
const tree = (page: Page) => page.getByRole('group', { name: /^Supply tree/ })

test('the designer draws several ways to make the voltages, and compares them', async ({ page, open, expected }) => {
  expected.errors = [/status of 400/]
  await open('/projects')
  await page.getByRole('link', { name: 'Supply designer' }).click()
  await page.getByLabel('Power source').selectOption({ label: '2 Li-ion cells in series' })
  await expect(page.getByLabel('Battery')).toHaveValue('2000 mAh')
  await page.getByLabel('Voltage 1', { exact: true }).fill('5 V')
  await page.getByLabel('Most current 1').fill('800')
  await page.getByLabel('On average 1').fill('100')
  await page.getByRole('button', { name: 'Add a voltage' }).click()
  await page.getByLabel('Voltage 2', { exact: true }).fill('3.3')
  // Nothing is asked while a row is half filled in.
  await expect(page.getByText('What do you need?')).toBeVisible()
  await page.getByLabel('Most current 2').fill('200 mA')
  await expect(designs(page).getByText('Battery life', { exact: true }).first()).toBeVisible()
  await expect(designs(page).getByText('Best').first()).toBeVisible()
  await expect(tree(page).getByRole('listitem')).toHaveCount(3)
  await expect(tree(page)).toContainText('800 mA of')

  // Another design is drawn when it is chosen.
  await expect(designs(page).getByRole('button', { pressed: true })).toHaveAccessibleName('Show Recommended')
  const another = designs(page).getByRole('button', { name: /^Show/, pressed: false }).first()
  const name = (await another.innerText()).trim()
  const before = await tree(page).getAttribute('aria-label')
  await another.click()
  await expect(page.getByRole('heading', { name })).toBeVisible()
  await expect(designs(page).getByRole('button', { pressed: true })).toHaveAccessibleName(`Show ${name}`)
  expect(await tree(page).getAttribute('aria-label')).not.toBe(before)

  // What was entered is still there after a reload.
  await page.reload()
  await expect(page.getByLabel('Voltage 2', { exact: true })).toHaveValue('3.3')

  await page.getByLabel('Voltage', { exact: true }).fill('lots')
  await expect(page.getByRole('alert')).toContainText('Voltage of the source: enter a value such as 3.3 V')
})

test('the designs are filled in from a project, and take the place of its supply', async ({ browser }) => {
  // Has its own app, because it adds projects that other tests would count.
  const [app, stop] = await startApp()
  const page = await browser.newPage()
  await signIn(page, app)
  const { id } = await send(page, 'POST', 'projects', { name: 'Field sensor' })
  const { id: batteryId } = await send(page, 'POST', `projects/${id}/power/rails`, { name: 'Battery', kind: 'source', voltage_v: '3.7', battery_mah: '1000' })
  await send(page, 'POST', `projects/${id}/parts`, { parts: [{ component_id: 'STM32F103C8T6', quantity: '1' }] })
  const { id: railId } = await send(page, 'POST', `projects/${id}/power/rails`, { name: '3V3', kind: 'linear', voltage_v: '3.3', fed_by: String(batteryId) })
  const power = await send(page, 'GET', `projects/${id}/power`)
  const load = power.loads.find(({ part_number }: { part_number: string }) => part_number === 'STM32F103C8T6')
  await send(page, 'PATCH', `projects/${id}/power/loads/${load.line_id}`, { rail_id: railId, current_a: '50 mA' })

  await page.goto(`${app.url}/projects/${id}/power`)
  await page.getByRole('link', { name: 'Design the supply' }).click()
  await expect(page.getByLabel('Power source').locator('option:checked')).toHaveText('Battery')
  await expect(page.getByLabel('Most current 1')).toHaveValue('50 mA')
  await expect(tree(page)).toContainText('For STM32F103C8T6')

  // What it costs is only looked up when asked.
  await page.getByRole('button', { name: 'Look up what they cost' }).click()
  await expect(page.getByRole('button', { name: 'Look up what they cost' })).toBeEnabled()

  await page.getByRole('button', { name: 'Try it in a copy' }).click()
  await expect(page.getByRole('heading', { name: /Power/ }).first()).toBeVisible()
  await expect(page).not.toHaveURL(new RegExp(`/projects/${id}/`))
  await expect(page).toHaveURL(/\/projects\/\d+\/power$/)
  const rails = page.getByRole('region', { name: 'Supply rails' })
  await expect(rails.getByRole('listitem', { name: '3.3 V', exact: true })).toContainText('50 mA')
  // The project itself stays as it was.
  expect((await send(page, 'GET', `projects/${id}/power`)).rails.map(({ name }: { name: string }) => name)).toEqual(['Battery', '3V3'])

  // In the copy, the regulator that was just added goes when another design is used, after a question.
  await page.getByRole('link', { name: 'Design the supply' }).click()
  await page.getByLabel('Voltage 1', { exact: true }).fill('5 V')
  await expect(tree(page)).toContainText('Boost')
  await page.getByRole('button', { name: 'Use it in the project' }).click()
  const question = page.getByRole('alertdialog').or(page.getByRole('dialog'))
  await expect(question).toContainText('Replace the supply of')
  await question.getByRole('button', { name: 'Replace the supply' }).click()
  await expect(page.getByRole('region', { name: 'Supply rails' }).getByRole('listitem', { name: '5 V', exact: true })).toContainText('50 mA')

  // Started from nothing, a design makes a project.
  await page.goto(`${app.url}/projects/supply-designer`)
  await page.getByRole('button', { name: 'Start a project with it' }).click()
  const form = page.getByRole('dialog')
  await form.getByLabel('Name').fill('From a design')
  await form.getByRole('button', { name: /Create|Save|Add/ }).click()
  await expect(page.getByRole('region', { name: 'Supply rails' }).getByRole('listitem', { name: '3.3 V', exact: true })).toBeVisible()
  await page.close()
  await stop()
})
