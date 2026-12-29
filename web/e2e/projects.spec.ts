import { expect, test } from './fixtures'

// The smallest photo there is: one dot.
const PHOTO = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==',
  'base64',
)

test('a project is made, filled, built and undone', async ({ page, open }) => {
  await open('/projects')
  await page.getByRole('button', { name: 'New project' }).click()
  await page.getByLabel('Name').fill('Night light')
  await page.getByRole('button', { name: 'Create project' }).click()
  await expect(page.getByRole('heading', { name: 'Night light' })).toBeVisible()

  // From the inventory, with a search that understands values.
  await page.getByLabel('Per unit').fill('2')
  await page.getByLabel('Find a part to add').fill('4k7 0603')
  await page.getByRole('button', { name: 'Add RC0603FR-074K7L to the project' }).click()
  const parts = page.getByRole('list', { name: 'Parts of the project' })
  await expect(parts.getByLabel('Quantity of RC0603FR-074K7L per unit')).toHaveValue('2')
  // One that is not owned.
  await page.getByLabel('Find a part to add').fill('MOTION-SENSOR')
  await page.getByRole('button', { name: 'Add MOTION-SENSOR as a part you do not own' }).click()
  await expect(parts.getByRole('listitem').filter({ hasText: 'MOTION-SENSOR' })).toContainText('Not in your inventory')
  // From a list.
  await page.getByRole('button', { name: 'Paste a list' }).click()
  await page.getByRole('textbox', { name: 'Parts list' }).fill('3x bzt52c5v1\n10k 0603\nLEFT-OUT')
  await page.getByRole('button', { name: 'Read the list' }).click()
  const found = page.getByRole('list', { name: 'Parts found in the list' })
  await expect(found.getByLabel('Part for 10k 0603')).toHaveValue('RC0603FR-0710KL')
  await expect(found.getByText('so check it')).toHaveCount(1)
  await found.getByLabel('Add LEFT-OUT').uncheck()
  await page.getByRole('button', { name: 'Add 2 parts' }).click()
  await expect(parts.getByRole('listitem')).toHaveCount(4)

  const status = page.getByRole('region', { name: 'Can I build it?' }).getByRole('status')
  await expect(status).toHaveText('1 part short')
  await parts.getByRole('button', { name: 'Remove MOTION-SENSOR from the project' }).click()
  await expect(status).toHaveText('You have all the parts')
  await parts.getByLabel('Note for BZT52C5V1').fill('D1')
  await parts.getByLabel('Note for BZT52C5V1').press('Enter')
  await page.getByLabel('Units to build').fill('5')
  await page.getByLabel('Units to build').press('Enter')
  const diode = parts.getByRole('listitem').filter({ hasText: 'BZT52C5V1' })
  await expect(diode).toContainText('15 needed')
  const before = Number(/([\d,]+) in stock/.exec(await diode.innerText())![1])

  await page.getByRole('link', { name: 'Build 5 units' }).click()
  await expect(page.getByRole('heading', { name: 'Build 5 units of Night light' })).toBeVisible()
  await expect(page.getByRole('listitem').filter({ hasText: 'BZT52C5V1' })).toContainText('D1')
  await page.getByLabel('BZT52C5V1 is picked').check()
  await expect(page.getByText('1 of 3 parts ticked off')).toBeVisible()
  await expect(page.getByLabel('How many of BZT52C5V1 you take')).toHaveValue('15')
  await page.getByLabel('How many of BZT52C5V1 you take').fill('16')
  await page.getByRole('button', { name: 'Take the parts from the stock' }).click()
  await expect(diode).toContainText(`${before - 16} in stock`)
  const builds = page.getByRole('region', { name: 'Builds' })
  await expect(builds).toContainText('3 parts used')
  await builds.getByRole('button', { name: 'Undo the build of 5 units' }).click()
  await expect(diode).toContainText(`${before} in stock`)
  await expect(builds).toContainText('undone later')
})

test('a project puts what is missing on the refill list', async ({ page, open }) => {
  await open('/projects')
  await page.getByRole('main').getByRole('link', { name: 'CAN bus logger' }).click()
  await page.getByLabel('Units to build').fill('4')
  await page.getByLabel('Units to build').press('Enter')
  const status = page.getByRole('region', { name: 'Can I build it?' }).getByRole('status')
  await expect(status).toHaveText('3 parts short')
  // Another test may have put some of them on order, which leaves those out.
  await page.getByRole('button', { name: 'Add what is missing to the refill list' }).click()
  await expect(page.getByText(/The refill list now has \d parts? for this project/)).toBeVisible()
  await open('/refill')
  await expect(page.getByLabel('Quantity of SD card socket')).toHaveValue('4')
  await page.getByRole('button', { name: 'Remove SD card socket from the list' }).click()
  await expect(page.getByLabel('Quantity of SD card socket')).toHaveCount(0)
})

test('a substitute takes the place of a part, and undo brings the part back', async ({ page, open, app }) => {
  const send = async (path: string, data: object) =>
    (await page.request.post(`${app.url}/api/${path}`, { headers: { 'X-Inventory': '1' }, data })).json()
  await open('/projects')
  const resistor = { component_type: 'Resistors', resistance_ohm: '33k', tolerance_percent: '1', power_w: '0.1', size_code: '0603' }
  await send('parts', { ...resistor, id: 'R33K-FEW', description: 'Few', quantity: 1 })
  await send('parts', { ...resistor, id: 'R33K-MANY', description: 'Many', quantity: 90 })
  const { id } = await send('projects', { name: 'Divider' })
  await send(`projects/${id}/parts`, { parts: [{ component_id: 'R33K-FEW', quantity: 2 }] })
  await open(`/projects/${id}`)
  await page.getByRole('button', { name: 'Use R33K-MANY instead of R33K-FEW' }).click()
  await expect(page.getByLabel('Quantity of R33K-MANY per unit')).toHaveValue('2')
  await expect(page.getByText('You have all the parts')).toBeVisible()
  await page.getByRole('button', { name: 'Undo' }).click()
  await expect(page.getByLabel('Quantity of R33K-FEW per unit')).toHaveValue('2')
})

test('photos, files, notes and links belong to a project', async ({ page, open, app }) => {
  await open('/projects')
  await page.getByRole('button', { name: 'New project' }).click()
  await page.getByLabel('Name').fill('Radio')
  await page.getByRole('button', { name: 'Create project' }).click()
  await page
    .getByLabel('Photos and files to add')
    .setInputFiles([{ name: 'front.png', mimeType: 'image/png', buffer: PHOTO }])
  await page.getByRole('button', { name: 'Enlarge front.png' }).click()
  await expect(page.getByRole('img', { name: 'front.png' })).toBeVisible()
  await page.keyboard.press('Escape')
  await page.getByLabel('Photos and files to add').setInputFiles(`${app.folder}/samples/datasheet.pdf`)
  await expect(page.getByRole('link', { name: /datasheet\.pdf/ })).toBeVisible()

  await page.getByRole('button', { name: 'Edit', exact: true }).click()
  await page.getByRole('textbox', { name: 'Notes' }).fill('Needs an antenna')
  await page.getByRole('button', { name: 'Add a link' }).click()
  await page.getByLabel('Title of link 1').fill('Circuit')
  await page.getByLabel('Address of link 1').fill('https://example.com/radio')
  await page.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByText('Needs an antenna')).toBeVisible()
  await expect(page.getByRole('link', { name: 'Circuit' })).toHaveAttribute('href', 'https://example.com/radio')
  await page.getByLabel('Status').selectOption('Done')
  await expect(page.getByLabel('Status')).toHaveValue('done')

  await page.getByRole('button', { name: 'Delete the project' }).click()
  await page.getByRole('alertdialog').getByRole('button', { name: 'Delete project' }).click()
  await expect(page.getByRole('heading', { name: 'Projects', exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Restore Radio' }).click()
  await expect(page.getByRole('list', { name: 'Projects' }).getByRole('listitem').filter({ hasText: 'Radio' })).toContainText('Done')
})

test('ticked parts go to a project, and a part shows its projects', async ({ page, open }) => {
  await open('/parts?q=1N4007')
  await page.getByRole('checkbox', { name: /Select 1N4007/ }).click()
  await page.getByLabel('What to do with the selected parts').selectOption('Add to a project')
  await page.getByLabel('Project', { exact: true }).selectOption('Desk lamp')
  await page.getByRole('button', { name: 'Apply' }).click()
  await page.getByRole('button', { name: 'Open project' }).click()
  await expect(page.getByLabel('Quantity of 1N4007 per unit')).toHaveValue('1')
  await open('/parts/details?selected=1N4007')
  await page.getByRole('region', { name: 'Projects' }).getByRole('link', { name: 'Desk lamp' }).click()
  await expect(page.getByRole('heading', { name: 'Desk lamp' })).toBeVisible()
})
