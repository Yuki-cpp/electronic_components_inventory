/** Finds the barcodes in a photo. It runs beside the page, because a large photo takes a while. */
import { prepareZXingModule, readBarcodes } from 'zxing-wasm/reader'

import type { ScanReply, ScanRequest } from './barcodes'

async function scan({ program, image }: ScanRequest) {
  prepareZXingModule({ overrides: { wasmBinary: program } })
  // Plain keeps the control characters that separate the fields of a label.
  const found = await readBarcodes(image, { formats: ['DataMatrix', 'QRCode'], textMode: 'Plain' })
  return [...new Set(found.map(({ text }) => text))]
}

self.onmessage = async ({ data }: MessageEvent<ScanRequest>) => {
  const reply: ScanReply = await scan(data).catch(() => null)
  self.postMessage(reply)
}
