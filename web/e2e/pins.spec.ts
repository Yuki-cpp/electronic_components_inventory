import type { Locator } from '@playwright/test'

import { expect, test } from './fixtures'

test('the pins of a chip are planned on its symbol, and one that is used twice is marked', async ({ page, open }) => {
  await open('/projects')
  const post = async (path: string, data: object) =>
    (await page.request.post(new URL(`/api/${path}`, page.url()).href, { data, headers: { 'X-Inventory': '1' } })).json()
  const id = (await post('projects', { name: 'Pin board' })).id
  await post(`projects/${id}/parts`, { parts: [{ component_id: 'USB4105-GF-A', quantity: 1 }, { component_id: 'STM32F103C8T6', quantity: 2 }] })
  await open(`/projects/${id}`)
  await page.getByRole('navigation', { name: 'Project' }).getByRole('link', { name: 'Pins' }).click()
  // The chip with the most pins comes first.
  await expect(page.getByLabel('Chip', { exact: true })).toHaveValue(/\d+/)
  const symbol = page.getByRole('img', { name: /^Symbol of STM32F103C8T6/ })
  const pinOf = (number: string) => symbol.locator(`[data-pin="${number}"]`)
  const all = page.getByRole('region', { name: 'All pins' })
  await expect(all).toContainText('0 of 48 planned')

  // On the drawing, with a function that the symbol names.
  await all.getByLabel('Find a pin').fill('i2c1_scl')
  await expect(all.getByRole('listitem')).toHaveCount(2)
  const number = (await all.getByRole('listitem').first().innerText()).split(/\s/)[0]
  await pinOf(number).click()
  const editor = page.getByRole('region', { name: `(pin ${number})` })
  await editor.getByRole('button', { name: 'I2C1_SCL' }).click()
  await expect(pinOf(number).locator('text')).toHaveText('I2C1_SCL')
  await expect(page.getByRole('region', { name: 'To check' })).toHaveCount(0)

  // The frame goes around all that belongs to the pin, and no further. Its name is drawn with the symbol.
  const name = (await editor.getByRole('heading').innerText()).trim()
  const frameFits = async (pin: string, texts: Locator[]) => {
    const frame = (await pinOf(pin).locator('.plan-frame').boundingBox())!
    const boxes = await Promise.all(texts.map(async (text) => (await text.boundingBox())!))
    const isUpright = frame.height > frame.width
    // The area for clicks is as high as the row of the pin. Without the outline, which a box on the screen includes.
    const across = async (part: string) => Number(await pinOf(pin).locator(part).getAttribute(isUpright ? 'width' : 'height'))
    expect(await across('.plan-frame'), pin).toBeLessThan(await across('.plan-area'))
    const [start, size] = isUpright ? (['y', 'height'] as const) : (['x', 'width'] as const)
    for (const box of boxes) {
      expect(box[start], pin).toBeGreaterThan(frame[start])
      expect(box[start] + box[size], pin).toBeLessThan(frame[start] + frame[size])
    }
    const outer = Math.max(...boxes.map((box) => box[start] + box[size])) - Math.min(...boxes.map((box) => box[start]))
    expect(frame[size] - outer, pin).toBeLessThan(outer)
  }
  await frameFits(number, [symbol.locator('text.name', { hasText: new RegExp(`^${name}$`) }), pinOf(number).locator('text')])

  // It is drawn before the texts, so that it covers no letters.
  expect(await symbol.locator('.plan-chosen').evaluate((frame) => !!(frame.compareDocumentPosition(frame.closest('svg')!.querySelector('text.name')!) & Node.DOCUMENT_POSITION_FOLLOWING))).toBe(true)

  // Typed, for something else as well.
  await editor.getByLabel('Function of the pin').fill('Red LED')
  await editor.getByLabel('Function of the pin').press('Enter')
  await expect(editor).toContainText('is used twice: I2C1_SCL, Red LED.')
  await expect(pinOf(number)).toHaveClass(/has-warning/)
  await expect(page.getByRole('region', { name: 'To check' })).toContainText('1 thing to check')
  await expect(page.getByRole('navigation', { name: 'Project' }).getByRole('link', { name: 'Pins' })).toContainText('1')
  await editor.getByRole('button', { name: 'Remove Red LED' }).click()
  await expect(pinOf(number)).not.toHaveClass(/has-warning/)

  // Dragging moves the picture and chooses nothing.
  await editor.getByRole('button', { name: 'Done' }).click()
  const box = (await pinOf('5').boundingBox())!
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2)
  await page.mouse.down()
  await page.mouse.move(box.x + box.width / 2 + 60, box.y + 40, { steps: 4 })
  await page.mouse.up()
  await expect(page.getByText('Choose a pin on the symbol or in the list')).toBeVisible()
  expect((await pinOf('5').boundingBox())!.x).toBeGreaterThan(box.x + 30)

  // The second piece has a plan of its own, and a part without a symbol says what to do.
  await page.getByLabel('Piece').fill('2')
  await expect(all).toContainText('0 of 48 planned')
  await page.getByLabel('Chip', { exact: true }).selectOption({ label: 'USB4105-GF-A (no symbol)' })
  await expect(page.getByRole('main')).toContainText('It has no KiCad symbol and no pin table yet.')
})
