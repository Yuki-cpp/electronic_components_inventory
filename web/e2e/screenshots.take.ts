import type { Locator, Page } from '@playwright/test'
import { fileURLToPath } from 'node:url'

import { expect, test } from './fixtures'

// Takes the screenshots of the documentation, with the made-up inventory of the browser tests.
// Run it with `npm run screenshots`. It writes them to docs/screenshots.
const FOLDER = fileURLToPath(new URL('../../docs/screenshots/', import.meta.url))

test.describe.configure({ mode: 'serial' })
test.setTimeout(120_000)

type Api = (method: string, path: string, data?: unknown) => Promise<any>

function makeApi(page: Page): Api {
  return async (method, path, data) => {
    const reply = await page.request.fetch(new URL(`/api/${path}`, page.url()).href, {
      method,
      headers: { 'X-Inventory': '1' },
      ...(data instanceof FormData ? { multipart: data } : { data }),
    })
    expect(reply.ok(), `${method} ${path}: ${await reply.text()}`).toBe(true)
    const text = await reply.text()
    return text ? JSON.parse(text) : null
  }
}

async function shot(target: Page | Locator, name: string, options: { full?: boolean } = {}) {
  const page = 'page' in target ? target.page() : target
  await page.waitForLoadState('networkidle')
  // Fonts and pictures settle a little after the requests.
  await page.waitForTimeout(400)
  await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur())
  const path = `${FOLDER}${name}.png`
  if ('page' in target) return void (await target.screenshot({ path, animations: 'disabled' }))
  const size = page.viewportSize()!
  // A taller window rather than a full-page screenshot, so that the menu reaches the bottom too.
  const tall = options.full ? Math.min(await page.evaluate(() => document.documentElement.scrollHeight), 2400) : size.height
  if (tall > size.height) {
    await page.setViewportSize({ width: size.width, height: tall })
    await page.waitForTimeout(300)
  }
  await page.screenshot({ path, animations: 'disabled' })
  await page.setViewportSize(size)
}

async function look(page: Page, name: string, dark: boolean) {
  await page.evaluate(
    ([look, theme]) => {
      localStorage.setItem('look', look)
      localStorage.setItem('theme', theme)
    },
    [name, dark ? 'dark' : 'light'],
  )
}

test.use({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 })

test('the documentation screenshots', async ({ page, open, expected }) => {
  // One part has a broken 3D model and a footprint without pads.
  expected.errors.push(/400/)
  await open('/')
  const api = makeApi(page)
  await look(page, 'classic', false)
  await setUp(api)
  await open('/parts/details?selected=STM32F103C8T6')
  await page.getByRole('main').getByRole('button', { name: '3D model', exact: true }).click()
  const model = page.getByRole('img', { name: '3D model of STM32F103C8T6' })
  await expect(model).toBeVisible({ timeout: 30_000 })
  await page.waitForTimeout(1500)
  const photo = new FormData()
  photo.append('files', new Blob([new Uint8Array(await model.screenshot())], { type: 'image/png' }), 'on-the-bench.png')
  photo.append('files', new Blob(['Keep the 8 MHz crystal with these.'], { type: 'text/plain' }), 'notes.txt')
  await api('POST', 'part/attachments?id=STM32F103C8T6', photo)

  // Home and the parts list
  await open('/')
  await expect(page.getByRole('heading', { name: 'Home', exact: true })).toBeVisible()
  await shot(page, 'home')
  await open('/parts?selected=STM32F103C8T6')
  await expect(page.getByRole('complementary').getByRole('heading', { name: 'STM32F103C8T6' })).toBeVisible()
  await shot(page, 'parts')
  await open('/parts/details?selected=STM32F103C8T6')
  await expect(page.getByRole('img', { name: 'Symbol of STM32F103C8T6' })).toBeVisible()
  await shot(page, 'part-details')
  await page.getByRole('main').getByRole('button', { name: '3D model', exact: true }).click()
  await page.getByRole('main').getByRole('button', { name: 'Enlarge the preview' }).click()
  await expect(page.getByRole('dialog').getByRole('img', { name: '3D model of STM32F103C8T6' })).toBeVisible({ timeout: 30_000 })
  await shot(page, '3d-viewer')
  await page.keyboard.press('Escape')
  await open('/parts/details?selected=STM32F103C8T6&tab=specs')
  await shot(page, 'part-specifications', { full: true })
  await open('/parts/details?selected=ATMEGA328P-AU&tab=files')
  const kicad = page.getByRole('main').getByRole('region', { name: 'KiCad files' })
  await kicad.getByRole('button', { name: 'Fetch from PartReel and EasyEDA' }).click()
  await expect(kicad.getByText('EasyEDA: added EasyEDA.')).toBeVisible({ timeout: 30_000 })
  await shot(page, 'kicad-files', { full: true })
  await open('/parts/details?selected=STM32F103C8T6&tab=files')
  await shot(page.getByRole('region', { name: 'Photos and files' }).locator('..'), 'part-files')
  await open('/parts/new')
  await shot(page, 'new-part', { full: true })
  await open('/parts?tag=power')
  await shot(page, 'tags')
  await open('/locations')
  await shot(page, 'locations', { full: true })
  await open('/matrix')
  await shot(page, 'matrix')
  await open('/supplier-search?supplier=digikey&component_type=Resistors&resistance_ohm=10000&size_code=0402')
  await shot(page, 'supplier-search')
  await open('/parts/compare?id=STM32F103C8T6&id=ATMEGA328P-AU&id=AMS1117-3.3')
  await expect(page.getByRole('img', { name: '3D model of ATMEGA328P-AU' })).toBeVisible({ timeout: 30_000 })
  await shot(page, 'compare')
  await open('/statistics')
  await shot(page, 'statistics')
  await open('/settings/lists')
  await shot(page, 'lists')

  // Labels
  await open('/labels?ids=STM32F103C8T6&ids=AMS1117-3.3&ids=RC0603FR-0710KL&ids=GRM155R71H104KE14D')
  await expect(page.getByRole('img').first()).toBeVisible()
  await shot(page, 'labels')

  // Orders and files of parts
  await open('/import')
  await shot(page, 'import', { full: true })
  await open('/parts')
  await page.getByRole('button', { name: 'Save to a file' }).click()
  await shot(page.getByRole('dialog'), 'export')
  await page.keyboard.press('Escape')
  await open('/parts/from-file')
  await page.locator('input[type=file]').setInputFiles({
    name: 'from-the-workshop.json',
    mimeType: 'application/json',
    buffer: Buffer.from(JSON.stringify(await exported(api))),
  })
  await expect(page.getByText('RC0603FR-0710KL').first()).toBeVisible()
  await shot(page, 'parts-from-file', { full: true })

  // Projects
  await open('/projects')
  await shot(page, 'projects')
  await open('/projects/2')
  await shot(page, 'project', { full: true })
  await open('/projects/2/build')
  await shot(page, 'build', { full: true })
  await open('/projects/2/power')
  await expect(page.getByRole('region', { name: 'Where the power goes' })).toBeVisible()
  await shot(page, 'power-budget', { full: true })
  await shot(page.getByRole('region', { name: 'Where the power goes' }), 'power-flow')
  await shot(page.getByRole('region', { name: 'Trace and wire width' }), 'rail-widths')
  await open('/projects/2/supply-designer')
  await expect(page.getByRole('group', { name: /^Supply tree/ })).toBeVisible()
  await shot(page, 'supply-designer', { full: true })
  await open('/parts/profile?id=AMS1117-3.3')
  await shot(page, 'power-profile', { full: true })
  await open('/projects/2/companions')
  await shot(page, 'project-companions', { full: true })
  await open('/projects/2/pins')
  await page.getByRole('region', { name: 'All pins' }).getByRole('button', { name: 'PB6' }).click()
  await expect(page.getByRole('region', { name: 'PB6' })).toBeVisible()
  await shot(page, 'project-pins')
  await open('/parts/pins?id=STM32F103C8T6&pin=32')
  await expect(page.getByRole('region', { name: 'PB6' })).toBeVisible()
  await shot(page, 'symbol-pins')
  await api('PUT', 'part/pin-table?id=STM32F103C8T6', {
    pins: [
      { pin: '1', name: 'VBAT', type: 'power_in', structure: 'S', note: 'To VDD when there is no backup battery' },
      { pin: '2', name: 'PC13-TAMPER-RTC', type: 'bidirectional', functions: ['TAMPER-RTC'], structure: 'I/O', note: 'Sinks 3 mA at most. Must not drive an LED' },
      { pin: '3', name: 'PC14-OSC32_IN', type: 'bidirectional', functions: ['OSC32_IN'], structure: 'I/O' },
      { pin: '4', name: 'PC15-OSC32_OUT', type: 'bidirectional', functions: ['OSC32_OUT'], structure: 'I/O' },
      { pin: '5', name: 'OSC_IN', type: 'input', functions: ['PD0'], structure: 'I' },
      { pin: '6', name: 'OSC_OUT', type: 'output', functions: ['PD1'], structure: 'O' },
      { pin: '7', name: 'NRST', type: 'input', structure: 'I/O', note: '100 nF to ground' },
      { pin: '8', name: 'VSSA', type: 'power_in', structure: 'S' },
    ],
  })
  await open('/parts/pin-table?id=STM32F103C8T6')
  await expect(page.getByLabel('Name of pin 8')).toHaveValue('VSSA')
  await shot(page, 'pin-table')
  await open('/projects/plan')
  await page.getByLabel('Plan CAN bus logger').check()
  await page.getByLabel('Plan Desk lamp').check()
  await page.getByLabel('Units of CAN bus logger').fill('2')
  await page.getByLabel('Units of CAN bus logger').press('Enter')
  await expect(page.getByRole('region', { name: 'What the plan needs' })).toContainText('short')
  await shot(page, 'plan', { full: true })

  // A project of its own, so that the others stay as they are.
  await open(`/projects/${await sensors(api)}/connections`)
  await expect(page.getByRole('group', { name: 'Behind the level shifter TXS0102DCUR' })).toBeVisible()
  await shot(page, 'connections', { full: true })

  // Calculators and refill
  await open('/calculators')
  await page.getByLabel('Output voltage').fill('3.3')
  await shot(page, 'calculators', { full: true })
  await page.getByLabel('Work out').selectOption('r2')
  await page.getByLabel('R1, from the input to the output').fill('10k')
  await expect(page.getByRole('region', { name: 'Nearest values' })).toBeVisible()
  await shot(page, 'calculators-solve', { full: true })
  await page.getByLabel('Work out').selectOption('parts')
  await open('/calculators?type=width&current=2&voltage=5&trace=50&cable=30')
  await expect(page.getByRole('group', { name: 'Cable' })).toContainText('Voltage loss')
  await shot(page, 'trace-width', { full: true })
  await open('/calculators?type=filter')
  await page.getByRole('slider', { name: 'Read the curve at a frequency' }).hover({ position: { x: 480, y: 100 } })
  await shot(page.getByRole('region', { name: 'Frequency response' }), 'filter-curve')
  await open('/calculators?type=companions&part=STM32F103C8T6')
  await shot(page, 'companions', { full: true })
  await open('/refill')
  await shot(page, 'refill', { full: true })
  await open('/library')
  await shot(page, 'kicad-library')

  // Settings
  await open('/settings')
  await shot(page, 'settings', { full: true })
  await page.getByRole('tab', { name: 'Data', exact: true }).click()
  await shot(page, 'settings-data', { full: true })
  await open('/settings#agents')
  await shot(page.getByRole('region', { name: 'Agents' }), 'agents')

  // The looks
  for (const [name, dark] of [
    ['sketch', false],
    ['sketch', true],
    ['board', false],
    ['board', true],
    ...(['panels', 'breadboard', 'schematic', 'neon', 'bench'] as const).flatMap((name) => [[name, false] as const, [name, true] as const]),
  ] as const) {
    await look(page, name, dark)
    await open('/projects/2')
    await shot(page, `look-${name}-${dark ? 'dark' : 'light'}`)
  }
  await look(page, 'classic', false)

  // The parts on a board, except for some that are still in the tray
  const { parts } = await api('GET', 'projects/2/tray')
  const keys = Object.fromEntries(parts.map((part: any) => [part.part_number, part.key]))
  const pieces: Record<string, number[]> = {
    [`${keys['STM32F103C8T6']}.0`]: [-2, 2, 0],
    [`${keys['MCP2551-I/SN']}.0`]: [16, 11, 0],
    [`${keys['AMS1117-3.3']}.0`]: [-22, 12, 90],
    [`${keys['SD card socket']}.0`]: [18, -10, 0],
  }
  for (let index = 0; index < 8; index += 1) pieces[`${keys['RC0603FR-071KL']}.${index}`] = [-24 + (index % 4) * 3, -9 - Math.floor(index / 4) * 3, 90]
  const near = [[-10, 5], [-10, -1], [6, 5], [6, -1], [-4, 10], [1, 10]]
  near.forEach(([x, y], index) => (pieces[`${keys['GRM155R71H104KE14D']}.${index}`] = [x, y, index < 4 ? 90 : 0]))
  await api('PUT', 'projects/2/tray', {
    board: { shape: 'rectangle', width: 60, height: 40 },
    pieces,
    sizes: { [keys['SD card socket']]: [15, 14.5, 1.9] },
  })
  await open('/projects/2/tray')
  // The height comes from the 3D model, so it is there now.
  await expect(page.getByText('× 1.51 mm')).toBeVisible({ timeout: 30_000 })
  await expect(page.getByText('Loading 3D models')).toBeHidden({ timeout: 30_000 })
  await shot(page, 'tray')

  // On a phone
  await page.setViewportSize({ width: 390, height: 844 })
  await open('/parts')
  await shot(page, 'phone')
})

// After the others, because its projects would show in their menu.
test('the screenshot of two versions', async ({ page, open }) => {
  await open('/projects')
  const api = makeApi(page)
  const [first, second] = await makeVersions(api)
  await open(`/projects/compare?first=${first}&second=${second}`)
  await expect(page.getByRole('region', { name: 'Cost of all parts' })).toContainText('$')
  await shot(page, 'compare-projects', { full: true })
})

/** A soil sensor that runs from a battery, and its next version with a switching regulator that sleeps longer. */
async function makeVersions(api: Api) {
  const { id: first } = await api('POST', 'projects', { name: 'Soil sensor', description: 'Measures the soil and sends it by radio' })
  await api('POST', `projects/${first}/parts`, {
    parts: [
      { component_id: 'ATMEGA328P-AU', quantity: 1, note: 'U1' },
      { component_id: 'AMS1117-3.3', quantity: 1, note: 'U2' },
      { component_id: 'RC0603FR-0710KL', quantity: 6, note: 'R1–R6' },
      { component_id: 'GRM155R71H104KE14D', quantity: 4, note: 'C1–C4' },
      { component_id: 'LTST-C191KRKT', quantity: 2, note: 'D1, D2' },
    ],
  })
  const { id: battery } = await api('POST', `projects/${first}/power/rails`, { name: 'Battery', kind: 'source', voltage_v: '7.4', battery_mah: '2600', max_current_a: '1 A' })
  const { id: logic } = await api('POST', `projects/${first}/power/rails`, { name: '3.3 V', kind: 'linear', voltage_v: '3.3', fed_by: String(battery), max_current_a: '800 mA', own_current_a: '5 mA' })
  const setLoads = async (project: number, rail: number, loads: Record<string, object>) => {
    const power = await api('GET', `projects/${project}/power`)
    for (const [part, data] of Object.entries(loads)) {
      const { line_id } = power.loads.find((load: any) => load.part_number === part)
      await api('PATCH', `projects/${project}/power/loads/${line_id}`, { rail_id: rail, ...data })
    }
    return Object.fromEntries(power.loads.map((load: any) => [load.part_number, load.line_id]))
  }
  await setLoads(first, logic, {
    'ATMEGA328P-AU': { current_a: '12 mA', sleep_current_a: '1 mA', active_percent: '10' },
    'LTST-C191KRKT': { current_a: '10 mA', sleep_current_a: '0', active_percent: '20' },
  })
  const { id: second } = await api('POST', `projects/${first}/copy`, { name: 'Soil sensor v2' })
  const { rails } = await api('GET', `projects/${second}/power`)
  const [source, output] = ['Battery', '3.3 V'].map((name) => rails.find((rail: any) => rail.name === name).id)
  await api('PUT', `projects/${second}/power/rails/${output}`, {
    name: '3.3 V',
    kind: 'switching',
    voltage_v: '3.3',
    fed_by: String(source),
    max_current_a: '1 A',
    efficiency_percent: '90',
    own_current_a: '17 uA',
  })
  const lines = await setLoads(second, output, {
    'ATMEGA328P-AU': { current_a: '12 mA', sleep_current_a: '10 uA', active_percent: '5' },
    'LTST-C191KRKT': { current_a: '10 mA', sleep_current_a: '0', active_percent: '2' },
  })
  await api('DELETE', `projects/${second}/parts/${lines['AMS1117-3.3']}`)
  await api('PATCH', `projects/${second}/parts/${lines['LTST-C191KRKT']}`, { quantity: 1 })
  await api('POST', `projects/${second}/parts`, {
    parts: [
      { part_number: 'TPS62162DSGR', description: 'IC REG BUCK 3.3V 1A 8WSON', quantity: 1, note: 'U2' },
      { component_id: 'NRS5020T100MMGJ', quantity: 1, note: 'L1' },
      { component_id: 'CL21A106KAYNNNE', quantity: 2, note: 'C5, C6' },
    ],
  })
  return [first, second]
}

/** The power of the CAN bus logger, marks on parts, a photo and stock changes. */
async function setUp(api: Api) {
  const project = 2
  let power = await api('GET', `projects/${project}/power`)
  const lines = Object.fromEntries(power.loads.map((load: any) => [load.part_number, load.line_id]))
  const car = await api('POST', `projects/${project}/power/rails`, { name: 'Car 12 V', kind: 'source', voltage_v: '12', max_current_a: '2 A' })
  const five = await api('POST', `projects/${project}/power/rails`, {
    name: '5 V',
    kind: 'switching',
    voltage_v: '5',
    fed_by: String(car.id),
    efficiency_percent: '88',
    own_current_a: '2 mA',
  })
  await api('PATCH', `projects/${project}/power/loads/${lines['AMS1117-3.3']}`, { rail_id: five.id })
  power = await api('GET', `projects/${project}/power`)
  const three = power.rails.find((rail: any) => rail.name === '3.3 V').id
  await api('PATCH', `projects/${project}/power/widths/${car.id}`, { cable_mm: '3 m' })
  await api('PATCH', `projects/${project}/power/widths/${three}`, { trace_mm: '80 mm' })
  const load = (part: string, data: object) => api('PATCH', `projects/${project}/power/loads/${lines[part]}`, data)
  await load('STM32F103C8T6', { rail_id: three, current_a: '36 mA', sleep_current_a: '20 uA', active_percent: '20' })
  await load('MCP2551-I/SN', { rail_id: five.id, current_a: '75 mA', sleep_current_a: '10 uA', active_percent: '30' })
  await load('SD card socket', { rail_id: three, current_a: '100 mA', sleep_current_a: '0.1 mA', active_percent: '5' })

  const { chips } = await api('GET', `projects/${project}/pins`)
  const plan = {
    OSC_IN: ['8 MHz crystal'],
    OSC_OUT: ['8 MHz crystal'],
    PA5: ['SPI1_SCK'],
    PA6: ['SPI1_MISO'],
    PA7: ['SPI1_MOSI'],
    PA11: ['CAN_RX'],
    PA12: ['CAN_TX'],
    PB6: ['I2C1_SCL', 'Card detect'],
    PB7: ['I2C1_SDA'],
    PC13: ['Status LED'],
  }
  const pins = Object.entries(plan).map(([pin, functions]) => ({ pin, functions }))
  await api('PUT', `projects/${project}/pins/${chips[0].line_id}`, { pins })

  const marks = (id: string, data: object) => api('PUT', `part/marks?id=${encodeURIComponent(id)}`, data)
  await marks('AMS1117-3.3', { tags: ['power', 'sot-223'], is_favorite: true })
  await marks('SS14', { tags: ['power'], is_favorite: false })
  await marks('USB4105-GF-A', { tags: ['power', 'usb'], needs_review: true })
  await marks('STM32F103C8T6', { tags: ['mcu', 'arm'], is_favorite: true })
  await marks('RC0603FR-0710KL', { is_favorite: true })

  await api('POST', 'agents', { name: 'Claude Code', can_change_stock: true })
  await api('POST', 'agents', { name: 'A local model' })

  const take = (id: string, delta: number, note: string) => api('POST', `part/stock?id=${encodeURIComponent(id)}`, { delta, note })
  await take('RC0603FR-0710KL', -24, 'Test board for the logger')
  await take('GRM155R71H104KE14D', -12, 'Test board for the logger')
  await take('LTST-C191KGKT', -4, 'Desk lamp')
  await take('SS14', 20, 'Found a reel in the drawer')
}

/** A sensor board with something to put right, and its ID. */
async function sensors(api: Api) {
  const chips = [
    ['BME280', 'SENSOR PRESSURE HUMIDITY TEMP I2C/SPI', '3.3'],
    ['ICM-20948', 'IMU 9-AXIS I2C/SPI 24QFN', '3.3'],
    ['DS3231SN#', 'IC RTC CLK/CALENDAR I2C 16SOIC', '5'],
    ['TXS0102DCUR', 'IC LEVEL TRANSLATOR BIDIR 8VSSOP', ''],
  ]
  for (const [id, description] of chips) {
    await api('POST', 'parts', { id, description, component_type: 'Others', quantity: 6, location: 'Drawer D1' })
  }
  const { id } = await api('POST', 'projects', { name: 'Weather station', description: 'Measures the weather beside the window' })
  const ids = ['ATMEGA328P-AU', ...chips.map(([id]) => id)]
  const { ids: lines } = await api('POST', `projects/${id}/parts`, { parts: ids.map((component_id) => ({ component_id, quantity: 1 })) })
  const parts = chips.slice(0, 3).map(([, , voltage_v], index) => ({ line_id: lines[index + 1], role: 'device', voltage_v }))
  const bus = await api('POST', `projects/${id}/connections`, {
    name: 'Sensor bus',
    kind: 'i2c',
    parts: [{ line_id: lines[0], role: 'controller', voltage_v: '3.3' }, ...parts],
  })
  await api('POST', `projects/${id}/connections/${bus.id}/fix`, { kind: 'shifter', line_id: lines[4] })
  return id
}

/** Two parts as another inventory would save them: one that is new, one that differs from this one. */
async function exported(api: Api) {
  const file = await api('POST', 'exchange/export', { ids: ['RC0603FR-0710KL', 'SS14'] })
  for (const part of file.parts) {
    const [component] = part.components
    if (component.id === 'SS14') {
      for (const rows of Object.values(part) as { component_id?: string }[][]) for (const row of rows) row.component_id = 'SS34'
      Object.assign(component, { id: 'SS34', description: 'DIODE SCHOTTKY 40V 3A SMA', quantity: 50 })
    } else {
      Object.assign(component, { quantity: 500, location: 'Drawer B2' })
    }
  }
  return file
}


test('the screenshot of the block diagram', async ({ page, open }) => {
  await open('/')
  const api = makeApi(page)
  await look(page, 'classic', false)
  const { id } = await api('POST', 'projects', { name: 'Weather station', description: 'Measures the air outside and shows it by the door' })
  const [power, usb, controller, sensor, display, lights] = (
    await api('POST', `projects/${id}/blocks`, {
      blocks: [
        { name: 'Power', kind: 'power', x: 40, y: 40 },
        { name: 'USB', kind: 'connector', x: 40, y: 260 },
        { name: 'Microcontroller', kind: 'controller', x: 340, y: 120 },
        { name: 'Climate sensor', kind: 'sensor', x: 640, y: 20 },
        { name: 'Display', kind: 'display', x: 640, y: 180 },
        { name: 'Status lights', kind: 'output', x: 640, y: 340 },
      ],
    })
  ).ids
  const put = async (block: number, ...parts: object[]) =>
    (await api('POST', `projects/${id}/parts`, { parts: parts.map((part) => ({ quantity: 1, ...part, block_id: block })) })).ids
  const [regulator] = await put(power, { component_id: 'AMS1117-3.3' }, { component_id: 'CL21A106KAYNNNE', quantity: 2 })
  await put(usb, { component_id: 'USB4105-GF-A' })
  const [chip] = await put(controller, { component_id: 'STM32F103C8T6' }, { component_id: 'GRM155R71H104KE14D', quantity: 5 })
  const [air] = await put(sensor, { part_number: 'BME280' }, { component_id: 'RC0603FR-074K7L', quantity: 2 })
  const [screen] = await put(display, { part_number: 'SSD1306 OLED' })
  await put(lights, { component_id: 'LTST-C191KGKT' }, { component_id: 'RC0805FR-07220RL' })
  const source = await api('POST', `projects/${id}/power/rails`, { name: 'USB 5 V', kind: 'source', voltage_v: '5' })
  await api('PATCH', `projects/${id}/power/loads/${regulator}`, { rail_id: source.id })
  const rail = (await api('GET', `projects/${id}/power`)).rails.find(({ line_id }: any) => line_id === regulator)
  if (rail) for (const line of [chip, air, screen]) await api('PATCH', `projects/${id}/power/loads/${line}`, { rail_id: rail.id })
  await api('POST', `projects/${id}/connections`, {
    name: 'I²C',
    kind: 'i2c',
    parts: [
      { line_id: chip, role: 'controller' },
      { line_id: air, role: 'device' },
      { line_id: screen, role: 'device' },
    ],
  })
  await api('POST', `projects/${id}/blocks/links`, { from_block: controller, to_block: lights, kind: 'other', label: 'GPIO' })
  await open(`/projects/${id}/diagram`)
  await page.getByRole('button', { name: /^Climate sensor,/ }).click()
  await shot(page, 'diagram')
})
