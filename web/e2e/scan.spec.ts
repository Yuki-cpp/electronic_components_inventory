import type { Page } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { prepareZXingModule, writeBarcode } from 'zxing-wasm/writer'

import { expect, signIn, startApp, test } from './fixtures'

prepareZXingModule({
  overrides: { wasmBinary: readFileSync(fileURLToPath(import.meta.resolve('zxing-wasm/writer/zxing_writer.wasm'))).buffer as ArrayBuffer },
})

const DIGIKEY = ['PSS14-CUT-ND', '1PSS14', 'K', '1K72991337', '10K85781337', '11K1', '4LPH', 'Q10', '11ZPICK', '12Z15221337', '13Z361337', `20Z${'0'.repeat(60)}`]
const MOUSER = ['K271000001', '14K001', '1PNEW-10K-0603', 'Q100', '11K073121337', '4LMX', '1VExample Inc.']

/** Chooses a photo of labels, tilted and with some space around them, like the camera of a phone would give. */
async function photograph(page: Page, ...labels: string[][]) {
  const images = []
  for (const fields of labels) {
    const { image } = await writeBarcode(`[)>\x1e06\x1d${fields.join('\x1d')}\x1e\x04`, { format: 'DataMatrix', scale: 8 })
    images.push(Buffer.from(await image!.arrayBuffer()).toString('base64'))
  }
  const photo = await page.evaluate(async (sources) => {
    const canvas = Object.assign(document.createElement('canvas'), { width: 1500 * Math.max(1, sources.length), height: 2000 })
    const context = canvas.getContext('2d')!
    context.fillStyle = '#c9c4bb'
    context.fillRect(0, 0, canvas.width, canvas.height)
    for (const [index, source] of sources.entries()) {
      const bytes = Uint8Array.from(atob(source), (letter) => letter.charCodeAt(0))
      const picture = await createImageBitmap(new Blob([bytes], { type: 'image/png' }))
      context.setTransform(1, 0.05, 0, 1, 750 + 1500 * index, 1000)
      context.rotate(0.2)
      context.fillStyle = '#f4f2ee'
      context.fillRect(-500, -450, 1000, 900)
      context.drawImage(picture, -picture.width / 2, -picture.height / 2)
    }
    return canvas.toDataURL('image/jpeg', 0.8).split(',')[1]
  }, images)
  await page.getByLabel('Photo of a label').setInputFiles({ name: 'photo.jpg', mimeType: 'image/jpeg', buffer: Buffer.from(photo, 'base64') })
}

test.use({ viewport: { width: 390, height: 844 } })

test('the whole order is found from the label of one bag', async ({ page, open }) => {
  await open('/import')
  const chooser = page.waitForEvent('filechooser')
  await page.getByRole('button', { name: 'Scan a label' }).click()
  await chooser
  await photograph(page, MOUSER)
  const labels = page.getByRole('region', { name: 'Mouser labels' })
  await expect(labels).toContainText('NEW-10K-0603')
  await expect(labels).toContainText('100 pieces · Mouser order 271000001')
  await labels.getByRole('button', { name: 'Get whole order 271000001' }).click()
  // The order has a second part, which was not scanned.
  await expect(page.getByRole('group', { name: 'Order line 1' })).toContainText('NEW-10K-0603')
  await expect(page.getByRole('group', { name: 'Order line 2' })).toContainText('SS14')
})

test('scanned bags are imported on their own', async ({ browser }) => {
  // Has its own app, because it changes the stock.
  const [app, stop] = await startApp()
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } })
  await signIn(page, app)
  await page.goto(app.url + '/import')
  await photograph(page, DIGIKEY, MOUSER)
  await expect(page.getByRole('region', { name: 'Mouser labels' }).getByRole('listitem')).toHaveCount(1)
  const labels = page.getByRole('region', { name: 'DigiKey labels' })
  await expect(labels.getByRole('button', { name: 'Get whole order 72991337' })).toBeVisible()
  // The same bag again counts once.
  await photograph(page, DIGIKEY)
  await expect(page.getByRole('alert')).toContainText('already scanned')
  await expect(labels.getByRole('listitem')).toHaveCount(1)
  await photograph(page, DIGIKEY.map((field) => field.replace('SS14', '1N4007').replace(/^Q10$/, 'Q5')))
  await expect(labels.getByRole('listitem')).toHaveCount(2)
  await labels.getByRole('button', { name: 'Remove the label of 1N4007' }).click()
  await labels.getByRole('button', { name: 'Import only this bag' }).click()
  const line = page.getByRole('group', { name: 'Order line 1' })
  await expect(line.getByLabel('Part to restock')).toHaveValue('SS14')
  await expect(line.getByLabel('Quantity to add')).toHaveValue('10')
  await page.getByRole('button', { name: 'Import 1 line' }).click()
  await expect(page.getByText('Imported 1 DigiKey order line.')).toBeVisible()
  await page.close()
  await stop()
})

test('LCSC bags and order files are imported', async ({ page, open, expected }) => {
  expected.errors.push(/400/)
  await open('/import')
  const { image } = await writeBarcode('{pbn:PICK1,on:SO2612290001,pc:C25804,pm:NEW-10K-0603,qty:100,mc:,cc:1}', { format: 'QRCode', scale: 8 })
  await page.getByLabel('Photo of a label').setInputFiles({ name: 'bag.png', mimeType: 'image/png', buffer: Buffer.from(await image!.arrayBuffer()) })
  const labels = page.getByRole('region', { name: 'LCSC labels' })
  await expect(labels).toContainText('100 pieces · LCSC order SO2612290001')
  await expect(labels).toContainText('choose its file below')
  await labels.getByRole('button', { name: 'Import only this bag' }).click()
  const line = page.getByRole('group', { name: 'Order line 1' })
  // Another test may have added this part before.
  await line.getByLabel('For this line').selectOption('new')
  await expect(line.getByLabel('Resistance (Ω)')).toHaveValue('10k')
  await expect(line.getByRole('link', { name: 'LCSC' })).toHaveAttribute('href', 'https://www.lcsc.com/product-detail/C25804.html')
  await expect(line).toContainText('Details from JLCSearch')
  await expect(page.getByLabel('Download datasheets afterwards')).toHaveCount(0)

  await page.getByRole('link', { name: 'Choose other orders' }).click()
  const card = page.getByRole('region', { name: 'From an LCSC order file' })
  const choose = (text: string) => card.getByLabel('LCSC order file').setInputFiles({ name: 'order.csv', mimeType: 'text/csv', buffer: Buffer.from(text) })
  await choose('a,b\n1,2')
  await card.getByRole('button', { name: 'Read the file' }).click()
  await expect(card.getByRole('alert')).toContainText('not an LCSC order')
  await choose('LCSC Part Number,Manufacture Part Number,Order Qty.\nC2480,SS14,25\n')
  await card.getByRole('button', { name: 'Read the file' }).click()
  await expect(line.getByLabel('Part to restock')).toHaveValue('SS14')
  await expect(line.getByLabel('Quantity to add')).toHaveValue('25')
})

test('photos without a usable label say why', async ({ page, open }) => {
  await open('/import')
  await photograph(page)
  await expect(page.getByRole('alert')).toContainText('No barcode was found')
  await photograph(page, ['1PSOMETHING', 'Q5'])
  await expect(page.getByRole('alert')).toContainText('not from a DigiKey, Mouser or LCSC label')
  await page.getByLabel('Photo of a label').setInputFiles({ name: 'x.jpg', mimeType: 'image/jpeg', buffer: Buffer.from('x') })
  await expect(page.getByRole('alert')).toContainText('could not be opened as a photo')
})
