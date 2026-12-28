import type { Page } from '@playwright/test'

import { expect, signIn, startApp, test } from './fixtures'

const PART = 'ATMEGA328P-AU'
const details = (page: Page) => page.getByRole('complementary', { name: 'Part details' }).or(page.getByRole('dialog', { name: 'Part details' }))
const kicad = (page: Page) => details(page).getByRole('region', { name: 'KiCad files' })

test('files are fetched from several sources, and one is chosen as a whole', async ({ page, open, app }) => {
  await open(`/parts?selected=${PART}`)
  await kicad(page).scrollIntoViewIfNeeded()
  await kicad(page).getByRole('button', { name: 'Fetch from PartReel and EasyEDA' }).click()
  await expect(kicad(page).getByText('PartReel: added PartReel: CERN, PartReel: Antmicro.')).toBeVisible({ timeout: 20_000 })
  await expect(kicad(page).getByText('EasyEDA: added EasyEDA.')).toBeVisible()
  const sources = kicad(page).getByRole('radiogroup', { name: 'Use the files from' })
  await expect(sources.getByRole('radio', { name: 'PartReel: CERN' })).toBeChecked()
  const symbol = page.getByRole('img', { name: `Symbol of ${PART}` })
  await expect(symbol).toContainText('IO48')

  // The other source has a smaller chip, so the picture shows that it changed.
  await sources.getByRole('radio', { name: 'EasyEDA' }).click()
  await expect(sources.getByRole('radio', { name: 'EasyEDA' })).toBeChecked()
  await expect(symbol).toContainText('IO32')
  await expect(symbol).not.toContainText('IO48')
  await expect(page).toHaveURL(new RegExp(`selected=${PART}`))
  await expect(kicad(page).getByRole('list', { name: 'Files from EasyEDA' })).toContainText(`${PART}.step`)
  await kicad(page).getByRole('button', { name: '3D model', exact: true }).click()
  await expect(page.getByRole('img', { name: `3D model of ${PART}` })).toBeVisible({ timeout: 20_000 })

  // The user's own files stand beside them.
  await kicad(page).getByRole('combobox', { name: 'Where your files are from' }).fill('A friend')
  await details(page).locator('input[type=file]').first().setInputFiles(`${app.folder}/samples/demo.kicad_sym`)
  await expect(sources.getByRole('radio', { name: 'A friend' })).toBeChecked()
  await expect(symbol).toContainText('Demo')
  await expect(sources.getByRole('radio')).toHaveCount(4)

  await sources.getByRole('button', { name: 'Remove the files from A friend' }).click()
  await page.getByRole('alertdialog').getByRole('button', { name: 'Remove files' }).click()
  await expect(sources.getByRole('radio')).toHaveCount(3)
  await expect(sources.getByRole('radio', { checked: true })).toHaveCount(1)
})

test('choosing a source with the arrow keys does not leave the part', async ({ page, open }) => {
  await open('/parts?selected=STM32F103C8T6')
  await kicad(page).scrollIntoViewIfNeeded()
  await kicad(page).getByRole('radio', { name: 'My files' }).focus()
  await page.keyboard.press('ArrowRight')
  await expect(page).toHaveURL(/selected=STM32F103C8T6/)
})

test('files are fetched for the ticked parts in the background', async ({ page, open }) => {
  await open('/parts?q=ATMEGA328P-AU')
  await page.getByRole('checkbox', { name: /^Select/ }).last().click()
  const bar = page.getByRole('form', { name: 'Change the selected parts' })
  await bar.getByRole('combobox', { name: 'What to do with the selected parts' }).selectOption('Fetch KiCad files')
  await bar.getByRole('button', { name: 'Apply' }).click()
  await expect(page.getByText('KiCad files found for 1 part.')).toBeVisible({ timeout: 20_000 })
})

test('files are fetched for all parts without a footprint', async ({ browser }) => {
  // Has its own app, because other tests add files to some of its parts.
  const [app, stop] = await startApp()
  const page = await browser.newPage()
  await signIn(page, app)
  await page.goto(app.url + '/settings#kicad-files')
  const section = page.getByRole('region', { name: 'KiCad files' })
  await expect(section).toContainText('parts without a footprint')
  const missing = async () => parseInt((await section.innerText()).match(/(\d+) parts? without/)![1])
  const before = await missing()
  await section.getByRole('button', { name: 'Fetch missing KiCad files' }).click()
  const status = page.getByRole('status').filter({ hasText: 'KiCad files found for 1 part,' })
  await expect(status).toContainText('RC0603FR-0710KL: No website has files for exactly this part number.', { timeout: 30_000 })
  await expect.poll(missing).toBe(before - 1)
  await status.getByRole('button', { name: 'Close' }).click()
  await expect(status).toHaveCount(0)
  await page.close()
  await stop()
})
