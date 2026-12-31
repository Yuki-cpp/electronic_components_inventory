import type { Page } from '@playwright/test'

import { expect, test } from './fixtures'

// High enough for the whole page. If it scrolled between two steps, a place on the screen would no longer be the same.
test.use({ viewport: { width: 1366, height: 1100 } })

const board = (page: Page) => page.getByRole('group', { name: 'Board and tray' })
const result = (page: Page) => page.getByRole('region', { name: 'Does it fit?' }).getByRole('status')
const row = (page: Page, name: string) => page.getByRole('region', { name: 'Parts' }).getByRole('listitem').filter({ hasText: name })

/** Where the chosen piece is on the screen. */
async function placeOf(page: Page) {
  const picture = board(page).getByRole('img', { name: 'The board' })
  await expect(picture).toHaveAttribute('data-selected-at', /\d/)
  // Another test may have given the part a 3D model, whose size counts once it is there.
  await expect(page.getByText('Loading 3D models')).toBeHidden({ timeout: 20_000 })
  // The picture is drawn a moment after a change, and a slow computer takes longer.
  let at = ''
  await expect(async () => {
    const before = at
    at = (await picture.getAttribute('data-selected-at'))!
    expect(at).toBe(before)
  }).toPass({ intervals: [250] })
  const [x, y] = at.split(',').map(Number)
  const box = (await picture.boundingBox())!
  return { x: box.x + x, y: box.y + y }
}

async function drag(page: Page, from: { x: number; y: number }, to: { x: number; y: number }) {
  await page.mouse.move(from.x, from.y)
  await page.mouse.down()
  await page.mouse.move((from.x + to.x) / 2, (from.y + to.y) / 2, { steps: 4 })
  await page.mouse.move(to.x, to.y, { steps: 4 })
  await page.mouse.up()
}

async function makeProject(page: Page, url: string, name: string, parts: object[]) {
  const send = async (path: string, data: object) =>
    (await page.request.post(`${url}/api/${path}`, { headers: { 'X-Inventory': '1' }, data })).json()
  const { id } = await send('projects', { name })
  await send(`projects/${id}/parts`, { parts })
  return id as number
}

test('the parts of a project are arranged on a board, and stay there', async ({ page, open, app }) => {
  await open('/projects')
  const id = await makeProject(page, app.url, 'Tight logger', [
    { component_id: 'STM32F103C8T6', quantity: 1 },
    { component_id: 'RC0603FR-071KL', quantity: 20 },
    { component_id: 'SS14', quantity: 2 },
    { part_number: 'SD card socket', quantity: 1 },
  ])
  await open(`/projects/${id}`)
  await page.getByRole('navigation', { name: 'Project' }).getByRole('link', { name: '3D tray' }).click()
  await expect(page.getByRole('heading', { name: '3D tray of Tight logger' })).toBeVisible()
  await expect(row(page, 'STM32F103C8T6')).toContainText('Room of its footprint')
  await expect(row(page, 'RC0603FR-071KL')).toContainText('1.6 × 0.8 × 0.5 mm · Typical size of 0603')
  await expect(row(page, 'SD card socket')).toContainText('Size not known')
  await page.getByLabel('Width of SD card socket in mm').fill('14,5')
  await page.getByLabel('Width of SD card socket in mm').press('Enter')
  await expect(row(page, 'SD card socket')).toContainText('14.5 × 10 × 3 mm · Size you entered')

  await expect(result(page)).toHaveText('0 of 24 parts on the board')
  const saved = page.waitForResponse((reply) => reply.request().method() === 'PUT' && /"pieces":{"/.test(reply.request().postData() ?? ''))
  await page.getByRole('button', { name: 'Arrange on the board' }).click()
  await expect(result(page)).toHaveText('All parts fit on the board')
  await expect(page.getByText('Loading 3D models')).toBeHidden({ timeout: 30_000 })
  await saved
  await page.reload()
  await expect(result(page)).toHaveText('All parts fit on the board')

  // On a board that is too small, some no longer have a place.
  await page.getByRole('button', { name: 'Empty the board' }).click()
  await expect(result(page)).toHaveText('0 of 24 parts on the board')
  await page.getByRole('button', { name: 'Undo' }).click()
  await expect(result(page)).toHaveText('All parts fit on the board')
  await page.getByLabel('Width of the board in mm').fill('15')
  await page.getByLabel('Width of the board in mm').press('Enter')
  await page.getByRole('button', { name: 'Empty the board' }).click()
  await page.getByRole('button', { name: 'Arrange on the board' }).click()
  await expect(page.getByText(/There is no room for \d+ more parts?/)).toBeVisible()
  await page.getByLabel('Usual board sizes').selectOption('Credit card')
  await page.getByRole('button', { name: 'Arrange on the board' }).click()
  await expect(result(page)).toHaveText('All parts fit on the board')
  await expect(page.getByLabel('Width of the board in mm')).toHaveValue('85.6')
})

test('a part is dragged onto the board and back, and moved with the keyboard', async ({ page, open, app }) => {
  await open('/projects')
  const id = await makeProject(page, app.url, 'Two chips', [
    { component_id: 'ATMEGA328P-AU', quantity: 1 },
    { component_id: 'AMS1117-3.3', quantity: 1 },
  ])
  await open(`/projects/${id}/tray`)
  await page.getByRole('button', { name: 'Top' }).click()
  const chosen = page.getByRole('region', { name: 'Chosen part' })
  // One is put into the corner by the app, the other dragged on top of it.
  await page.getByRole('button', { name: 'Put ATMEGA328P-AU on the board' }).click()
  await expect(result(page)).toHaveText('1 of 2 parts on the board')
  const corner = await placeOf(page)
  const picture = board(page).getByRole('img', { name: 'The board' })
  const old = (await picture.getAttribute('data-selected-at'))!
  await page.getByRole('button', { name: 'Show AMS1117-3.3 in the picture' }).click()
  // On a busy computer, the picture is drawn late.
  await expect(picture).not.toHaveAttribute('data-selected-at', old)
  await expect(chosen).toContainText('Typical size of SOT-223')
  const slot = await placeOf(page)
  await drag(page, slot, corner)
  await expect(result(page)).toHaveText('2 parts overlap')
  await expect(chosen).toContainText('It overlaps another part')

  // With the keys, away from the other one.
  for (let step = 0; step < 3; step += 1) await page.keyboard.press('Shift+ArrowRight')
  await expect(result(page)).toHaveText('All parts fit on the board')
  const before = await placeOf(page)
  await page.keyboard.press('ArrowDown')
  expect((await placeOf(page)).y).toBeGreaterThan(before.y)
  await chosen.getByRole('button', { name: 'Turn' }).click()
  await expect(result(page)).toHaveText('All parts fit on the board')

  // Let go anywhere beside the board, it goes back to where it was in the tray.
  await drag(page, await placeOf(page), { x: slot.x + 30, y: slot.y })
  await expect(result(page)).toHaveText('1 of 2 parts on the board')
  const back = await placeOf(page)
  expect(Math.hypot(back.x - slot.x, back.y - slot.y)).toBeLessThan(3)
  await expect(chosen.getByRole('button', { name: 'Put on the board' })).toBeVisible()
})

test('a part that is dropped before the page has followed the pointer still lands there', async ({ page, open, app }) => {
  await open('/projects')
  const id = await makeProject(page, app.url, 'In a hurry', [{ component_id: 'ATMEGA328P-AU', quantity: 1 }])
  await open(`/projects/${id}/tray`)
  await page.getByRole('button', { name: 'Put ATMEGA328P-AU on the board' }).click()
  const corner = await placeOf(page)
  await page.getByRole('region', { name: 'Chosen part' }).getByRole('button', { name: 'Back to the tray' }).click()
  await expect(result(page)).toHaveText('0 of 1 part on the board')
  const slot = await placeOf(page)
  await page.mouse.move(slot.x, slot.y)
  await page.mouse.down()
  await board(page)
    .getByRole('img', { name: 'The board' })
    .evaluate((canvas, { x, y }) => {
      const options = { pointerId: 1, pointerType: 'mouse', isPrimary: true, clientX: x, clientY: y, bubbles: true }
      canvas.dispatchEvent(new PointerEvent('pointermove', { ...options, buttons: 1 }))
      canvas.dispatchEvent(new PointerEvent('pointerup', options))
    }, corner)
  await page.mouse.up()
  await expect(result(page)).toHaveText('All parts fit on the board')
})

test('a project without parts says what to do', async ({ page, open, app }) => {
  await open('/projects')
  const { id } = await (
    await page.request.post(`${app.url}/api/projects`, { headers: { 'X-Inventory': '1' }, data: { name: 'Nothing yet' } })
  ).json()
  await open(`/projects/${id}/tray`)
  await expect(page.getByText('No parts yet')).toBeVisible()
})
