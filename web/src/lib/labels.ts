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
  /** How many go across and down an A4 sheet. A roll has one on each page, of the size of the label. */
  columns: number
  rows: number
  /** Where the first label of a sheet starts, from the top and the left edge of the paper, and the gap between columns. */
  top: number
  left: number
  gap: number
  isRoll?: boolean
}

// The layouts of Avery L7651 and L7160, which most sheets of these sizes share.
export const SIZES: LabelSize[] = [
  { key: 'small', name: '38 × 21 mm, 65 on an A4 sheet', width: 38.1, height: 21.2, columns: 5, rows: 13, top: 10.7, left: 4.75, gap: 2.5 },
  { key: 'medium', name: '63.5 × 38.1 mm, 21 on an A4 sheet', width: 63.5, height: 38.1, columns: 3, rows: 7, top: 15.15, left: 7.25, gap: 2.5 },
  { key: 'roll', name: '62 × 29 mm, on a roll', width: 62, height: 29, columns: 1, rows: 1, top: 0, left: 0, gap: 0, isRoll: true },
]

/** The text of a label: how large its title and its other lines are, in millimeters, and how many lines each can take. */
export function labelText(title: string, size: LabelSize) {
  const isSmall = size.height < 25
  const font = isSmall ? 2.4 : 3.2
  const titleFont = isSmall ? 2.9 : 4
  // Beside the code, which is as wide as the label is high, less the margin of 1.5 mm around both and between them.
  const room = size.width - (size.height - 3) - 4.5
  const titleLines = Math.min(Math.ceil(title.length / Math.floor(room / (titleFont * 0.66))), 3)
  // The first line after the title gets what is left, and the last one, the storage location, always has its own.
  const free = size.height - 3 - titleLines * titleFont * 1.25 - font * 1.25
  return { font, titleFont, titleLines, detailLines: Math.max(Math.min(Math.floor(free / (font * 1.25)), 2), 1) }
}

/** The labels in sheets of paper, each sheet as many as fit on it. On a roll, each label is a page of its own. */
export function sheets<T>(items: T[], size: LabelSize): T[][] {
  const perSheet = size.columns * size.rows
  const found: T[][] = []
  for (let start = 0; start < items.length; start += perSheet) found.push(items.slice(start, start + perSheet))
  return found
}
