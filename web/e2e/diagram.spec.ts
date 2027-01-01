import type { Page } from '@playwright/test'

import { expect, test } from './fixtures'

async function newProject(page: Page, open: (path: string) => Promise<void>, name: string) {
  await open('/projects')
  await page.getByRole('button', { name: 'New project' }).click()
  await page.getByLabel('Name').fill(name)
  await page.getByRole('button', { name: 'Create project' }).click()
  await expect(page.getByRole('heading', { name })).toBeVisible()
  await page.getByRole('navigation', { name: 'Project' }).getByRole('link', { name: 'Diagram' }).click()
}

const blockOf = (page: Page, name: string) => page.locator('[data-block]').filter({ has: page.getByRole('button', { name: new RegExp(`^${name},`) }) })

test('blocks are filled, linked and turn green', async ({ page, open }) => {
  await newProject(page, open, 'Weather station')
  await page.getByRole('button', { name: 'Start with the usual blocks' }).click()
  const [controller, sensors] = [blockOf(page, 'Microcontroller'), blockOf(page, 'Sensors')]
  await expect(controller).toHaveAttribute('data-state', 'empty')

  // Dropped from the inventory, it also goes in the parts list, and what it needs is offered for the same block.
  await page.getByLabel('Find a part for the diagram').fill('STM32F103')
  const found = page.getByRole('list', { name: 'Parts of the inventory' })
  await found.getByRole('listitem').filter({ hasText: 'STM32F103C8T6' }).dragTo(controller)
  const offer = page.getByRole('dialog', { name: 'Parts that go with STM32F103C8T6' })
  await offer.getByRole('button', { name: 'Not now' }).click()
  await expect(offer).toBeHidden()
  await expect(controller).toHaveAttribute('data-state', 'ready')
  await expect(controller).toContainText('STM32F103C8T6')

  // With the plus of the part, one that is not owned.
  await sensors.getByRole('button').click()
  await page.getByLabel('Find a part for the diagram').fill('BME280')
  await page.getByRole('button', { name: 'Put BME280 in Sensors, as a part you do not own' }).click()
  await expect(sensors).toHaveAttribute('data-state', 'short')
  await expect(page.getByRole('status').filter({ hasText: 'ready' })).toHaveText('1 of 5 blocks ready')

  // The line between their chips is the connection that the app checks.
  await page.getByLabel('Link Sensors to').selectOption('Microcontroller')
  const link = page.getByRole('dialog', { name: 'Link Sensors and Microcontroller' })
  await expect(link.getByLabel('Kind')).toHaveValue('i2c')
  await expect(link.getByText('where the app checks it')).toBeVisible()
  await link.getByRole('button', { name: 'Link them' }).click()
  await expect(link).toBeHidden()
  await page.getByRole('button', { name: /^I²C bus, from Microcontroller to Sensors/ }).click()
  await expect(page.getByRole('region', { name: 'Microcontroller – Sensors' })).toContainText('BME280')
  await page.getByRole('link', { name: 'Change and check it under Connections' }).click()
  await expect(page).toHaveURL(/\/connections$/)
  await expect(page.getByRole('main').getByText('BME280').first()).toBeVisible()

  await page.getByRole('navigation', { name: 'Project' }).getByRole('link', { name: 'Parts' }).click()
  const parts = page.getByRole('list', { name: 'Parts of the project' })
  await expect(parts.getByLabel('Quantity of STM32F103C8T6 per unit')).toHaveValue('1')
  await expect(parts.getByRole('listitem').filter({ hasText: 'BME280' })).toContainText('Not in your inventory')
})

test('blocks are moved, linked by hand, and come back after Undo', async ({ page, open }) => {
  await newProject(page, open, 'Moving blocks')
  await page.getByRole('button', { name: 'Add a block' }).click()
  await page.getByRole('menuitem', { name: 'Power' }).click()
  await page.getByRole('button', { name: 'Add a block' }).click()
  await page.getByRole('menuitem', { name: 'Display' }).click()
  const [power, display] = [blockOf(page, 'Power'), blockOf(page, 'Display')]
  await expect(display).toBeVisible()
  const before = (await display.boundingBox())!
  await page.mouse.move(before.x + 90, before.y + 20)
  await page.mouse.down()
  await page.mouse.move(before.x + 120, before.y + 100, { steps: 4 })
  const saved = page.waitForResponse((reply) => reply.request().method() === 'PATCH')
  await page.mouse.up()
  expect((await saved).ok()).toBe(true)
  const top = await display.evaluate((element) => element.style.top)
  expect(Number.parseInt(top)).toBeGreaterThan(80)
  // With the keyboard too, and it is still there after a reload.
  const savedKey = page.waitForResponse((reply) => reply.request().method() === 'PATCH')
  await display.getByRole('button').press('ArrowDown')
  await savedKey
  await page.reload()
  await expect(display).toHaveCSS('top', `${Number.parseInt(top) + 20}px`)

  // A line pulled from one block to the other.
  const [from, to] = [(await power.boundingBox())!, (await display.boundingBox())!]
  await page.mouse.move(from.x + from.width, from.y + from.height / 2)
  await page.mouse.down()
  await page.mouse.move(to.x + 60, to.y + 60, { steps: 5 })
  await page.mouse.up()
  const link = page.getByRole('dialog', { name: 'Link Power and Display' })
  await link.getByLabel('Name').fill('5 V')
  await link.getByRole('button', { name: 'Link them' }).click()
  const line = page.getByRole('button', { name: '5 V, from Power to Display' })
  await expect(line).toBeVisible()

  await power.getByRole('button').click()
  await page.getByRole('button', { name: 'Delete block' }).click()
  await expect(power).toBeHidden()
  await expect(line).toBeHidden()
  await page.getByRole('button', { name: 'Undo' }).click()
  await expect(power).toBeVisible()
  await expect(line).toBeVisible()
})

test('a supply that is no part of the project is drawn as a block of its own', async ({ page, open }) => {
  await newProject(page, open, 'Fed from outside')
  await page.getByRole('button', { name: 'Start with the usual blocks' }).click()
  const controller = blockOf(page, 'Microcontroller')
  await controller.getByRole('button').click()
  await page.getByLabel('Find a part for the diagram').fill('CHIP')
  await page.getByRole('button', { name: 'Put CHIP in Microcontroller, as a part you do not own' }).click()
  await expect(controller).toContainText('CHIP')
  await page.getByRole('link', { name: 'Power settings of CHIP' }).click()
  await page.getByRole('button', { name: 'Add the power source' }).click()
  await page.getByLabel('Name').fill('Wall plug')
  await page.getByLabel('Voltage (V)').fill('12')
  await page.getByRole('button', { name: 'Add the source' }).click()
  await page.getByLabel('Rail of CHIP').selectOption('Wall plug')
  await expect(page.getByRole('region', { name: 'Supply rails' })).toContainText('CHIP · no current')

  await page.getByRole('navigation', { name: 'Project' }).getByRole('link', { name: 'Diagram' }).click()
  const supply = page.locator('[data-supply]')
  await expect(supply).toContainText('Power source · 12 V')
  await expect(page.getByRole('button', { name: 'Wall plug, from Wall plug to Microcontroller' })).toBeVisible()
  await supply.getByRole('button').click()
  await expect(page.getByRole('region', { name: 'Wall plug' })).toContainText('Power source: 12 V')
  // It is moved like a block, and stays there.
  const top = await supply.evaluate((element) => Number.parseInt(element.style.top))
  const saved = page.waitForResponse((reply) => reply.request().method() === 'PATCH')
  await supply.getByRole('button').press('ArrowDown')
  await saved
  await page.reload()
  await expect(supply).toHaveCSS('top', `${top + 20}px`)
  await supply.getByRole('button').click()
  await page.getByRole('link', { name: 'Change it under Power' }).click()
  await expect(page.getByRole('region', { name: 'Supply rails' }).getByRole('listitem', { name: 'Wall plug', exact: true })).toBeFocused()
})

test.describe('on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true })

  test('the diagram fits, and a part goes in a block with two taps', async ({ page, open }) => {
    await newProject(page, open, 'Pocket diagram')
    await page.getByRole('button', { name: 'Start with the usual blocks' }).tap()
    const outputs = blockOf(page, 'Outputs')
    await expect(outputs).toBeVisible()
    await page.getByRole('button', { name: 'Show all of it' }).tap()
    // Inside of the drawing, without having to move it.
    await expect(async () => {
      const [box, drawing] = [(await outputs.boundingBox())!, (await page.locator('.diagram').boundingBox())!]
      expect(box.x + box.width).toBeLessThanOrEqual(drawing.x + drawing.width)
    }).toPass()
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
    await outputs.getByRole('button').tap()
    await page.getByLabel('Find a part for the diagram').fill('SS14')
    await page.getByRole('button', { name: 'Put SS14 in Outputs' }).tap()
    await expect(outputs).toHaveAttribute('data-state', 'ready')
    await page.getByLabel('Quantity of SS14 in Outputs').fill('3')
    await page.getByLabel('Quantity of SS14 in Outputs').press('Enter')
    await expect(outputs).toContainText('3 ×')
  })
})
