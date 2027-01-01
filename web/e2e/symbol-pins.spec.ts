import { expect, test } from './fixtures'

test('the pins of a symbol get functions, which the pin planner then offers', async ({ page, open, expected }) => {
  await open('/projects')
  const send = async (method: string, path: string, data?: object) =>
    (await page.request.fetch(new URL(`/api/${path}`, page.url()).href, { method, data, headers: { 'X-Inventory': '1' } })).json()
  const { id } = await send('POST', 'projects', { name: 'Symbol board' })
  await send('POST', `projects/${id}/parts`, { parts: [{ component_id: 'STM32F103C8T6', quantity: 1 }] })

  // From a pin of the planner that the symbol says nothing about, and back.
  await open(`/projects/${id}/pins`)
  const all = page.getByRole('region', { name: 'All pins' })
  await all.getByRole('button', { name: 'PC13' }).click()
  await expect(page.getByRole('region', { name: 'PC13' })).toContainText('does not say what else this pin can be')
  await page.getByRole('link', { name: 'Edit the symbol’s pins' }).click()
  const form = page.getByRole('region', { name: 'PC13 (pin 2)' })
  await form.getByLabel('Functions to add').fill('RTC_OUT, TAMPER')
  await form.getByLabel('Functions to add').press('Enter')
  await expect(form.getByRole('list', { name: 'Functions' }).getByRole('listitem')).toHaveText(['RTC_OUT', 'TAMPER'])
  await expect(form.getByLabel('Functions to add')).toHaveValue('')
  const symbol = page.getByRole('img', { name: /^Symbol of STM32F103C8T6/ })
  await expect(symbol.locator('[data-pin="2"] text')).toHaveText('RTC_OUT +1')
  await expect(form).toContainText('The file has no functions.')
  await form.getByRole('button', { name: 'Remove TAMPER' }).click()
  await expect(symbol.locator('[data-pin="2"] text')).toHaveText('RTC_OUT')
  await page.getByRole('link', { name: 'Back to the pins of the project' }).click()
  await all.getByRole('button', { name: 'PC13' }).click()
  await page.getByRole('region', { name: 'PC13' }).getByRole('button', { name: 'RTC_OUT' }).click()
  await expect(all).toContainText('1 of 48 planned')

  // A name changes the drawing, also in the preview of the part. The next pin is one click away.
  await open('/parts/details?selected=STM32F103C8T6')
  const preview = page.getByRole('img', { name: 'Symbol of STM32F103C8T6' })
  await expect(preview).toContainText('PC14')
  await page.getByRole('link', { name: 'Edit pins' }).click()
  await symbol.locator('[data-pin="2"]').click()
  await form.getByRole('button', { name: 'Next pin' }).click()
  const next = page.getByRole('region', { name: '(pin 3)' })
  await next.getByLabel('Name').fill('OSC32_IN')
  await next.getByLabel('Name').press('Enter')
  await expect(symbol).toContainText('OSC32_IN')
  await next.getByLabel('Electrical type').selectOption({ label: 'Input' })
  await expect(next).toContainText('The file has the name PC14 and the type Input and output.')
  await page.getByRole('link', { name: 'STM32F103C8T6', exact: true }).click()
  await expect(preview).toContainText('OSC32_IN')
  await page.getByRole('link', { name: 'Edit pins' }).click()

  // One pin, and then all, are as in the file again.
  await page.getByRole('region', { name: 'All pins' }).getByRole('button', { name: 'OSC32_IN' }).click()
  await next.getByRole('button', { name: 'Undo changes' }).click()
  await expect(symbol).toContainText('PC14')
  await page.getByRole('button', { name: 'Undo all changes' }).click()
  const dialog = page.getByRole('alertdialog')
  await dialog.getByRole('button', { name: 'Undo all changes' }).click()
  await expect(dialog).toBeHidden()
  await expect(symbol.locator('[data-pin="2"] text')).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Undo all changes' })).toHaveCount(0)

  // Without a symbol it says where to get one.
  expected.errors.push(/404/)
  await open('/parts/pins?id=USB4105-GF-A')
  await expect(page.getByRole('main')).toContainText('has no KiCad symbol yet')
})
