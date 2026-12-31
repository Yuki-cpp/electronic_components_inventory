import { expect, test } from './fixtures'

test('a divider is chosen from the stock and drawn', async ({ page, open }) => {
  await open('/calculators')
  const choices = page.getByRole('region', { name: 'Choices' })
  await expect(choices.getByRole('button', { name: /4\.7 kΩ.*10 kΩ/ })).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByRole('img', { name: 'Circuit: R1 4.7 kΩ, R2 10 kΩ, Output 3.401 V' })).toBeVisible()
  await choices.getByRole('button').nth(1).click()
  await expect(choices.getByRole('button').nth(1)).toHaveAttribute('aria-pressed', 'true')
  await page.getByLabel('Output voltage').fill('2V5')
  await expect(page.getByRole('img', { name: /Output 2\.5 V/ })).toBeVisible()
  await page.getByLabel('Output voltage').fill('7')
  await expect(page.getByRole('alert')).toContainText('must be below the input voltage')
  await page.getByLabel('Output voltage').fill('2V5')
  await page.getByRole('list', { name: 'Parts to use' }).getByRole('link').first().click()
  await expect(page).toHaveURL(/\/parts\?selected=/)
  // What was entered is still there on the way back.
  await page.goBack()
  await expect(page.getByLabel('Output voltage')).toHaveValue('2V5')
})

test('a value that is not in stock leads to the supplier search and back', async ({ page, open }) => {
  await open('/calculators')
  await page.getByRole('link', { name: 'Find 9.1 kΩ on DigiKey' }).click()
  await expect(page.getByRole('heading', { name: /Resistors: 9\.1 kΩ/ })).toBeVisible()
  await page.getByRole('link', { name: 'Back to the calculators' }).click()
  await expect(page.getByRole('heading', { name: 'Calculators' })).toBeVisible()
})

test('the curve of a filter moves with its values', async ({ page, open }) => {
  await open('/calculators?type=filter')
  const chart = page.getByRole('region', { name: 'Frequency response' })
  await expect(chart.getByRole('img', { name: /low-pass filter with its cutoff at 1\.592 kHz, from .+ to .+ with the tolerances/ })).toBeVisible()
  const curve = chart.locator('[data-curve]')
  // Wait until it stands still.
  const settled = async () => {
    let last = ''
    await expect(async () => {
      const now = (await curve.getAttribute('d'))!
      const isStill = now === last
      last = now
      expect(isStill).toBe(true)
    }).toPass({ intervals: [600] })
    return last
  }
  const first = await settled()
  await page.getByLabel('From', { exact: true }).fill('100')
  await page.getByLabel(/Cutoff frequency/).fill('7k')
  await expect(chart.getByRole('img', { name: /cutoff at 7\.234 kHz/ })).toBeVisible()
  expect(await settled()).not.toBe(first)
  const low = await settled()
  await page.getByRole('button', { name: 'High-pass' }).click()
  await expect(chart.getByRole('img', { name: /high-pass filter/ })).toBeVisible()
  expect(await settled()).not.toBe(low)

  // The curve can be read with the mouse and with the keyboard.
  const reader = chart.getByRole('slider', { name: 'Read the curve at a frequency' })
  await reader.hover()
  await expect(chart.getByRole('tooltip')).toContainText(/dB.*of the input.*with tolerances.*phase/)
  await page.mouse.move(0, 0)
  await expect(chart.getByRole('tooltip')).toHaveCount(0)
  await reader.focus()
  await reader.press('Home')
  await expect(reader).toHaveAttribute('aria-valuetext', /^100 Hz: −\d/)
  await reader.press('End')
  await expect(reader).toHaveAttribute('aria-valuetext', /^1 MHz: 0 dB, 100% of the input/)

  await chart.getByRole('button', { name: 'Show as a table' }).click()
  await expect(chart.getByRole('row', { name: /cutoff −3\.0 dB .* 71% 45°/ })).toBeVisible()
  await page.getByLabel(/Cutoff frequency/).fill('fast')
  await expect(page.getByRole('alert')).toContainText('cutoff frequency')
  await expect(chart).toHaveCount(0)
})

test('every calculator can be used', async ({ page, open }) => {
  await open('/calculators')
  const drawing = page.getByRole('img', { name: /^Circuit/ })
  await page.getByRole('button', { name: 'LED resistor' }).click()
  await page.getByLabel('LED color').selectOption('Blue')
  await expect(page.getByLabel('Forward voltage')).toHaveValue('3.2')
  await expect(drawing).toHaveAccessibleName('Circuit: R 220 Ω, Output 8.182 mA')
  await page.getByRole('button', { name: 'RC filter' }).click()
  await page.getByRole('button', { name: 'High-pass' }).click()
  await expect(drawing).toHaveAccessibleName(/R 1 kΩ, C 0\.1 μF, Output 1\.592 kHz/)
  await page.getByRole('button', { name: 'Regulator feedback' }).click()
  await page.getByLabel('Reference voltage is across').selectOption('R1, as in the LM317')
  await expect(page.getByLabel('Reference voltage', { exact: true })).toHaveValue('1.25')
  await page.getByLabel('Allow two resistors in place of one').click()
  await expect(drawing).toHaveAccessibleName(/220 Ω \+ 220 Ω|220 Ω ∥/)
})

test('the width of a trace and the gauge of a cable follow what is typed', async ({ page, open }) => {
  await open('/calculators')
  await page.getByRole('button', { name: 'Trace and wire width' }).click()
  const outer = page.getByRole('group', { name: 'Outer layer' })
  await expect(outer).toContainText('0.3 mm')
  await expect(outer).toContainText('Set by the heat')
  await expect(page.getByRole('group', { name: 'Inner layer' })).toContainText('0.8 mm')
  await page.getByLabel('Voltage (V)').fill('3V3')
  await page.getByLabel('Length of the trace (mm)').fill('20 cm')
  await expect(outer).toContainText('Set by the voltage loss')
  await page.getByLabel('Copper').selectOption('2 oz (70 µm)')
  await page.getByLabel('Curves for the heat').selectOption('IPC-2152, newer')
  await page.getByLabel('Length of the cable (cm)').fill('30')
  await expect(page.getByRole('group', { name: 'Cable' })).toContainText(/20 AWG[^]*mV/)
  await page.getByLabel('Current (A)').fill('60')
  await expect(page.getByRole('alert')).toContainText('The curves end')
  await page.getByLabel('Current (A)').fill('much')
  await expect(page.getByRole('alert')).toContainText('Enter the current')
})

test('a calculator works the other way round, from the parts to what they give', async ({ page, open }) => {
  await open('/calculators')
  const drawing = page.getByRole('img', { name: /^Circuit/ })
  await page.getByRole('button', { name: 'LED resistor' }).click()
  await page.getByLabel('Work out').selectOption('The current, from the resistor')
  await page.getByLabel('Resistor').fill('150')
  await expect(drawing).toHaveAccessibleName('Circuit: R 150 Ω, Output 20 mA')
  await expect(page.getByText('Power in the resistor')).toBeVisible()
  await page.getByRole('button', { name: 'Voltage divider' }).click()
  await page.getByLabel('Work out').selectOption('R2, from R1')
  await page.getByLabel('Input voltage').fill('5')
  await page.getByLabel('Output voltage').fill('2.5')
  await page.getByLabel('R1, from the input to the output').fill('10k')
  const nearest = page.getByRole('region', { name: 'Nearest values' })
  await expect(nearest.getByRole('listitem').first()).toContainText('10 kΩ')
  await expect(nearest.getByRole('listitem').first()).toContainText('RC0')
  await nearest.getByRole('button', { name: 'Use 10 kΩ' }).click()
  // Taking a value shows what the circuit gives with it.
  await expect(page.getByLabel('Work out')).toHaveValue('vout')
  await expect(page.getByLabel('R2, from the output to ground')).toHaveValue('10k')
  await expect(drawing).toHaveAccessibleName('Circuit: R1 10 kΩ, R2 10 kΩ, Output 2.5 V')
  await page.getByLabel('R1, from the input to the output').fill('x')
  await expect(page.getByRole('alert')).toContainText('Enter the resistance of R1')
})

test('a trace width gives the current it can carry', async ({ page, open }) => {
  await open('/calculators?type=width')
  await page.getByRole('group', { name: 'Work out' }).getByRole('button', { name: 'Current' }).click()
  await page.getByLabel('Width of the trace (mm)').fill('0.3')
  await expect(page.getByRole('group', { name: 'Outer layer' })).toContainText('995 mA')
  await page.getByLabel('Wire').selectOption('22 AWG')
  await expect(page.getByRole('group', { name: 'Cable' })).toContainText('918 mA')
  await page.getByLabel('Width of the trace (mm)').fill('0.1')
  await expect(page.getByRole('alert')).toContainText('below 0.15 mm')
})
