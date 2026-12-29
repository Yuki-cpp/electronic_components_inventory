import type { Locator, Page } from '@playwright/test'

import { expect, test } from './fixtures'

const USB = 'USB4105-GF-A'
const LDO = 'AMS1117-3.3'

/** Sends a request like the app does, and returns the answer. */
async function send(page: Page, method: string, path: string, data: object) {
  const url = new URL(`/api/${path}`, page.url()).href
  const response = await page.request.fetch(url, { method, data, headers: { 'X-Inventory': '1' } })
  expect(response.ok(), await response.text()).toBe(true)
  return response.json()
}

const rails = (page: Page) => page.getByRole('region', { name: 'Supply rails' })
const rail = (page: Page, name: string): Locator => rails(page).getByRole('listitem', { name, exact: true })

async function add(page: Page, text: string, button: string) {
  await page.getByLabel('Find a part to add').fill(text)
  await page.getByRole('button', { name: button, exact: true }).click()
}

test.describe.configure({ mode: 'serial' })

test('a USB port makes its 5 V rail, and a regulator on it makes the next one', async ({ page, open }) => {
  await open('/projects')
  const { id } = await send(page, 'POST', 'projects', { name: 'USB sensor' })
  await open(`/projects/${id}/power`)
  await expect(page.getByText('What powers it?')).toBeVisible()
  await add(page, 'USB4105', `Add ${USB} to the project`)
  // Nothing is known yet, so the form starts with a guess that has to be checked.
  await page.getByRole('button', { name: `Fill in what ${USB} gives` }).click()
  const form = page.getByRole('dialog', { name: /Datasheet values/ })
  await expect(form.getByLabel('Voltage it gives')).toHaveValue('5 V')
  await expect(form).toContainText('Check them before you save')
  await form.getByRole('button', { name: 'Save' }).click()
  await expect(form).toBeHidden()
  await expect(rail(page, '5 V')).toContainText(`Power source ${USB}`)

  await add(page, 'AMS1117', `Add ${LDO} to the project`)
  // Its values are known already.
  await expect(page.getByText('Choose what feeds it, and it makes a 3.3 V rail.')).toBeVisible()
  await page.getByLabel(`Rail of ${LDO}`).selectOption('5 V')
  await expect(rail(page, '3.3 V')).toContainText(`Linear regulator ${LDO} from 5 V`)

  await add(page, 'STM32F103', 'Add STM32F103C8T6 to the project')
  await page.getByLabel('Rail of STM32F103C8T6').selectOption('3.3 V')
  await page.getByLabel('Current of STM32F103C8T6', { exact: true }).fill('50')
  await page.keyboard.press('Enter')
  await expect(rail(page, '5 V')).toContainText('50 mA of 500 mA')
  // The regulator could give 1 A, but the USB port does not have that much.
  await expect(rail(page, '3.3 V')).toContainText('Limited by what is left on 5 V. The regulator itself can give 1 A')

  // A deleted rail stays away until it is asked for.
  await page.getByRole('button', { name: 'Delete 3.3 V' }).click()
  await page.getByRole('button', { name: 'Delete rail' }).click()
  await expect(rail(page, '3.3 V')).toHaveCount(0)
  await page.getByRole('button', { name: 'Make its 3.3 V rail' }).click()
  await expect(rail(page, '3.3 V')).toBeVisible()
})

test('a new project with known parts has its rails at once, and undo keeps them', async ({ page, open }) => {
  await open('/projects')
  const { id } = await send(page, 'POST', 'projects', { name: 'Second sensor' })
  await open(`/projects/${id}`)
  await add(page, 'USB4105', `Add ${USB} to the project`)
  await expect(page.getByRole('list', { name: 'Parts of the project' })).toContainText(USB)
  await open(`/projects/${id}/power`)
  await expect(rail(page, '5 V')).toBeVisible()
  await add(page, 'AMS1117', `Add ${LDO} to the project`)
  await page.getByLabel(`Rail of ${LDO}`).selectOption('5 V')
  await expect(rail(page, '3.3 V')).toBeVisible()
  await page.getByRole('main').getByRole('link', { name: 'Second sensor' }).click()
  await page.getByRole('button', { name: `Remove ${LDO} from the project` }).click()
  await page.getByRole('button', { name: 'Undo', exact: true }).click()
  await page.getByRole('link', { name: 'Open the power budget' }).or(page.getByRole('link', { name: /power/i })).first().click()
  await expect(rail(page, '3.3 V')).toContainText(`${LDO} from 5 V`)
})

test('a buck converter project makes a rail in another project', async ({ page, open }) => {
  await open('/projects')
  const { id } = await send(page, 'POST', 'projects', { name: 'Buck converter' })
  await send(page, 'POST', `projects/${id}/parts`, { parts: [{ component_id: 'NRS5020T100MMGJ', quantity: 1 }] })
  await open(`/projects/${id}`)
  await page.getByRole('button', { name: 'Make it a power source' }).click()
  const form = page.getByRole('dialog', { name: 'What Buck converter gives' })
  await form.getByLabel('Type').selectOption('switching')
  await form.getByLabel('Lowest input voltage').fill('7 V')
  await form.getByLabel('Highest input voltage').fill('24 V')
  await form.getByLabel('Highest output current').fill('2 A')
  await form.getByLabel('Fixed output voltage').fill('5 V')
  await form.getByLabel('Efficiency').fill('90')
  await form.getByRole('button', { name: 'Save' }).click()
  await expect(form).toBeHidden()
  await expect(page.getByRole('region', { name: 'Use in other projects' })).toContainText('90')

  const robot = await send(page, 'POST', 'projects', { name: 'Robot' })
  await open(`/projects/${robot.id}/power`)
  await page.getByRole('button', { name: 'Add the power source' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Name').fill('Battery')
  await dialog.getByLabel('Voltage (V)').fill('6')
  await dialog.getByRole('button', { name: 'Add the source' }).click()
  // Until the dialog is gone, it keeps the keyboard to itself.
  await expect(dialog).toBeHidden()
  await add(page, 'buck', 'Add the project Buck converter')
  await page.getByLabel('Rail of Buck converter').selectOption('Battery')
  await expect(rail(page, '5 V')).toContainText('Switching regulator Buck converter from Battery, 90% efficient')
  // 6 V is less than it needs.
  await expect(rail(page, '5 V')).toContainText('7 V')
  await page.getByRole('main').getByRole('link', { name: 'Robot' }).click()
  await expect(page.getByRole('list', { name: 'Parts of the project' })).toContainText('Buck converter')
  await open(`/projects/${id}`)
  await expect(page.getByText('Used in Robot.')).toBeVisible()
})
