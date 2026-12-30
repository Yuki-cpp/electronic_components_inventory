import { expect, test } from './fixtures'

test('a part gets a star, a tag and a review mark, and the list finds it by them', async ({ page, open }) => {
  await open('/parts')
  await page.request.post(new URL('/api/parts', page.url()).href, {
    data: { id: 'MARK-1', component_type: 'Others', description: 'Part to mark', quantity: 2 },
    headers: { 'X-Inventory': '1' },
  })
  await open('/parts?selected=MARK-1')
  await page.getByRole('button', { name: 'Add to favorites' }).click()
  await expect(page.getByRole('img', { name: 'Favorite' }).first()).toBeVisible()
  await open('/parts/details?selected=MARK-1')
  await expect(page.getByRole('button', { name: 'Favorite. Remove from favorites' })).toHaveAttribute('aria-pressed', 'true')
  await page.getByLabel('New tag').fill('robot arm')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('region', { name: 'Tags and review' }).getByRole('link', { name: 'robot arm' })).toBeVisible()
  await page.getByRole('button', { name: 'Mark that its details need a review' }).click()
  await expect(page.getByRole('button', { name: 'Needs a review. Mark as checked' })).toBeVisible()

  await open('/parts')
  await page.getByLabel('Marks and tags').selectOption('Tag: robot arm (1)')
  await expect(page.getByRole('button', { name: 'MARK-1', exact: true })).toBeVisible()
  await expect(page.getByRole('img', { name: 'Favorite' }).first()).toBeVisible()
  await page.getByLabel('Marks and tags').selectOption('Need a review')
  await expect(page).toHaveURL(/review=yes/)
  await expect(page.getByRole('button', { name: 'MARK-1', exact: true })).toBeVisible()
  await open('/parts/details?selected=MARK-1')
  await page.getByRole('region', { name: 'Tags and review' }).getByRole('button', { name: 'Remove the tag robot arm' }).click()
  await expect(page.getByRole('region', { name: 'Tags and review' }).getByRole('link', { name: 'robot arm' })).toBeHidden()
})

test('a part gets photos and files, and its first photo shows in the panel', async ({ page, open }) => {
  await open('/parts')
  await page.request.post(new URL('/api/parts', page.url()).href, {
    data: { id: 'PHOTO-1', component_type: 'Others', description: 'Part with a photo', quantity: 1 },
    headers: { 'X-Inventory': '1' },
  })
  await open('/parts/details?selected=PHOTO-1&tab=files')
  // A tiny PNG.
  const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==', 'base64')
  await page.getByLabel('Photos and files to add').setInputFiles([
    { name: 'bag.png', mimeType: 'image/png', buffer: png },
    { name: 'note.txt', mimeType: 'text/plain', buffer: Buffer.from('Use 10 µF.') },
  ])
  await expect(page.getByRole('button', { name: 'Enlarge bag.png' })).toBeVisible()
  await expect(page.getByRole('link', { name: /note\.txt/ })).toBeVisible()
  await open('/parts?selected=PHOTO-1')
  await expect(page.getByRole('img', { name: 'Photo of PHOTO-1' })).toBeVisible()
})
