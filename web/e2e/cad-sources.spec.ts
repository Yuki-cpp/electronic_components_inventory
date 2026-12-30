import type { Page } from '@playwright/test'

import { expect, signIn, startApp, test } from './fixtures'

const PART = 'ATMEGA328P-AU'
const details = (page: Page) => page.getByRole('main')
const kicad = (page: Page) => details(page).getByRole('region', { name: 'KiCad files' })

test('files are fetched from several sources, and one is chosen as a whole', async ({ page, open, app }) => {
  await open(`/parts/details?selected=${PART}&tab=files`)
  await kicad(page).scrollIntoViewIfNeeded()
  await kicad(page).getByRole('button', { name: 'Fetch from PartReel and EasyEDA' }).click()
  await expect(kicad(page).getByText('PartReel: added PartReel: CERN, PartReel: Antmicro.')).toBeVisible({ timeout: 20_000 })
  await expect(kicad(page).getByText('EasyEDA: added EasyEDA.')).toBeVisible()
  const sources = kicad(page).getByRole('combobox', { name: 'Use the files from' })
  await expect(sources).toHaveValue('PartReel: CERN')
  const symbol = page.getByRole('img', { name: `Symbol of ${PART}` })
  const tab = (name: string) => details(page).getByRole('link', { name }).click()
  await tab('Overview')
  await expect(symbol).toContainText('IO48')
  await tab('Files and history')

  // The other source has a smaller chip, so the picture shows that it changed.
  await sources.selectOption('EasyEDA')
  await expect(kicad(page).getByText('LCSC C1234')).toBeVisible()
  await expect(page).toHaveURL(new RegExp(`selected=${PART}&tab=files`))
  await expect(kicad(page).getByRole('list', { name: 'Files from EasyEDA' })).toContainText(`${PART}.step`)
  await tab('Overview')
  await expect(symbol).toContainText('IO32')
  await expect(symbol).not.toContainText('IO48')
  await details(page).getByRole('button', { name: '3D model', exact: true }).click()
  await expect(page.getByRole('img', { name: `3D model of ${PART}` })).toBeVisible({ timeout: 20_000 })
  await tab('Files and history')

  // The user's own files stand beside them.
  await kicad(page).getByRole('combobox', { name: 'Where your files are from' }).fill('A friend')
  await details(page).locator('input[type=file]').first().setInputFiles(`${app.folder}/samples/demo.kicad_sym`)
  await expect(sources).toHaveValue('A friend')
  await tab('Overview')
  await expect(symbol).toContainText('Demo')
  await tab('Files and history')
  await expect(sources.getByRole('option')).toHaveCount(4)

  await kicad(page).getByRole('button', { name: 'Remove the files from A friend' }).click()
  await page.getByRole('alertdialog').getByRole('button', { name: 'Remove files' }).click()
  await expect(sources.getByRole('option')).toHaveCount(3)
  await expect(sources).not.toHaveValue('A friend')
})

test('choosing a source with the arrow keys does not leave the part', async ({ page, open }) => {
  await open('/parts/details?selected=STM32F103C8T6&tab=files')
  await kicad(page).scrollIntoViewIfNeeded()
  await kicad(page).getByRole('combobox', { name: 'Use the files from' }).focus()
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
