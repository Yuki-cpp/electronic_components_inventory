/** Draws square codes for labels. It runs beside the page, which may not compile WebAssembly itself. */
import { prepareZXingModule, writeBarcode } from 'zxing-wasm/writer'

import type { QrReply, QrRequest } from './labels'

async function draw({ program, texts }: QrRequest) {
  prepareZXingModule({ overrides: { wasmBinary: program } })
  const drawn: string[] = []
  for (const text of texts) {
    const { svg, error } = await writeBarcode(text, { format: 'QRCode', ecLevel: 'M', withQuietZones: true })
    drawn.push(error ? '' : svg)
  }
  return drawn
}

self.onmessage = async ({ data }: MessageEvent<QrRequest>) => {
  const reply: QrReply = await draw(data).catch(() => null)
  self.postMessage(reply)
}
