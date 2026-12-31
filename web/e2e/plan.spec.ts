import { expect, test } from './fixtures'

test('several projects are planned together, and what they share is marked', async ({ page, open }) => {
  await open('/projects')
  const post = async (path: string, data: object) =>
    (await page.request.post(new URL(`/api/${path}`, page.url()).href, { data, headers: { 'X-Inventory': '1' } })).json()
  const first = (await post('projects', { name: 'Plan A' })).id
  const second = (await post('projects', { name: 'Plan B' })).id
  // STM32F103C8T6 has 3 in stock: enough for each alone, not for both.
  await post(`projects/${first}/parts`, { parts: [{ component_id: 'STM32F103C8T6', quantity: 2 }] })
  await post(`projects/${second}/parts`, { parts: [{ component_id: 'STM32F103C8T6', quantity: 2 }] })
  await open('/projects')
  await page.getByRole('link', { name: 'Plan several' }).click()
  await page.getByLabel('Plan Plan A').check()
  await page.getByLabel('Plan Plan B').check()
  const needs = page.getByRole('region', { name: 'What the plan needs' })
  await expect(needs).toContainText('1 part short for all of them together, 1 of them only because the projects share it.')
  const row = needs.getByRole('row').filter({ hasText: 'STM32F103C8T6' })
  await expect(row).toContainText('Shared')
  await expect(row).toContainText('Plan A: 2')
  await page.getByLabel('Plan Plan B').uncheck()
  await expect(needs).toContainText('The stock is enough for all of them.')
  await page.getByLabel('Units of Plan A').fill('2')
  await page.getByLabel('Units of Plan A').press('Enter')
  await expect(needs).toContainText('1 part short for all of them together.')
})

test('a project is copied with its parts', async ({ page, open }) => {
  await open('/projects')
  const post = async (path: string, data: object) =>
    (await page.request.post(new URL(`/api/${path}`, page.url()).href, { data, headers: { 'X-Inventory': '1' } })).json()
  const id = (await post('projects', { name: 'Copy me' })).id
  await post(`projects/${id}/parts`, { parts: [{ component_id: 'SS14', quantity: 3 }] })
  await open(`/projects/${id}`)
  await page.getByRole('button', { name: 'Make a copy of the project' }).click()
  await expect(page.getByRole('heading', { name: 'Copy me (copy)', level: 1 })).toBeVisible()
  await expect(page.getByRole('main')).toContainText('SS14')
})
