/** Reading barcodes from a photo, on this device. The photo is not sent anywhere. */
import wasmUrl from 'zxing-wasm/reader/zxing_reader.wasm?url'

import BarcodeWorker from './barcodes.worker?worker'
import { askWorker } from './worker'

export interface ScanRequest {
  program: ArrayBuffer
  image: ImageData
}

/** The text of each barcode, or nothing if the photo could not be read. */
export type ScanReply = string[] | null

const BROKEN = 'This photo could not be read. Try another one.'
// Phones limit how large a canvas can be, and more does not help to find a barcode.
const LONGEST_SIDE = 4000

async function readPixels(photo: Blob) {
  const picture = await createImageBitmap(photo).catch(() => {
    throw new Error('This file could not be opened as a photo.')
  })
  const scale = Math.min(1, LONGEST_SIDE / Math.max(picture.width, picture.height))
  const canvas = document.createElement('canvas')
  canvas.width = Math.max(1, Math.round(picture.width * scale))
  canvas.height = Math.max(1, Math.round(picture.height * scale))
  const context = canvas.getContext('2d', { willReadFrequently: true })
  if (!context) throw new Error('This browser cannot read photos.')
  context.drawImage(picture, 0, 0, canvas.width, canvas.height)
  picture.close()
  return context.getImageData(0, 0, canvas.width, canvas.height)
}

/** Returns the text of every square barcode in the photo. */
export async function scanPhoto(photo: Blob) {
  const image = await readPixels(photo)
  const reply = await fetch(wasmUrl).catch(() => null)
  if (!reply?.ok) throw new Error('The barcode reader could not be loaded. Reload the page and try again.')
  const program = await reply.arrayBuffer()
  const codes = await askWorker<ScanReply>(BarcodeWorker, { program, image } satisfies ScanRequest, {
    move: [program, image.data.buffer],
    longest: 30_000,
    broken: BROKEN,
    slow: 'This photo takes too long to read. Get closer to the label and try again.',
  })
  if (!codes) throw new Error(BROKEN)
  return codes
}
