import { expect, test } from './fixtures'

test('a printed label of a part opens the part when it is scanned', async ({ page, open }) => {
  await open('/parts?q=SS14')
  await page.getByLabel('Select SS14').first().check()
  await page.getByLabel('What to do with the selected parts').selectOption('Print labels')
  await page.getByRole('button', { name: 'Apply' }).click()
  await expect(page.getByRole('heading', { name: 'Labels for parts' })).toBeVisible()
  const label = page.getByLabel('Label of SS14')
  await expect(label.getByRole('img', { name: 'Code of SS14' })).toBeVisible()
  await page.getByLabel('Label size').selectOption('63.5 × 38.1 mm, 21 on an A4 sheet')
  const photo = await label.screenshot()

  await open('/parts')
  await page.getByLabel('Photo of a label').setInputFiles({ name: 'label.png', mimeType: 'image/png', buffer: photo })
  await expect(page).toHaveURL(/selected=SS14/)
})

test('storage locations get labels too', async ({ page, open }) => {
  await open('/locations')
  await page.getByRole('link', { name: 'Print labels' }).click()
  await expect(page.getByRole('heading', { name: 'Labels for storage locations' })).toBeVisible()
  const label = page.getByLabel('Label of Drawer A0')
  await expect(label).toContainText('1 part')
  // Larger, so that the code is as easy to read on every system.
  await page.getByLabel('Label size').selectOption('63.5 × 38.1 mm, 21 on an A4 sheet')
  await expect(label.getByRole('img', { name: 'Code of Drawer A0' })).toBeVisible()
  const photo = await label.screenshot()
  await open('/parts')
  await page.getByLabel('Photo of a label').setInputFiles({ name: 'label.png', mimeType: 'image/png', buffer: photo })
  await expect(page).toHaveURL(/place=Drawer\+A0/)
})

test('only the labels are printed, at their real size, a sheet to a page', async ({ page, open }) => {
  await open('/labels')
  await page.getByLabel('Label size').selectOption('38 × 21 mm, 65 on an A4 sheet')
  await expect(page.getByLabel('Label of SS14').getByRole('img')).toBeVisible()
  await page.emulateMedia({ media: 'print' })
  await expect(page.getByRole('heading', { name: 'Labels for parts' })).toBeHidden()
  const printed = page.locator('.print-copy .label-sheet').first()
  await expect(printed).toBeVisible()
  const [first, second] = await printed.locator(':scope > div').evaluateAll((labels) =>
    labels.slice(0, 2).map((label) => label.getBoundingClientRect().left),
  )
  // 40.6 mm from one label to the next, as on the sheet. A millimeter is 96 / 25.4 pixels.
  expect((second - first) / (96 / 25.4)).toBeCloseTo(40.6, 0)
})

test('the text of a label fits on it, in each size', async ({ page, open }) => {
  await open('/labels')
  for (const size of ['38 × 21 mm, 65 on an A4 sheet', '63.5 × 38.1 mm, 21 on an A4 sheet', '62 × 29 mm, on a roll']) {
    await page.getByLabel('Label size').selectOption(size)
    await expect(page.getByLabel('Label of SS14')).toBeVisible()
    const cut = await page.getByLabel(/^Label of /).evaluateAll((labels) =>
      labels
        .filter((label) => {
          const text = label.lastElementChild!
          // A browser rounds the height of its lines, so a pixel more is not cut.
          return text.scrollHeight > text.clientHeight + 1 || text.scrollHeight > label.clientHeight
        })
        .map((label) => label.getAttribute('aria-label')),
    )
    expect(cut, size).toEqual([])
  }
})
