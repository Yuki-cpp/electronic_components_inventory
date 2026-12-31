import type { Page } from '@playwright/test'

import { expect, test } from './fixtures'

const send = async (page: Page, method: string, path: string, data: object) =>
  (await page.request.fetch(new URL(`/api/${path}`, page.url()).href, { method, data, headers: { 'X-Inventory': '1' } })).json()

/** Makes a project with a battery, and a copy that sleeps more, has another regulator and one part more. */
async function makeVersions(page: Page, name: string) {
  const { id: first } = await send(page, 'POST', 'projects', { name })
  const { ids } = await send(page, 'POST', `projects/${first}/parts`, {
    parts: [
      { component_id: 'AMS1117-3.3', quantity: 1, note: 'U1' },
      { component_id: 'STM32F103C8T6', quantity: 1, note: 'U2' },
      { component_id: 'RC0603FR-0710KL', quantity: 4 },
    ],
  })
  const { id: battery } = await send(page, 'POST', `projects/${first}/power/rails`, { name: 'Battery', kind: 'source', voltage_v: '5', battery_mah: '1000', usable_percent: '100' })
  const { id: logic } = await send(page, 'POST', `projects/${first}/power/rails`, { name: 'Logic', kind: 'linear', voltage_v: '3.3', fed_by: String(battery) })
  await send(page, 'PATCH', `projects/${first}/power/loads/${ids[1]}`, { rail_id: logic, current_a: '100 mA', sleep_current_a: '0', active_percent: '50' })
  const { id: second } = await send(page, 'POST', `projects/${first}/copy`, { name: `${name} v2` })
  const { rails, loads } = await (await page.request.get(new URL(`/api/projects/${second}/power`, page.url()).href)).json()
  const line = (part: string) => loads.find((load: { part_number: string }) => load.part_number === part).line_id
  const rail = rails.find((found: { name: string }) => found.name === 'Logic').id
  await send(page, 'PATCH', `projects/${second}/power/loads/${line('STM32F103C8T6')}`, { rail_id: rail, current_a: '100 mA', sleep_current_a: '0', active_percent: '10' })
  await send(page, 'DELETE', `projects/${second}/parts/${line('AMS1117-3.3')}`, {})
  await send(page, 'POST', `projects/${second}/parts`, { parts: [{ part_number: 'TPS62162', quantity: 1, note: 'U1' }, { component_id: 'SS14', quantity: 1 }] })
  return { first, second }
}

test('a project is compared with its copy', async ({ page, open }) => {
  await open('/projects')
  const { second } = await makeVersions(page, 'Sensor')
  await open(`/projects/${second}`)
  await page.getByRole('link', { name: 'Compare with another version' }).click()
  // The older one comes first, although the comparison started from the newer one.
  await expect(page.getByLabel('Before')).toHaveValue(/\d/)
  await expect(page.getByLabel('Before').locator('option:checked')).toHaveText('Sensor')
  await expect(page.getByLabel('After').locator('option:checked')).toHaveText('Sensor v2')

  const life = page.getByRole('region', { name: 'Battery life' })
  await expect(life).toContainText('20 hours')
  await expect(life).toContainText('5 times as long')
  await expect(page.getByRole('region', { name: 'Heat in the regulators' })).toContainText('No difference')

  const parts = page.getByRole('region', { name: 'Parts for one unit' })
  await expect(parts).toContainText('1 replaced, 1 added.')
  const replaced = parts.getByRole('row', { name: 'Replaced: AMS1117-3.3' })
  await expect(replaced).toContainText('TPS62162')
  await expect(parts.getByRole('row', { name: 'Added: SS14' })).toContainText('Not in this project')
  await expect(parts).toContainText('2 parts the same in both')
  await expect(parts.getByRole('link', { name: 'STM32F103C8T6' })).toHaveCount(0)
  await page.getByLabel('Only differences').click()
  await expect(parts.getByRole('link', { name: 'STM32F103C8T6' })).toHaveCount(2)

  await page.getByRole('button', { name: 'Swap the two projects' }).click()
  await expect(page.getByLabel('Before').locator('option:checked')).toHaveText('Sensor v2')
  await expect(life).toContainText('3 days shorter (−80%)')
  await expect(parts.getByRole('row', { name: 'Removed: SS14' })).toBeVisible()
})

test('the cost follows the number of units', async ({ page, open }) => {
  await open('/projects')
  const { first, second } = await makeVersions(page, 'Priced')
  await open('/projects')
  await page.getByRole('link', { name: 'Compare two' }).click()
  await page.getByLabel('Before').selectOption(String(first))
  await page.getByLabel('After').selectOption(String(second))
  // In any currency, because another test can choose another DigiKey website.
  const cost = page.getByRole('region', { name: 'Cost of all parts' })
  await expect(cost).toContainText('Without TPS62162, which has no price')
  await expect(cost.getByLabel('Getting prices')).toHaveCount(0)
  const before = await cost.getByRole('definition').first().textContent()
  await cost.getByLabel('Units to price').fill('100')
  await cost.getByLabel('Units to price').press('Enter')
  await expect(cost.getByRole('definition').first()).not.toHaveText(before!)
  await expect(cost.getByRole('definition').first()).toHaveText(/\d/)
  await expect(page).toHaveURL(/units=100/)
})
