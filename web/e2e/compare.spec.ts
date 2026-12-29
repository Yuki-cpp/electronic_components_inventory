import type { Page } from '@playwright/test'

import { expect, test } from './fixtures'

const url = (...ids: string[]) => `/parts/compare?${new URLSearchParams(ids.map((id): [string, string] => ['id', id]))}`
const table = (page: Page) => page.getByRole('table', { name: 'The parts beside each other' })
const row = (page: Page, name: string) => table(page).getByRole('row').filter({ has: page.getByRole('rowheader', { name, exact: true }) })
const RESISTORS = ['RC0603FR-0710KL', 'RC0402FR-0710KL']
const CHIP = 'STM32F103C8T6'

test('ticked parts are compared, with what differs between them and their prices', async ({ page, open }) => {
  await open('/parts')
  for (const id of RESISTORS) await page.getByRole('checkbox', { name: `Select ${id}` }).click()
  await page.getByRole('form', { name: 'Change the selected parts' }).getByRole('link', { name: 'Compare' }).click()
  await expect(table(page).getByRole('columnheader')).toHaveCount(2)
  await expect(row(page, 'Resistance').getByRole('cell')).toHaveText(['10 kΩ', '10 kΩ'])
  // The list is in the order of the parts list.
  await expect(row(page, 'Size').getByRole('cell')).toHaveText(['0402', '0603'])
  await expect(table(page).getByText('Cheapest')).toHaveCount(1)
  await expect(table(page).getByRole('link', { name: 'Mouser' })).toHaveCount(2)

  const asked = page.waitForRequest(/compare\/prices.*quantity=500/)
  await page.getByLabel('Price for').fill('500')
  await asked
  await page.getByRole('switch', { name: 'Only differences' }).click()
  await expect(row(page, 'Resistance')).toHaveCount(0)
  await expect(row(page, 'Size')).toBeVisible()
  await page.getByRole('link', { name: RESISTORS[0] }).click()
  await expect(page).toHaveURL(/selected=RC0603FR-0710KL/)
})

test('parts are added and left out on the page', async ({ page, open }) => {
  await open(`/parts/details?selected=${RESISTORS[0]}`)
  await page.getByRole('button', { name: 'More actions' }).click()
  await page.getByRole('menuitem', { name: 'Compare with others' }).click()
  await expect(page.getByText('Add another part')).toBeVisible()
  const add = page.getByRole('button', { name: 'Add a part' })
  await add.click()
  // Parts of the same type come first, without the one that is there.
  await expect(page.getByRole('option')).toHaveCount(5)
  await page.getByRole('option', { name: /RC0402FR-0710KL/ }).click()
  await expect(table(page).getByRole('columnheader')).toHaveCount(2)
  await add.click()
  await page.getByPlaceholder(/Part number/).fill('0.1uF')
  await expect(page.getByRole('option')).toHaveCount(1)
  await page.keyboard.press('Enter')
  await expect(table(page).getByRole('columnheader')).toHaveCount(3)
  await expect(row(page, 'Capacitance').getByRole('cell').last()).toHaveText('0.1 μF')
  await add.click()
  await page.getByPlaceholder(/Part number/).fill('SS14')
  await page.getByRole('option', { name: /SS14/ }).click()
  await expect(add).toHaveCount(0)
  await page.getByRole('button', { name: `Leave out ${RESISTORS[1]}` }).click()
  await expect(table(page).getByRole('columnheader')).toHaveCount(3)
  await expect(page).not.toHaveURL(/RC0402/)
  await expect(add).toBeVisible()
})

test('3D models are at the same scale and turn together', async ({ page, open, app }) => {
  const fetched = await page.request.post(`${app.url}/api/part/files/fetch?id=ATMEGA328P-AU`, { headers: { 'X-Inventory': '1' } })
  expect(fetched.ok()).toBe(true)
  await open(url(CHIP, 'ATMEGA328P-AU', 'USB4105-GF-A'))
  const first = page.getByRole('img', { name: `3D model of ${CHIP}` })
  const second = page.getByRole('img', { name: '3D model of ATMEGA328P-AU' })
  await expect(first).toBeVisible({ timeout: 20_000 })
  await expect(second).toBeVisible({ timeout: 20_000 })
  await expect(table(page).getByText('No 3D model')).toBeVisible()
  await expect(row(page, 'Size of the 3D model').getByRole('cell').first()).toHaveText(/^[\d.]+ × [\d.]+ × [\d.]+ mm$/)

  await first.scrollIntoViewIfNeeded()
  const before = await second.screenshot()
  const box = (await first.boundingBox())!
  await page.mouse.move(box.x + 60, box.y + 60)
  await page.mouse.down()
  await page.mouse.move(box.x + 120, box.y + 70, { steps: 4 })
  await page.mouse.up()
  expect((await second.screenshot()).equals(before)).toBe(false)

  await page.getByRole('button', { name: 'Footprint', exact: true }).click()
  const footprint = page.getByRole('img', { name: `Footprint of ${CHIP}` })
  const other = page.getByRole('img', { name: 'Footprint of ATMEGA328P-AU' })
  const width = async (picture: typeof footprint) => (await picture.getAttribute('viewBox'))!.split(' ')[2]
  expect(await width(footprint)).toBe(await width(other))
})

test('a part that is gone can be left out', async ({ page, open, expected }) => {
  expected.errors.push(/404/)
  await open(url('GONE', RESISTORS[0]))
  await expect(page.getByRole('alert')).toContainText('GONE: Component not found.')
  await expect(table(page).getByRole('columnheader')).toHaveCount(1)
  await page.getByRole('button', { name: 'Leave it out' }).click()
  await expect(page.getByRole('alert')).toHaveCount(0)
})

test('two parts fit beside each other on a phone', async ({ page, open }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await open(url(...RESISTORS))
  await expect(table(page).getByText('10 kΩ')).toHaveCount(2)
  const box = (await table(page).boundingBox())!
  expect(box.x + box.width).toBeLessThanOrEqual(390)
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
})
