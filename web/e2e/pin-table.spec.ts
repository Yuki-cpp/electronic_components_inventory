import { expect, test } from './fixtures'

test('a chip without a symbol gets a pin table, which the pin planner uses', async ({ page, open }) => {
  await open('/projects')
  const send = async (method: string, path: string, data?: object) =>
    (await page.request.fetch(new URL(`/api/${path}`, page.url()).href, { method, data, headers: { 'X-Inventory': '1' } })).json()
  await send('POST', 'parts', { id: 'TABLECHIP', component_type: 'Others', description: 'Chip without a symbol', quantity: 2 })
  await send('POST', 'part/companions?id=TABLECHIP', { type: 'Capacitors', value: '22uF', purpose: 'Bulk', note: 'Its size depends on the regulator.' })
  const { id } = await send('POST', 'projects', { name: 'Table board' })
  await send('POST', `projects/${id}/parts`, { parts: [{ component_id: 'TABLECHIP', quantity: 1 }] })

  // On the part, the companion says how to choose it, and the pin table is one click away.
  await open('/parts/details?selected=TABLECHIP&tab=projects')
  await expect(page.getByRole('region', { name: 'Companion parts' })).toContainText('How to choose it: Its size depends on the regulator.')
  await open('/parts/details?selected=TABLECHIP&tab=specs')
  await page.getByRole('link', { name: 'Fill in the pin table' }).click()
  await page.getByLabel('Number of new pin').fill('1')
  await page.getByLabel('Name of pin 1').fill('VDD')
  await page.getByLabel('Type of pin 1').selectOption({ label: 'Power input' })
  await page.getByRole('button', { name: 'Add a pin' }).click()
  await page.getByLabel('Number of new pin').fill('2')
  await page.getByLabel('Name of pin 2').fill('PA0')
  await page.getByLabel('Functions of pin 2').fill('USART1_TX, TIM1_CH1')
  await page.getByLabel('I/O structure of pin 2').fill('FT')
  await page.getByRole('button', { name: 'Save the table' }).click()
  await expect(page.getByText('2 pins saved')).toBeVisible()

  // The planner lists them without a drawing.
  await open(`/projects/${id}/pins`)
  await expect(page.getByText('Its pins come from')).toBeVisible()
  const all = page.getByRole('region', { name: 'All pins' })
  await all.getByRole('button', { name: 'PA0' }).click()
  await page.getByRole('region', { name: 'PA0' }).getByRole('button', { name: 'USART1_TX' }).click()
  await expect(all).toContainText('1 of 2 planned')
})

test('a pin table that an agent filled in meanwhile shows up, and a pin without a number is not dropped', async ({ page, open, expected }) => {
  await open('/projects')
  const send = async (method: string, path: string, data: object) =>
    (await page.request.fetch(new URL(`/api/${path}`, page.url()).href, { method, data, headers: { 'X-Inventory': '1' } })).json()
  await send('POST', 'parts', { id: 'LATECHIP', component_type: 'Others', description: 'Chip without a symbol', quantity: 1 })
  await open('/parts/details?selected=LATECHIP&tab=specs')
  const link = page.getByRole('link', { name: 'Fill in the pin table' })
  await expect(link).toBeVisible()

  // The details still know the empty table when the page opens.
  await send('PUT', 'part/pin-table?id=LATECHIP', { pins: [{ pin: '1', name: 'VDD', type: 'power_in' }] })
  await link.click()
  await expect(page.getByLabel('Name of pin 1')).toHaveValue('VDD')

  await page.getByRole('button', { name: 'Add a pin' }).click()
  expected.errors.push(/400/)
  await page.getByLabel('Functions of pin new pin').fill('USART1_TX')
  await page.getByRole('button', { name: 'Save the table' }).click()
  await expect(page.getByText('Each pin needs its number')).toBeVisible()
  await expect(page.getByLabel('Functions of pin new pin')).toHaveValue('USART1_TX')

  // Rows that were cleared are left out.
  await page.getByLabel('Functions of pin new pin').fill('')
  await page.getByLabel('Name of pin 1').fill('')
  await page.getByLabel('Type of pin 1').selectOption({ label: 'Not known' })
  await page.getByLabel('Number of 1').fill('')
  await page.getByRole('button', { name: 'Save the table' }).click()
  await expect(page.getByText('0 pins saved')).toBeVisible()
})
