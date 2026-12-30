import type { Page } from '@playwright/test'

import { expect, test } from './fixtures'

/** Makes a project with these parts, and opens its power budget. */
async function openBudget(page: Page, open: (path: string) => Promise<void>, name: string, parts: object[]) {
  await open('/projects')
  const post = async (path: string, data: object) =>
    (await page.request.post(new URL(`/api/${path}`, page.url()).href, { data, headers: { 'X-Inventory': '1' } })).json()
  const { id } = await post('projects', { name })
  await post(`projects/${id}/parts`, { parts })
  await open(`/projects/${id}`)
  await page.getByRole('link', { name: 'Plan the power' }).click()
  return id as number
}

test('a power budget shows the load on each rail and the battery life', async ({ page, open, expected }) => {
  expected.errors.push(/400/)
  await openBudget(page, open, 'Weather station', [
    { component_id: 'STM32F103C8T6', quantity: 1 },
    { part_number: 'RADIO', quantity: 2 },
    { component_id: 'RC0603FR-0710KL', quantity: 4 },
  ])
  await page.getByRole('button', { name: 'Add the power source' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Name').fill('LiPo battery')
  await dialog.getByLabel('Voltage (V)').fill('3.7')
  await dialog.getByLabel('Battery capacity (mAh)').fill('1000')
  await dialog.getByRole('button', { name: 'Add the source' }).click()

  await page.getByRole('button', { name: 'Add a rail' }).click()
  await dialog.getByLabel('Name').fill('3.3 V')
  await dialog.getByLabel('Voltage (V)').fill('5')
  await dialog.getByLabel('Most current it can give').fill('100')
  await dialog.getByRole('button', { name: 'Add the rail' }).click()
  await expect(dialog.getByRole('alert')).toContainText('Use a switching one')
  await dialog.getByLabel('Voltage (V)').fill('3.3')
  await dialog.getByRole('button', { name: 'Add the rail' }).click()
  await expect(dialog).toBeHidden()

  await expect(page.getByText('2 parts without a current.')).toBeVisible()
  await page.getByLabel('Rail of STM32F103C8T6').selectOption('3.3 V')
  // Typed in one go, faster than the app saves.
  await page.getByLabel('Current of STM32F103C8T6', { exact: true }).fill('20')
  await page.keyboard.press('Tab')
  await page.keyboard.type('10 uA')
  await page.keyboard.press('Tab')
  await page.keyboard.type('50')
  await page.keyboard.press('Enter')
  await expect(page.getByLabel('Current of STM32F103C8T6', { exact: true })).toHaveValue('20 mA')
  await expect(page.getByLabel('Current of STM32F103C8T6 asleep')).toHaveValue('10 µA')
  await expect(page.getByLabel('Percent of the time that STM32F103C8T6 is active')).toHaveValue('50%')

  await page.getByLabel('Current of RADIO', { exact: true }).fill('45 mA')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('region', { name: 'What needs attention' })).toContainText('RADIO: It is on no rail yet, so what it draws does not count.')
  await page.getByLabel('Rail of RADIO').selectOption('3.3 V')
  const rail = page.getByRole('listitem', { name: '3.3 V' })
  await expect(rail).toContainText('Too much: 110%')
  await expect(rail).toContainText('110 mA of 100 mA')
  // On average 10.005 mA and 90 mA.
  await expect(page.getByText('10 hours')).toBeVisible()
  await page.getByLabel('Current of RADIO', { exact: true }).fill('a lot')
  await page.keyboard.press('Enter')
  await expect(page.getByText('must be a current')).toBeVisible()
  await expect(page.getByLabel('Current of RADIO', { exact: true })).toHaveValue('45 mA')
  await page.getByLabel('Current of RADIO', { exact: true }).fill('30')
  await page.keyboard.press('Enter')
  await expect(rail).toContainText('Nearly full: 80%')

  await page.getByRole('main').getByRole('link', { name: 'Weather station' }).click()
  const summary = page.getByRole('region', { name: 'Power budget' })
  await expect(summary).toContainText('No supply is overloaded')
  await expect(summary).toContainText('14 hours')
  // Undo brings back what the part draws too.
  await page.getByRole('button', { name: 'Remove RADIO from the project' }).click()
  await expect(summary).toContainText('4.2 days')
  await page.getByRole('button', { name: 'Undo', exact: true }).click()
  await expect(summary).toContainText('14 hours')
})

test('fields that are filled in while the app is slow to save are all kept', async ({ page, open }) => {
  await openBudget(page, open, 'Slow bus', [{ component_id: 'MCP2551-I/SN', quantity: 1 }])
  await page.getByRole('button', { name: 'Add the power source' }).click()
  await page.getByLabel('Name').fill('USB')
  await page.getByLabel('Voltage (V)').fill('5')
  await page.getByRole('button', { name: 'Add the source' }).click()
  await expect(page.getByRole('listitem', { name: 'USB' })).toBeVisible()
  // The current asleep is refused if it arrives before the one while active.
  await page.route('**/power/loads/*', async (route) => {
    if ('current_a' in route.request().postDataJSON()) await new Promise((resolve) => setTimeout(resolve, 400))
    await route.continue()
  })
  await page.getByLabel('Rail of MCP2551-I/SN').selectOption('USB')
  await page.getByLabel('Current of MCP2551-I/SN', { exact: true }).fill('20')
  await page.getByLabel('Current of MCP2551-I/SN asleep').fill('10 uA')
  await page.getByLabel('Percent of the time that MCP2551-I/SN is active').fill('50')
  await page.keyboard.press('Enter')
  await expect(page.getByLabel('Percent of the time that MCP2551-I/SN is active')).toHaveValue('50%')
  await page.reload()
  await expect(page.getByLabel('Current of MCP2551-I/SN', { exact: true })).toHaveValue('20 mA')
  await expect(page.getByLabel('Current of MCP2551-I/SN asleep')).toHaveValue('10 µA')
  await expect(page.getByLabel('Percent of the time that MCP2551-I/SN is active')).toHaveValue('50%')
  await expect(page.getByLabel('Rail of MCP2551-I/SN')).toHaveValue(/\d+/)
})

test('a current is offered from another project, and a deleted rail leaves it', async ({ page, open }) => {
  const part = [{ component_id: 'MCP2551-I/SN', quantity: 1 }]
  const addSource = async () => {
    await page.getByRole('button', { name: 'Add the power source' }).click()
    await page.getByLabel('Name').fill('USB')
    await page.getByLabel('Voltage (V)').fill('5')
    await page.getByRole('button', { name: 'Add the source' }).click()
    // The parts are there before it, and a current entered too early is on no rail.
    await expect(page.getByRole('listitem', { name: 'USB' })).toBeVisible()
  }
  const current = page.getByLabel('Current of MCP2551-I/SN', { exact: true })
  await openBudget(page, open, 'First bus', part)
  await addSource()
  await current.fill('75')
  await page.keyboard.press('Enter')
  await expect(page.getByLabel('Rail of MCP2551-I/SN')).toHaveValue(/\d+/)

  await openBudget(page, open, 'Second bus', part)
  await addSource()
  await page.getByRole('button', { name: 'Use the current of MCP2551-I/SN from First bus' }).click()
  await expect(current).toHaveValue('75 mA')
  await expect(page.getByRole('listitem', { name: 'USB' })).toContainText('75 mA')
  await page.getByRole('button', { name: 'Delete USB' }).click()
  await page.getByRole('button', { name: 'Delete rail' }).click()
  await expect(page.getByRole('button', { name: 'Add the power source' })).toBeVisible()
  await addSource()
  await expect(current).toHaveValue('75 mA')
})
