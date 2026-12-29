import type { Page } from '@playwright/test'

import { expect, test } from './fixtures'

const CHIP = '/parts/details?selected=STM32F103C8T6'
const details = (page: Page) => page.getByRole('main')
const kicad = (page: Page) => details(page).getByRole('region', { name: 'KiCad files' })
const heavy = /preview|drawing|model|occt|wasm/

test('nothing for the previews is loaded until they come into view, and the 3D viewer only when chosen', async ({ page, open }) => {
  const asked: string[] = []
  page.on('request', (request) => {
    if (heavy.test(request.url())) asked.push(new URL(request.url()).pathname)
  })
  await page.setViewportSize({ width: 1000, height: 600 })
  await open(CHIP)
  await expect(details(page).getByRole('heading', { name: 'STM32F103C8T6' })).toBeVisible()
  await expect(kicad(page)).toBeAttached()
  await page.waitForLoadState('networkidle')
  expect(asked).toEqual([])
  await kicad(page).scrollIntoViewIfNeeded()
  await expect(page.getByRole('img', { name: 'Symbol of STM32F103C8T6' })).toBeVisible()
  await page.waitForLoadState('networkidle')
  expect(asked.filter((path) => /occt|wasm|model/.test(path))).toEqual([])
  await kicad(page).getByRole('button', { name: '3D model', exact: true }).click()
  await expect(page.getByRole('img', { name: '3D model of STM32F103C8T6' })).toBeVisible({ timeout: 20_000 })
  expect(asked.some((path) => path.endsWith('.wasm'))).toBe(true)
})

test('a folded section loads no previews', async ({ page, open }) => {
  await open('/parts/details?selected=SS14')
  await kicad(page).getByRole('button', { name: 'KiCad files', exact: true }).click()
  const asked: string[] = []
  page.on('request', (request) => {
    if (heavy.test(request.url())) asked.push(new URL(request.url()).pathname)
  })
  await open(CHIP)
  const heading = kicad(page).getByRole('button', { name: 'KiCad files', exact: true })
  await heading.scrollIntoViewIfNeeded()
  await expect(heading).toBeInViewport()
  await page.waitForLoadState('networkidle')
  expect(asked).toEqual([])
  await heading.click()
  await kicad(page).getByText('Get KiCad files from').scrollIntoViewIfNeeded()
  await expect(page.getByRole('img', { name: 'Symbol of STM32F103C8T6' })).toBeVisible()
})

test('the symbol, footprint and 3D model show, and can be enlarged', async ({ page, open }) => {
  await open(CHIP)
  await kicad(page).scrollIntoViewIfNeeded()
  const symbol = page.getByRole('img', { name: 'Symbol of STM32F103C8T6' })
  await expect(symbol).toContainText('OSC_IN')
  await expect(symbol.locator('tspan', { hasText: 'RESET' })).toHaveAttribute('text-decoration', 'overline')
  await kicad(page).getByRole('button', { name: 'Footprint', exact: true }).click()
  const footprint = page.getByRole('img', { name: 'Footprint of STM32F103C8T6' })
  await expect(footprint.locator('path.pad')).toHaveCount(48)
  await kicad(page).getByRole('button', { name: 'Enlarge the preview' }).click()
  const dialog = page.getByRole('dialog', { name: 'STM32F103C8T6' })
  const width = async () => Number((await footprint.getAttribute('viewBox'))!.split(' ')[2])
  const whole = await width()
  await dialog.getByRole('button', { name: 'Zoom in' }).click()
  expect(await width()).toBeLessThan(whole)
  await footprint.hover()
  await page.mouse.wheel(0, -300)
  await expect.poll(width).toBeLessThan(whole / 1.5)
  await dialog.getByRole('button', { name: 'Show all of it' }).click()
  expect(await width()).toBe(whole)
  await dialog.getByRole('button', { name: '3D model', exact: true }).click()
  const model = page.getByRole('img', { name: '3D model of STM32F103C8T6' })
  await expect(model).toBeVisible({ timeout: 20_000 })
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  await expect(model).toBeVisible()
})

test('changing the stock does not load a preview again', async ({ page, open }) => {
  await open(CHIP)
  await kicad(page).scrollIntoViewIfNeeded()
  await expect(page.getByRole('img', { name: /^Symbol of/ })).toBeVisible()
  const asked: string[] = []
  page.on('request', (request) => asked.push(new URL(request.url()).pathname))
  await details(page).getByRole('button', { name: 'Add one piece' }).click()
  await expect.poll(() => asked.includes('/api/part')).toBe(true)
  await page.waitForLoadState('networkidle')
  expect(asked).not.toContain('/api/part/drawing')
  // Other tests count on how many there are.
  const stock = details(page).getByRole('region', { name: 'Stock', exact: true })
  await stock.getByRole('button', { name: 'Undo the last change' }).click()
  await expect(stock.getByRole('button', { name: 'Undo the last change' })).toHaveCount(0)
})

test('a broken 3D model says so, and the page keeps working', async ({ page, open, expected }) => {
  // Its made-up footprint has nothing to draw, so there is no board either.
  expected.errors.push(/400/)
  await open('/parts/details?selected=MCP2551-I%2FSN')
  await kicad(page).scrollIntoViewIfNeeded()
  await kicad(page).getByRole('button', { name: '3D model', exact: true }).click()
  await expect(kicad(page).getByRole('alert')).toContainText('broken.step: it is damaged', { timeout: 20_000 })
  await kicad(page).getByRole('button', { name: 'Symbol', exact: true }).click()
  await expect(page.getByRole('img', { name: 'Symbol of MCP2551-I/SN' })).toBeVisible()
})

test('a new file with the same name replaces the preview', async ({ page, open, app }) => {
  await open('/parts/details?selected=AMS1117-3.3')
  await kicad(page).scrollIntoViewIfNeeded()
  await expect(page.getByRole('img', { name: 'Symbol of AMS1117-3.3' })).toContainText('Demo')
  const { readFile } = await import('node:fs/promises')
  const symbol = (await readFile(`${app.folder}/samples/demo.kicad_sym`, 'utf-8')).replace('"Value" "Demo"', '"Value" "Newer"')
  const input = details(page).locator('input[type=file]').first()
  await input.setInputFiles({ name: 'demo.kicad_sym', mimeType: 'text/plain', buffer: Buffer.from(symbol) })
  await expect(page.getByRole('img', { name: 'Symbol of AMS1117-3.3' })).toContainText('Newer')
})

test('previews work on a phone, where swiping still scrolls the details', async ({ page, open }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await open(CHIP)
  await kicad(page).scrollIntoViewIfNeeded()
  await kicad(page).getByRole('button', { name: '3D model', exact: true }).click()
  const model = page.getByRole('img', { name: '3D model of STM32F103C8T6' })
  await expect(model).toBeVisible({ timeout: 20_000 })
  await expect(model).toHaveCSS('touch-action', 'pan-y')
  const box = (await kicad(page).boundingBox())!
  expect(box.x).toBeGreaterThanOrEqual(0)
  expect(box.x + box.width).toBeLessThanOrEqual(390)
  await kicad(page).getByRole('button', { name: 'Enlarge the preview' }).click()
  await expect(page.getByRole('dialog', { name: 'STM32F103C8T6' }).getByRole('img')).toHaveCSS('touch-action', 'none')
})

test('the board under a 3D model can be hidden', async ({ page, open }) => {
  await open(CHIP)
  await kicad(page).scrollIntoViewIfNeeded()
  await kicad(page).getByRole('button', { name: '3D model', exact: true }).click()
  await kicad(page).getByRole('button', { name: 'Enlarge the preview' }).click()
  const picture = page.getByRole('dialog').getByRole('img', { name: '3D model of STM32F103C8T6' })
  await expect(picture).toBeVisible({ timeout: 20_000 })
  await page.getByRole('button', { name: 'Top', exact: true }).click()
  await page.mouse.move(0, 0)
  const before = await picture.screenshot()
  await page.getByRole('button', { name: 'Board', exact: true }).click()
  await page.mouse.move(0, 0)
  expect((await picture.screenshot()).equals(before)).toBe(false)
})

test('the 3D model can be moved on its board, and put back', async ({ page, open }) => {
  await open(CHIP)
  await kicad(page).scrollIntoViewIfNeeded()
  await kicad(page).getByRole('button', { name: '3D model', exact: true }).click()
  await kicad(page).getByRole('link', { name: 'Adjust position' }).click()
  const picture = page.getByRole('img', { name: '3D model of STM32F103C8T6' })
  await expect(picture).toBeVisible({ timeout: 20_000 })
  await page.getByRole('button', { name: 'Increase Rotation Z' }).click()
  const x = page.getByRole('textbox', { name: 'Position X' })
  await x.fill('oops')
  await expect(page.getByRole('button', { name: 'Save' })).toBeDisabled()
  await x.fill('-1,5')
  await page.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByText('The placement of the 3D model was saved.')).toBeVisible()
  await expect(page).toHaveURL(/details\?selected=STM32F103C8T6/)

  await open('/parts/model?id=STM32F103C8T6')
  await expect(x).toHaveValue('-1.5')
  await expect(page.getByRole('textbox', { name: 'Rotation Z' })).toHaveValue('90')
  await page.getByRole('button', { name: 'Use the supplier’s placement' }).click()
  await expect(page).toHaveURL(/details\?selected=STM32F103C8T6/)
  await open('/parts/model?id=STM32F103C8T6')
  await expect(x).toHaveValue('0')
})

test('the page to adjust a 3D model says when files are missing', async ({ page, open }) => {
  await open('/parts/model?id=AMS1117-3.3')
  await expect(page.getByRole('alert')).toContainText('needs a footprint and a 3D model')
})
