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

test('the flow shows where the power goes, and how much turns into heat', async ({ page, open }) => {
  const id = await openBudget(page, open, 'Flow test', [{ part_number: 'SENSOR', quantity: 2 }])
  const post = async (path: string, data: object) =>
    (await page.request.post(new URL(`/api/${path}`, page.url()).href, { data, headers: { 'X-Inventory': '1' } })).json()
  const battery = (await post(`projects/${id}/power/rails`, { name: 'Battery', kind: 'source', voltage_v: '5' })).id
  const linear = (await post(`projects/${id}/power/rails`, { name: '3.3 V', kind: 'linear', voltage_v: '3.3', fed_by: String(battery) })).id
  await page.reload()
  const flow = page.getByRole('region', { name: 'Where the power goes' })
  await expect(flow).toContainText('Nothing draws power yet')
  await page.getByLabel('Rail of SENSOR').selectOption(String(linear))
  await page.getByLabel('Current of SENSOR', { exact: true }).fill('10 mA')
  await page.keyboard.press('Tab')
  await page.keyboard.type('1 mA')
  await page.keyboard.press('Tab')
  await page.keyboard.type('10')
  await page.keyboard.press('Enter')
  // Two pieces of 10 mA: 66 mW reach them, and the regulator turns 34 mW into heat.
  await expect(flow).toContainText('Of 100 mW from the source, 66 mW reach the parts (66 %), and 34 mW turn into heat')
  await expect(flow.getByRole('group', { name: /Power flow/ })).toBeVisible()
  await flow.locator('[data-flow^="rail"][data-flow$="heat"]').hover()
  await expect(page.getByRole('tooltip')).toHaveText('3.3 V to Heat in the regulators: 34 mW')
  await flow.getByRole('button', { name: 'On average' }).click()
  // 10 % of the time at 10 mA, the rest at 1 mA: 1.9 mA for each piece.
  await expect(flow).toContainText('Of 19 mW from the source')
  await flow.getByRole('button', { name: 'Show as a table' }).click()
  await expect(flow.getByRole('row', { name: /3\.3 V SENSOR × 2 12\.5 mW 3\.8 mA/ })).toBeVisible()
})

test('each rail shows the width of its trace and its cable', async ({ page, open, expected }) => {
  expected.errors.push(/400/)
  const id = await openBudget(page, open, 'Motor driver', [{ part_number: 'MOTOR', quantity: 2 }])
  await page.getByRole('button', { name: 'Add the power source' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Name').fill('Supply')
  await dialog.getByLabel('Voltage (V)').fill('5')
  await dialog.getByRole('button', { name: 'Add the source' }).click()
  await expect(dialog).toBeHidden()
  const rail = page.getByRole('group', { name: 'Width for Supply' })
  await expect(rail).toContainText('Enter what its parts draw')
  await page.getByLabel('Current of MOTOR', { exact: true }).fill('500 mA')
  await page.keyboard.press('Enter')
  await expect(rail).toContainText('Outer 0.3 mm')

  await rail.getByLabel('Length of the trace of Supply').fill('5 cm')
  await page.keyboard.press('Enter')
  await expect(rail.getByLabel('Length of the trace of Supply')).toHaveValue('50 mm')
  await expect(rail).toContainText(/Loses .* mV/)
  await rail.getByLabel('Length of the cable of Supply').fill('far')
  await page.keyboard.press('Enter')
  await expect(page.getByText('The length of the cable must be a length')).toBeVisible()
  await expect(rail.getByLabel('Length of the cable of Supply')).toHaveValue('')

  await page.getByText('For all rails:').click()
  await page.getByLabel('Copper').selectOption('2 oz (70 µm)')
  await expect(rail).toContainText('Outer 0.15 mm')
  await rail.getByRole('link', { name: 'Open Supply in the calculator' }).click()
  await expect(page.getByLabel('Current (A)')).toHaveValue('1')
  await expect(page.getByLabel('Length of the trace (mm)')).toHaveValue('50 mm')
  await expect(page.getByRole('group', { name: 'Outer layer' })).toContainText('0.15 mm')
  await page.getByRole('link', { name: 'Back to the project' }).click()
  await page.getByRole('link', { name: /See the width for each rail/ }).click()
  await expect(page).toHaveURL(new RegExp(`/projects/${id}/power#trace-widths`))
  await expect(rail).toBeInViewport()
})

test('the pieces of a part are split over two rails and joined again', async ({ page, open }) => {
  const id = await openBudget(page, open, 'Two voltages', [{ part_number: 'LAMP', quantity: 5 }])
  const post = async (path: string, data: object) =>
    (await page.request.post(new URL(`/api/${path}`, page.url()).href, { data, headers: { 'X-Inventory': '1' } })).json()
  await post(`projects/${id}/power/rails`, { name: 'USB', kind: 'source', voltage_v: '5' })
  await post(`projects/${id}/power/rails`, { name: 'Cell', kind: 'source', voltage_v: '3' })
  await page.reload()
  await page.getByLabel('Rail of LAMP').selectOption('USB')
  await page.getByLabel('Current of LAMP', { exact: true }).fill('10 mA')
  await page.keyboard.press('Enter')
  const rail = (name: string) => page.getByRole('region', { name: 'Supply rails' }).getByRole('listitem', { name, exact: true })
  await expect(rail('USB')).toContainText('50 mA')

  await page.getByRole('button', { name: 'Split LAMP' }).click()
  const dialog = page.getByRole('dialog', { name: 'Split LAMP' })
  await dialog.getByLabel('Pieces to split off').fill('2')
  // The first rail that the part is not on yet is chosen already.
  await expect(dialog.getByLabel('Their rail').locator('option:checked')).toHaveText('Cell')
  await dialog.getByRole('button', { name: 'Split into 3 and 2' }).click()
  await expect(dialog).toBeHidden()
  await expect(page.getByRole('listitem', { name: 'LAMP (group 2)' })).toBeFocused()
  await expect(rail('USB')).toContainText('3 × LAMP (group 1) · 30 mA')
  await expect(rail('Cell')).toContainText('2 × LAMP (group 2) · 20 mA')

  await page.getByRole('button', { name: 'Join LAMP (group 2) with group 1' }).click()
  await page.getByRole('button', { name: 'Join them' }).click()
  await expect(page.getByRole('listitem', { name: 'LAMP', exact: true })).toBeVisible()
  await expect(rail('USB')).toContainText('5 × LAMP · 50 mA')
})

test('panels are minimized, and any part is one jump away', async ({ page, open }) => {
  const names = Array.from({ length: 8 }, (_, index) => `CHIP-${index + 1}`)
  const id = await openBudget(page, open, 'Many parts', names.map((part_number) => ({ part_number, quantity: 1 })))
  const panel = (name: string) => page.getByRole('listitem', { name, exact: true })
  await page.getByRole('button', { name: 'Settings of CHIP-2' }).click()
  await expect(page.getByLabel('Rail of CHIP-2')).toBeHidden()
  await expect(page.getByLabel('Rail of CHIP-3')).toBeVisible()
  // It stays so after a reload.
  await page.reload()
  await expect(panel('CHIP-2')).toContainText('On no rail')
  await expect(page.getByLabel('Rail of CHIP-2')).toBeHidden()
  await page.getByRole('button', { name: 'Minimize all' }).click()
  await expect(page.getByLabel('Rail of CHIP-7')).toBeHidden()

  await page.getByLabel('Go to a part').fill('chip-7')
  await page.keyboard.press('Enter')
  await expect(panel('CHIP-7')).toBeFocused()
  await expect(page.getByLabel('Rail of CHIP-7')).toBeInViewport()
  await expect(page.getByLabel('Rail of CHIP-2')).toBeHidden()

  // From the parts list of the project, also when its panel is minimized.
  await open(`/projects/${id}`)
  await page.getByRole('link', { name: 'Power settings of CHIP-8' }).click()
  await expect(panel('CHIP-8')).toBeFocused()
  await expect(page.getByLabel('Rail of CHIP-8')).toBeInViewport()
})
