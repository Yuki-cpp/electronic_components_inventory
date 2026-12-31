import type { Page } from '@playwright/test'

import { expect, test } from './fixtures'

/** A project with chips that clash, made through the API. Each test has parts of its own. */
async function makeProject(page: Page, name: string) {
  const send = async (path: string, data: unknown) => {
    const reply = await page.request.post(new URL(`/api/${path}`, page.url()).href, { headers: { 'X-Inventory': '1' }, data })
    expect(reply.ok(), await reply.text()).toBe(true)
    return reply.json()
  }
  const ids = [`ESP32 ${name}`, `BME280 ${name}`, `BMP280 ${name}`]
  for (const id of ids) await send('parts', { id, description: `Chip for ${name}`, component_type: 'Others', quantity: 3 })
  await send('parts', { id: `PCA9306 ${name}`, description: 'IC LEVEL TRANSLATOR I2C', component_type: 'Others', quantity: 3 })
  const { id } = await send('projects', { name })
  await send(`projects/${id}/parts`, { parts: ids.map((component_id) => ({ component_id, quantity: 1 })) })
  return id as number
}

test('a bus is set up, checked and put right from the stock', async ({ page, open }) => {
  await open('/projects')
  const project = await makeProject(page, 'Bus')
  await open(`/projects/${project}`)
  await page.getByRole('navigation', { name: 'Project' }).getByRole('link', { name: 'Connections' }).click()
  await page.getByRole('button', { name: 'Set up the I²C bus' }).click()
  const dialog = page.getByRole('dialog')
  await expect(dialog.getByRole('checkbox', { name: /ESP32 Bus/ })).toBeChecked()
  await dialog.getByLabel('Name').fill('Sensors')
  await dialog.getByRole('button', { name: 'Add the connection' }).click()
  const card = page.getByRole('region', { name: 'Sensors' })
  await expect(card.getByText('BME280 Bus and BMP280 Bus both have the address 0x76.')).toBeVisible()
  await card.getByRole('button', { name: 'Use this address' }).click()
  await expect(card.getByText('both have the address')).toBeHidden()

  for (const [chip, voltage] of [['ESP32 Bus', '3.3'], ['BME280 Bus', '3.3 V'], ['BMP280 Bus', '5']]) {
    await card.getByRole('button', { name: `Change ${chip} on Sensors` }).click()
    await dialog.getByLabel('Voltage of its signals').fill(voltage)
    await dialog.getByRole('button', { name: 'Save' }).click()
    await expect(dialog).toBeHidden()
  }
  const shifter = card.getByRole('listitem').filter({ hasText: 'behind a level shifter' })
  await expect(shifter.getByRole('combobox')).toContainText('PCA9306 Bus')
  await shifter.getByRole('button', { name: 'Add to the project' }).click()
  await expect(card.getByRole('group', { name: 'Behind the level shifter PCA9306 Bus' }).getByRole('button', { name: /BMP280 Bus/ })).toBeVisible()

  // Both sides need resistors now.
  const pullUps = card.getByRole('listitem').filter({ hasText: 'each need a pull-up resistor' })
  await expect(pullUps).toHaveCount(2)
  await pullUps.first().getByRole('button', { name: 'Add to the project' }).click()
  await expect(pullUps).toHaveCount(1)
  await pullUps.getByRole('button').click()
  await expect(card.getByText('No problems found.')).toBeVisible()
  await expect(card.getByText(/^Pull-ups: 2 ×/)).toHaveCount(2)
})

test('chips are added and taken off, and a connection is deleted', async ({ page, open }) => {
  await open('/projects')
  const project = await makeProject(page, 'Serial')
  await open(`/projects/${project}/connections`)
  await page.getByRole('button', { name: 'Set up the I²C bus' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Kind').selectOption('UART (serial)')
  await dialog.getByRole('button', { name: 'Add the connection' }).click()
  const card = page.getByRole('region', { name: 'UART (serial)' })
  await expect(card.getByText('Add the chips that talk to each other.')).toBeVisible()
  await card.getByLabel('Add a chip to UART (serial)').selectOption('BME280 Serial')
  const chip = card.getByRole('button', { name: 'Change BME280 Serial on UART (serial)' })
  await chip.click()
  await dialog.getByLabel('Role').selectOption('Only listens')
  await dialog.getByRole('button', { name: 'Save' }).click()
  await expect(chip).toContainText('Only listens')
  await chip.click()
  await dialog.getByRole('button', { name: 'Take it off' }).click()
  await expect(chip).toBeHidden()
  await card.getByRole('button', { name: 'Delete UART (serial)' }).click()
  await page.getByRole('alertdialog').getByRole('button', { name: 'Delete connection' }).click()
  await expect(page.getByRole('heading', { name: 'Which chips talk to each other?' })).toBeVisible()
})

test('the page fits on a phone', async ({ page, open }) => {
  await page.setViewportSize({ width: 375, height: 800 })
  await open('/projects')
  const project = await makeProject(page, 'Phone')
  await open(`/projects/${project}/connections`)
  await page.getByRole('button', { name: 'Set up the I²C bus' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Add the connection' }).click()
  await expect(page.getByRole('region', { name: 'I²C bus' })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375)
})
