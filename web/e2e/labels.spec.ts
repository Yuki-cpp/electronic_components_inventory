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
  await expect(page).toHaveURL(/location=Drawer\+A0/)
})
