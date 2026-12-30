import { expect, test } from './fixtures'

test('parts go to a file and come back, with a choice where they differ', async ({ page, open }) => {
  const { readFile } = await import('node:fs/promises')
  const post = async (path: string, data: object, method = 'POST') =>
    (await page.request.fetch(new URL(`/api/${path}`, page.url()).href, { method, data, headers: { 'X-Inventory': '1' } })).json()
  await open('/parts')
  await post('parts', { id: 'SWAP-1', component_type: 'Others', description: 'Part to swap', quantity: 7, location: 'Box 1' })
  await open('/parts?q=SWAP-1')
  await page.getByLabel('Select SWAP-1').first().check()
  await page.getByLabel('What to do with the selected parts').selectOption('Save to a file')
  await page.getByRole('button', { name: 'Apply' }).click()
  const dialog = page.getByRole('dialog')
  await expect(dialog).toContainText('Saves 1 selected part')
  const download = page.waitForEvent('download')
  await dialog.getByRole('button', { name: 'Save the file' }).click()
  const file = await download
  expect(file.suggestedFilename()).toMatch(/^parts-\d{4}-\d\d-\d\d\.json$/)
  const content = await readFile(await file.path(), 'utf-8')
  expect(JSON.parse(content).parts).toHaveLength(1)

  // Changed here meanwhile.
  await post('part?id=SWAP-1', { id: 'SWAP-1', component_type: 'Others', description: 'Changed here', quantity: '2', location: 'Box 1' }, 'PUT')
  await page.getByRole('link', { name: 'Parts from a file' }).click()
  await page.getByLabel('File of parts').setInputFiles({ name: 'parts.json', mimeType: 'application/json', buffer: Buffer.from(content) })
  const row = page.getByRole('listitem', { name: 'SWAP-1' })
  await expect(row).toContainText('Different')
  await expect(row.getByRole('row', { name: 'Description Changed here Part to swap' })).toBeVisible()
  await expect(page.getByRole('status').filter({ hasText: 'Choose what happens' })).toContainText('1 part that differ')
  await expect(page.getByRole('button', { name: 'Add the parts' })).toBeDisabled()
  await row.getByLabel('What happens to SWAP-1').selectOption('Take the file’s')
  await row.getByLabel('Stock of SWAP-1').selectOption('Add them together: 2 + 7 = 9')
  await page.getByRole('button', { name: 'Add the parts' }).click()
  await expect(page.getByText('1 part updated.').first()).toBeVisible()
  const part = await (await page.request.get(new URL('/api/part?id=SWAP-1', page.url()).href)).json()
  expect([part.part.description, part.part.quantity]).toEqual(['Part to swap', 9])
})

test('a file that is not one of parts says so', async ({ page, open, expected }) => {
  expected.errors.push(/400/)
  await open('/parts/from-file')
  await page.getByLabel('File of parts').setInputFiles({ name: 'other.json', mimeType: 'application/json', buffer: Buffer.from('{"a": 1}') })
  await expect(page.getByRole('alert')).toContainText('This is not a file of parts from the app')
})
