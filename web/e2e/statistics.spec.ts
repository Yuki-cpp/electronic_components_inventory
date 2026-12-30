import { expect, test } from './fixtures'

test('the statistics count the parts and list the latest changes, which can be undone', async ({ page, open }) => {
  await open('/parts')
  await page.request.post(new URL('/api/parts', page.url()).href, {
    data: { id: 'STAT-1', component_type: 'Others', description: 'Counted part', quantity: 5 },
    headers: { 'X-Inventory': '1' },
  })
  await page.request.post(new URL('/api/part/stock?id=STAT-1', page.url()).href, { data: { delta: '3', note: 'Found a bag' }, headers: { 'X-Inventory': '1' } })
  await page.getByRole('link', { name: 'Statistics' }).click()
  await expect(page.getByRole('heading', { name: 'Statistics', level: 1 })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Parts by type' })).toContainText('Others')
  const row = page.getByRole('row').filter({ hasText: 'Found a bag' })
  await expect(row).toContainText('+3')
  await row.getByRole('button', { name: 'Undo the change of STAT-1' }).click()
  await expect(page.getByRole('row').filter({ hasText: 'Undone: Found a bag' })).toContainText('−3')
  await page.getByLabel('Kind of change').selectOption('Undone')
  await expect(page.getByRole('row').filter({ hasText: 'STAT-1' })).toHaveCount(1)
})
