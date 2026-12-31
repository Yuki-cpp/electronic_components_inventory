import { expect, signIn, startApp, test } from './fixtures'

test('the matrix leads to parts, a supplier search and a new part', async ({ page, open }) => {
  await open('/matrix')
  await page.getByRole('button', { name: '1 kΩ, 0603: 36 in stock' }).click()
  await expect(page.getByRole('dialog').getByRole('link', { name: /RC0603FR-071KL/ })).toBeVisible()
  await page.keyboard.press('Escape')
  await page.getByRole('button', { name: 'Find or add a part: 1 kΩ, 0402' }).click()
  await page.getByRole('link', { name: 'Search DigiKey for matching parts' }).click()
  await expect(page.getByRole('heading', { name: 'Resistors: 1 kΩ · 0402' })).toBeVisible()
  await expect(page.getByRole('link', { name: 'In inventory' }).first()).toBeVisible()
  await page.getByRole('link', { name: 'Back to the stock matrix' }).click()
  await page.getByRole('button', { name: 'Find or add a part: 1 kΩ, 0402' }).click()
  await page.getByRole('link', { name: 'Add a part by hand' }).click()
  await expect(page.getByLabel('Resistance (Ω)')).toHaveValue(/^(1000|1k)$/i)
  await open('/matrix')
  await page.getByRole('radio', { name: 'Zener diodes' }).or(page.getByRole('button', { name: 'Zener diodes' })).click()
  await expect(page.getByRole('button', { name: /5\.1 V.*in stock/ })).toBeVisible()
})

test('a search result goes on the refill list and to a new part', async ({ page, open }) => {
  await open('/supplier-search?supplier=digikey&component_type=Resistors&resistance_ohm=10000&size_code=0603')
  const result = page.getByRole('listitem').filter({ hasText: 'NEW-10K-0603' })
  await result.getByRole('button', { name: 'Add to refill list' }).click()
  await expect(result.getByRole('button', { name: 'On refill list' })).toBeDisabled()
  await result.getByRole('link', { name: 'Add to inventory' }).click()
  await expect(page.getByLabel('Part ID / MPN')).toHaveValue('NEW-10K-0603')
  await open('/refill')
  await page.getByRole('button', { name: 'Remove NEW-10K-0603 from the list' }).click()
  await expect(page.getByText('NEW-10K-0603')).toHaveCount(0)
})

test('the refill list compares prices and buys what is shown', async ({ page, open }) => {
  await open('/refill')
  const item = page.getByRole('list', { name: 'Parts to refill' }).getByRole('listitem').filter({ hasText: 'RC0603FR-071KL' })
  await item.getByLabel('Quantity of RC0603FR-071KL').fill('100')
  await item.getByLabel('Quantity of RC0603FR-071KL').press('Enter')
  await expect(page.getByText('Getting prices from')).toHaveCount(0)
  await page.getByRole('button', { name: 'Everything at Mouser' }).click()
  await expect(item.getByRole('radio', { name: 'Buy RC0603FR-071KL at Mouser' })).toBeChecked()
  await item.getByRole('radio', { name: 'Buy RC0603FR-071KL at DigiKey' }).click()
  await expect(item.getByRole('radio', { name: 'Buy RC0603FR-071KL at DigiKey' })).toBeChecked()
  await page.getByRole('button', { name: 'Create list with 1 part' }).click()
  await expect(page.getByRole('link', { name: 'Open it on DigiKey' })).toBeVisible()
  await page.getByRole('button', { name: /Create cart with \d+ parts?/ }).click()
  await expect(page.getByRole('link', { name: /cart/i })).toBeVisible()
})

test('low stock is added to the refill list', async ({ page, open }) => {
  await open('/refill')
  await page.getByLabel('Parts without a minimum, with').fill('54')
  await page.getByRole('button', { name: 'Add', exact: true }).last().click()
  const button = page.getByRole('button', { name: 'Remove GRM155R71H104KE14D from the list' })
  await button.click()
  await expect(button).toHaveCount(0)
})

test('an order PDF is reviewed and imported', async ({ page, open, app }) => {
  await open('/import')
  await page.getByLabel('DigiKey sales-order PDFs').setInputFiles(`${app.folder}/samples/order.pdf`)
  await page.getByRole('button', { name: 'Read the order' }).click()
  const [first, second] = [1, 2].map((number) => page.getByRole('group', { name: `Order line ${number}`, exact: true }))
  await expect(first).toContainText('CRCW060360R4FKEA')
  await expect(first.getByLabel('Resistance (Ω)')).toHaveValue('60.4')
  await page.getByLabel('Same storage location for all new parts').fill('Bag 5')
  await page.getByRole('button', { name: 'Fill in on every line' }).click()
  await expect(first.getByLabel('Storage location')).toHaveValue('Bag 5')
  // On a slow computer, this message is there before the click below and covers the button.
  await page.getByRole('listitem').filter({ hasText: 'Filled in on 2 lines.' }).getByRole('button', { name: 'Close toast' }).click()
  await expect(page.getByText('Filled in on 2 lines.')).toBeHidden()
  await second.getByLabel('For this line').selectOption('skip')
  await page.getByRole('button', { name: 'Import 1 line' }).click()
  await expect(page.getByRole('heading', { name: /^Parts/ })).toBeVisible()
  await expect(page.getByRole('row').filter({ hasText: 'CRCW060360R4FKEA' })).toContainText('Bag 5')
  // The boxes for the datasheet and for the KiCad files are ticked at first.
  const status = page.getByRole('status').filter({ hasText: 'KiCad files found for 0 parts, 1 not found.' })
  await expect(status).toContainText('CRCW060360R4FKEA', { timeout: 20_000 })
  await status.getByRole('button', { name: 'Close' }).click()
})

test('a Mouser order restocks a part', async ({ page, open }) => {
  await open('/import')
  await page.getByLabel(/order number/).fill('271000001')
  await page.getByRole('button', { name: 'Get from Mouser' }).click()
  const known = page.getByRole('group').filter({ hasText: '999-SS14' })
  await expect(known.getByLabel('For this line')).toHaveValue('update')
  await expect(known.getByLabel('Part to restock')).toHaveValue('SS14')
  await page.getByRole('group').filter({ hasText: '999-NEW' }).getByLabel('For this line').selectOption('skip')
  await page.getByRole('button', { name: 'Import 1 line' }).click()
  await expect(page.getByRole('row').filter({ hasText: 'SS14' }).getByRole('cell', { name: '121', exact: true })).toBeVisible()
})

test('an order that was imported before is skipped', async ({ browser }) => {
  // Has its own app, because other tests import the same order.
  const [app, stop] = await startApp()
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } })
  await signIn(page, app)
  const openOrder = async () => {
    await page.goto(app.url + '/import')
    await page.getByLabel(/order number/).fill('271000001')
    await page.getByRole('button', { name: 'Get from Mouser' }).click()
  }
  await openOrder()
  await page.getByRole('group').filter({ hasText: '999-NEW' }).getByLabel('For this line').selectOption('skip')
  await page.getByRole('button', { name: 'Import 1 line' }).click()
  await expect(page.getByText('Imported 1 Mouser order line.')).toBeVisible()

  await openOrder()
  await expect(page.getByRole('alert')).toContainText('You already imported some of this')
  await expect(page.getByRole('alert')).toContainText('1 line is skipped')
  const known = page.getByRole('group').filter({ hasText: '999-SS14' })
  await expect(known).toContainText('25 already imported on')
  await expect(known.getByLabel('For this line')).toHaveValue('skip')
  // The user can still add it, with the quantity of the order.
  await known.getByLabel('For this line').selectOption('update')
  await expect(known.getByLabel('Part to restock')).toHaveValue('SS14')
  await expect(known.getByLabel('Quantity to add')).toHaveValue('25')
  await known.getByLabel('For this line').selectOption('skip')
  await page.getByRole('button', { name: 'Import 1 line' }).click()
  await expect(page.getByText('Imported 1 Mouser order line.').last()).toBeVisible()

  await openOrder()
  await expect(page.getByRole('alert')).toContainText('You already imported this')
  await expect(page.getByRole('button', { name: 'Import 0 lines' })).toBeDisabled()

  await page.goto(app.url + '/import')
  const orders = page.getByRole('region', { name: 'Imported orders' })
  await orders.getByText('Mouser 271000001').click()
  await orders.getByRole('link', { name: 'SS14' }).click()
  await expect(page).toHaveURL(/selected=SS14/)
  await page.close()
  await stop()
})

test('a review that is gone says so', async ({ page, open, expected }) => {
  expected.errors.push(/410/)
  await open('/import?review=not-there')
  await expect(page.getByRole('alert')).toBeVisible()
  await expect(page.getByRole('link', { name: 'Choose other orders' })).toBeVisible()
})

test('the KiCad library downloads as a zip', async ({ page, open }) => {
  await open('/library')
  await page.getByLabel('Library name').fill('My parts')
  const download = page.waitForEvent('download')
  await page.getByRole('button', { name: 'Create library' }).click()
  expect((await download).suggestedFilename()).toBe('My_parts.zip')
  await page.getByRole('button', { name: 'Remove AMS1117-3.3 from the library' }).click()
  await expect(page.getByText('AMS1117-3.3')).toHaveCount(0)
})

test('values in the dropdown lists are added, found and removed', async ({ page, open, expected }) => {
  expected.errors.push(/409/)
  await open('/settings/lists')
  await page.getByLabel('New category').fill('Modules > Radio')
  await page.getByRole('button', { name: 'Add', exact: true }).click()
  await page.getByLabel('Find a category').fill('radio')
  await page.getByRole('button', { name: 'Remove Modules › Radio' }).click()
  await expect(page.getByText('Nothing matches.')).toBeVisible()
  await page.getByRole('radio', { name: /Storage locations/ }).or(page.getByRole('button', { name: /Storage locations/ })).click()
  await page.getByRole('button', { name: 'Remove Drawer B19' }).click()
  await expect(page.getByRole('alertdialog')).toContainText('1 part')
  await page.getByRole('alertdialog').getByRole('button', { name: 'Remove it' }).click()
  await expect(page.getByRole('button', { name: 'Remove Drawer B19' })).toHaveCount(0)
})

test('the settings save, connect and disconnect', async ({ page, open, expected }) => {
  expected.errors.push(/40\d/)
  await open('/settings')
  await page.getByRole('tab', { name: 'Suppliers' }).click()
  // Each supplier has a tab of its own.
  await page.getByRole('tab', { name: /^Mouser/ }).click()
  const mouser = page.getByRole('region', { name: 'Mouser' })
  await mouser.getByRole('switch').click()
  await expect(mouser).toContainText('Your keys are kept')
  await mouser.getByRole('switch').click()
  await expect(mouser).toContainText('Connected')
  await mouser.getByLabel('Search API key').fill('wrong')
  await mouser.getByRole('button', { name: 'Test and save' }).click()
  await expect(mouser.getByRole('alert')).toBeVisible()
  await page.getByRole('tab', { name: /^DigiKey/ }).click()
  const digikey = page.getByRole('region', { name: 'DigiKey' })
  await digikey.getByLabel(/country/).selectOption({ index: 3 })
  await expect(digikey).toContainText('Signed in')
  await page.getByRole('tab', { name: 'Access' }).click()
  const network = page.getByRole('region', { name: 'Open on other devices' })
  await network.getByRole('switch').click()
  await expect(network).toContainText('private networks')
  await network.getByRole('switch').click()
  await expect(network).toContainText('Only this computer')
})

test('the address and the devices for network access can be chosen', async ({ page, open, expected }) => {
  expected.errors.push(/400/)
  await open('/settings')
  const network = page.getByRole('region', { name: 'Open on other devices' })
  const address = network.getByLabel('Address of this computer')
  const devices = network.getByLabel('Devices that may connect')
  // Before it is turned on, so that it never opens to more devices than wanted.
  await address.selectOption('127.0.0.2')
  await expect(devices).toHaveValue('192.168.1.0/24')
  await network.getByRole('switch').click()
  await expect(network).toContainText('Devices in 192.168.1.0/24 can open the app')
  await expect(network).toContainText('http://127.0.0.2:')
  await expect(network).not.toContainText('http://127.0.0.3:')
  await devices.selectOption('Another range')
  await network.getByLabel('Range of devices').fill('my phone')
  await network.getByRole('button', { name: 'Save' }).click()
  await expect(network.getByRole('alert')).toContainText('not a range')
  await network.getByLabel('Range of devices').fill('10.1.2.3/255.255.0.0')
  await network.getByRole('button', { name: 'Save' }).click()
  await expect(network).toContainText('Devices in 10.1.0.0/16 can open the app')
  await page.reload()
  await expect(network.getByLabel('Range of devices')).toHaveValue('10.1.0.0/16')
  await expect(address).toHaveValue('127.0.0.2')
  await network.getByRole('switch').click()
  await expect(network).toContainText('Only this computer')
})

test('a chosen address that is gone is explained', async ({ page, open }) => {
  await page.route('**/api/settings', async (route) => {
    const reply = await route.fetch()
    const settings = await reply.json()
    const problem = 'This computer does not have the address 192.168.1.9 now.'
    const network = { ...settings.network, is_on: true, address: '192.168.1.9', clients: '192.168.1.0/24', problem }
    await route.fulfill({ response: reply, json: { ...settings, network } })
  })
  await open('/settings')
  const network = page.getByRole('region', { name: 'Open on other devices' })
  await expect(network).toContainText('Other devices cannot open the app at the moment')
  await expect(network.getByRole('alert')).toContainText('192.168.1.9')
  await expect(network.getByLabel('Address of this computer')).toHaveValue('192.168.1.9')
  await expect(network.getByRole('button', { name: 'Try again' })).toBeEnabled()
  await network.getByLabel('Address of this computer').selectOption('127.0.0.2')
  await expect(network.getByRole('button', { name: 'Save' })).toBeEnabled()
})

test('another device sees no keys, password or reset', async ({ page, open }) => {
  const asked: string[] = []
  page.on('request', (request) => asked.push(new URL(request.url()).pathname))
  for (const name of ['session', 'overview']) {
    await page.route(`**/api/${name}`, async (route) => {
      const reply = await route.fetch()
      await route.fulfill({ response: reply, json: { ...(await reply.json()), can_manage: false } })
    })
  }
  await open('/settings')
  await expect(page.getByRole('region', { name: 'Recently deleted parts' })).toBeVisible()
  await expect(page.getByRole('tab')).toHaveText(['Data', 'Appearance'])
  for (const name of ['Password', 'Open on other devices', 'DigiKey', 'Mouser', 'Backup and restore', 'Your data', 'Reset the inventory']) {
    await expect(page.getByRole('region', { name, exact: true })).toHaveCount(0)
  }
  await open('/parts/details?selected=STM32F103C8T6&tab=files')
  await expect(page.getByRole('heading', { name: 'KiCad files' })).toBeVisible()
  expect(asked).not.toContain('/api/settings')
  expect(asked).not.toContain('/api/downloads')
})

test('missing datasheets download in the background', async ({ browser }) => {
  // Has its own app, because parts of other tests have no datasheet anywhere.
  const [app, stop] = await startApp()
  const page = await browser.newPage()
  await signIn(page, app)
  await page.goto(app.url + '/settings#datasheets')
  const section = page.getByRole('region', { name: 'Datasheets' })
  await section.getByRole('button', { name: 'Download missing ones, using DigiKey' }).click()
  await expect(section).toContainText('Every part has a saved datasheet PDF', { timeout: 20_000 })
  await page.close()
  await stop()
})

test('a backup is saved and restored, and the inventory from before is kept', async ({ browser }) => {
  // Has its own app, because it replaces the whole inventory.
  const [app, stop] = await startApp()
  const page = await browser.newPage()
  await signIn(page, app)
  await page.goto(app.url + '/settings#backups')
  const section = page.getByRole('region', { name: 'Backup and restore' })
  await expect(section).toContainText('There are none yet')
  const saving = page.waitForEvent('download')
  await section.getByRole('button', { name: 'Save a backup' }).click()
  const download = await saving
  expect(download.suggestedFilename()).toMatch(/^component-inventory-\d{4}-\d\d-\d\d\.sqlite3$/)
  const file = await download.path()

  await page.goto(app.url + '/parts/details?selected=SS14')
  await page.getByRole('button', { name: 'More actions' }).click()
  await page.getByRole('menuitem', { name: 'Delete part' }).click()
  await page.getByRole('alertdialog').getByRole('button', { name: 'Delete part' }).click()
  await expect(page.getByRole('heading', { name: /^Parts/ })).toBeVisible()

  await page.goto(app.url + '/settings#backups')
  const dialog = page.getByRole('alertdialog')
  // A file that is no backup says so and changes nothing.
  await section.getByLabel('Backup to restore').setInputFiles(`${app.folder}/samples/datasheet.pdf`)
  await dialog.getByRole('button', { name: 'Replace and restore' }).click()
  await expect(dialog.getByRole('alert')).toContainText('not a backup of this app')
  await dialog.getByRole('button', { name: 'Cancel' }).click()
  await section.getByLabel('Backup to restore').setInputFiles(file)
  await dialog.getByRole('button', { name: 'Replace and restore' }).click()
  await expect(page.getByText('The backup with 20 parts was restored.')).toBeVisible()
  await expect(dialog).toHaveCount(0)

  await section.getByRole('button', { name: /^Restore the backup of/ }).click()
  await dialog.getByRole('button', { name: 'Replace and restore' }).click()
  await expect(page.getByText('The backup with 19 parts was restored.')).toBeVisible()
  await expect(section.getByRole('button', { name: /^Restore the backup of/ })).toHaveCount(2)
  await page.close()
  await stop()
})

const PATHS = [
  '/parts', '/parts?selected=STM32F103C8T6', '/parts/details?selected=STM32F103C8T6', '/parts/details?selected=STM32F103C8T6&tab=specs',
  '/parts/details?selected=STM32F103C8T6&tab=projects', '/parts/details?selected=STM32F103C8T6&tab=files', '/parts/new', '/parts/edit?id=RC0603FR-071KL', '/locations', '/matrix', '/refill', '/calculators', '/calculators?type=width', '/calculators?type=filter',
  '/library', '/import', '/settings', '/settings#suppliers', '/settings#inventory', '/settings#find', '/settings/lists', '/supplier-search?component_type=Resistors&size_code=0603',
  '/', '/projects', '/projects/1', '/projects/1/power', '/projects/1/companions', '/projects/1/calculators', '/projects/2/pins', '/projects/1/diagram', '/projects/1/connections', '/projects/1/tray', '/projects/1/profile',
  '/parts/profile?id=AMS1117-3.3',
  '/projects/supply-designer', '/projects/1/supply-designer',
]
for (const [name, width, height] of [['phone', 360, 740], ['tablet', 820, 1180], ['laptop', 1366, 768], ['large screen', 1920, 1080], ['wide screen', 2560, 1300]] as const) {
  test(`no page is wider than a ${name}`, async ({ page, open }) => {
    await page.setViewportSize({ width, height })
    for (const path of PATHS) {
      await open(path)
      await expect(page.locator('main')).toBeVisible()
      await expect(page.getByRole('status', { name: /^(Loading|Counting)/ })).toHaveCount(0)
      const extra = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
      expect(extra, path).toBeLessThanOrEqual(0)
    }
  })
}

test('clearing the refill list and buying from it can be taken back', async ({ browser }) => {
  // Has its own app, because it empties the list that other tests use.
  const [app, stop] = await startApp()
  const page = await browser.newPage()
  await signIn(page, app)
  await page.goto(app.url + '/refill')
  const items = page.getByRole('list', { name: 'Parts to refill' }).getByRole('listitem')
  await expect(items.first()).toBeVisible()
  const total = await items.count()
  await page.getByRole('button', { name: /^Clear/ }).click()
  await expect(items).toHaveCount(0)
  await page.getByRole('button', { name: 'Undo' }).click()
  await expect(items).toHaveCount(total)
  await expect(page.getByText('Getting prices from')).toHaveCount(0)
  await page.getByRole('button', { name: 'Everything at DigiKey' }).click()
  await page.getByRole('button', { name: /Create list with/ }).click()
  await expect(page.getByRole('link', { name: 'Open it on DigiKey' })).toBeVisible()
  // What was bought is marked until its order is imported.
  await page.goto(app.url + '/parts?selected=RC0603FR-071KL')
  const details = page.getByRole('complementary', { name: 'Part details' })
  await expect(details).toContainText('on order at DigiKey')
  await details.getByRole('button', { name: 'Remove mark' }).click()
  await expect(details).not.toContainText('on order')
  await page.close()
  await stop()
})

test('storage locations list their parts', async ({ page, open }) => {
  await open('/locations')
  await page.getByLabel('Find a location').fill('a12')
  await expect(page.getByRole('main').getByRole('region')).toHaveCount(1)
  await page.getByRole('region', { name: 'Drawer A12' }).getByRole('link', { name: /SS14/ }).click()
  await expect(page.getByRole('heading', { name: 'SS14' })).toBeVisible()
})

test('the Find button calls the chosen address', async ({ page, open }) => {
  const { createServer } = await import('node:http')
  const asked: unknown[] = []
  const device = createServer((request, reply) => {
    let text = ''
    request.on('data', (data) => (text += data))
    request.on('end', () => {
      asked.push(JSON.parse(text))
      reply.end()
    })
  })
  await new Promise<void>((resolve) => device.listen(0, '127.0.0.1', resolve))
  const { port } = device.address() as { port: number }
  await open('/parts?selected=SS14')
  await expect(page.getByRole('heading', { name: 'SS14' })).toBeVisible()
  await expect(page.getByRole('button', { name: /^Find/ })).toHaveCount(0)
  await open('/settings#find')
  const setting = page.getByRole('region', { name: 'Find button' })
  await setting.getByLabel('Address to call').fill(`http://127.0.0.1:${port}/find`)
  await setting.getByRole('button', { name: 'Save' }).click()
  await setting.getByRole('button', { name: 'Try it' }).click()
  await expect.poll(() => asked).toEqual([{ location: 'Test' }])
  await open('/parts?selected=SS14')
  await page.getByRole('button', { name: 'Find SS14' }).click()
  await expect.poll(() => asked.length).toBe(2)
  expect(asked[1]).toMatchObject({ part: 'SS14', location: 'Drawer A12' })
  await open('/settings#find')
  await setting.getByLabel('Address to call').fill('')
  await setting.getByRole('button', { name: 'Save' }).click()
  await expect(setting.getByRole('button', { name: 'Try it' })).toHaveCount(0)
  device.close()
})

test('the open tab of a project is in view on a phone', async ({ page, open }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  const tabs = page.getByRole('navigation', { name: 'Project' })
  for (const [path, name] of [['connections', 'Connections'], ['pins', 'Pins'], ['tray', '3D tray'], ['calculators', 'Calculators']]) {
    await open(`/projects/1/${path}`)
    await expect(tabs.getByRole('link', { name })).toBeInViewport({ ratio: 0.95 })
  }
  await tabs.getByRole('link', { name: 'Pins' }).click()
  await expect(tabs.getByRole('link', { name: 'Pins' })).toBeInViewport({ ratio: 0.95 })
  expect(await page.evaluate(() => scrollY)).toBe(0)
})

test('the last tab of a project stays in view when the tabs get wider, as when the font loads late', async ({ page, open }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await open('/projects/1/calculators')
  const tabs = page.getByRole('navigation', { name: 'Project' })
  const tab = tabs.getByRole('link', { name: 'Calculators' })
  await expect(tab).toBeInViewport({ ratio: 0.95 })
  await tabs.evaluate((row) => (row.style.letterSpacing = '1px'))
  await expect(tab).toBeInViewport({ ratio: 0.95 })
})

test('the menu opens on a phone', async ({ page, open }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await open('/parts')
  await page.getByRole('button', { name: 'Open the menu' }).click()
  await page.getByRole('link', { name: 'Refill list' }).click()
  await expect(page.getByRole('heading', { name: 'Refill list' })).toBeVisible()
  await expect(page.getByRole('dialog')).toHaveCount(0)
})

for (const look of ['graphite', 'blueprint', 'solder', 'phosphor', 'contrast', 'sketch', 'board', 'datasheet', 'retro', 'pop', 'cloud', 'panels', 'breadboard', 'schematic', 'neon', 'bench']) {
  test(`the menu opens over the page on a phone in the ${look} look`, async ({ page, open }) => {
    await page.setViewportSize({ width: 390, height: 844 })
    await page.addInitScript((name) => localStorage.setItem('look', name), look)
    await open('/parts')
    await expect(page.locator('html')).toHaveAttribute('data-look', look)
    await page.getByRole('button', { name: 'Open the menu' }).click()
    const menu = page.getByRole('dialog')
    await expect(menu.getByRole('link', { name: 'Home' })).toBeInViewport()
    // It covers the page from the top to the bottom, instead of standing below it.
    await expect.poll(async () => menu.boundingBox()).toMatchObject({ x: 0, y: 0, height: 844 })
  })
}

test('the dark appearance is remembered', async ({ page, open }) => {
  await open('/parts')
  await page.getByRole('button', { name: 'Appearance' }).click()
  await page.getByRole('menuitemradio', { name: 'Dark' }).or(page.getByRole('menuitem', { name: 'Dark' })).click()
  await expect(page.locator('html')).toHaveClass(/dark/)
  await page.reload()
  await expect(page.locator('html')).toHaveClass(/dark/)
})
