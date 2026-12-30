/** Labels for parts and storage locations, with a square code that the app reads back. */
import wasmUrl from 'zxing-wasm/writer/zxing_writer.wasm?url'

import QrWorker from './qr.worker?worker'
import { askWorker } from './worker'

export interface QrRequest {
  program: ArrayBuffer
  texts: string[]
}

export type QrReply = string[] | null

// The code says what it is, so that the app does not mistake it for a supplier's label.
const PART = 'INVENTORY:PART:'
const PLACE = 'INVENTORY:PLACE:'

export const partCode = (id: string) => PART + id
export const placeCode = (location: string) => PLACE + location

/** What one of the app's own labels names, or null for any other code. */
export function readOwnCode(text: string): { kind: 'part' | 'place'; value: string } | null {
  if (text.startsWith(PART) && text.length > PART.length) return { kind: 'part', value: text.slice(PART.length) }
  if (text.startsWith(PLACE) && text.length > PLACE.length) return { kind: 'place', value: text.slice(PLACE.length) }
  return null
}

/** Returns each code as an SVG picture to show in an img, or '' where it could not be drawn. */
export async function drawCodes(texts: string[], signal?: AbortSignal) {
  if (!texts.length) return []
  const reply = await fetch(wasmUrl, { signal }).catch(() => null)
  if (!reply?.ok) throw new Error('The codes could not be drawn. Reload the page and try again.')
  const program = await reply.arrayBuffer()
  const drawn = await askWorker<QrReply>(QrWorker, { program, texts } satisfies QrRequest, {
    move: [program],
    signal,
    longest: 60_000,
    broken: 'The codes could not be drawn. Reload the page and try again.',
    slow: 'Drawing the codes took too long. Choose fewer labels.',
  })
  if (!drawn) throw new Error('The codes could not be drawn. Reload the page and try again.')
  return drawn.map((svg) => (svg ? `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}` : ''))
}

export interface LabelSize {
  key: string
  name: string
  /** In millimeters. */
  width: number
  height: number
  /** How many go across and down an A4 sheet, or 0 for a roll. */
  columns: number
}

export const SIZES: LabelSize[] = [
  { key: 'small', name: '38 × 21 mm, 65 on an A4 sheet', width: 38.1, height: 21.2, columns: 5 },
  { key: 'medium', name: '63.5 × 38.1 mm, 21 on an A4 sheet', width: 63.5, height: 38.1, columns: 3 },
  { key: 'roll', name: '62 × 29 mm, on a roll', width: 62, height: 29, columns: 0 },
]
