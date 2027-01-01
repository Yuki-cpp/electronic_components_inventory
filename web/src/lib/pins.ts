/** The pin plan of a project: what each pin of its chips does. */
import type { DrawingText, DrawingView } from './types'

export interface Chip {
  line_id: number
  part_number: string
  description: string
  note: string
  pieces: number
  has_symbol: boolean
  /** Its pins come from its pin table when it has no symbol. */
  has_pin_table: boolean
  /** Why its symbol cannot be used. */
  problem: string
  pins: number
  planned: number
  warnings: number
}

export type Side = 'left' | 'right' | 'top' | 'bottom'

export interface PinPlace {
  view: number
  /** Where a wire would go. */
  tip: [number, number]
  /** Where the pin meets the body. */
  end: [number, number]
  side: Side
}

/** A pin as the symbol has it. */
export interface SymbolPin {
  number: string
  name: string
  type: string
  /** The functions that the symbol names for this pin, also those in its name, such as PB8/SCL. */
  can_be: string[]
  places: PinPlace[]
}

export interface Pin extends SymbolPin {
  /** More than one means that the pin is used twice. */
  functions: string[]
  /** It is in the plan, but not on the symbol. */
  is_missing: boolean
}

/** A pin in the editor of a symbol. */
export interface EditablePin extends SymbolPin {
  /** The functions without those in its name. These can be changed. */
  alternates: string[]
  /** What the file has, if that was changed. */
  original: { name: string; type: string; alternates: string[] } | null
  /** The agent that changed it, until the user has checked that. */
  agent: string
}

export interface SymbolPins {
  part_number: string
  /** Whose files they are. */
  source: string
  views: DrawingView[]
  pins: EditablePin[]
  types?: { key: string; label: string }[]
}

export interface PinCheck {
  pins: string[]
  text: string
  is_warning: boolean
}

export interface ChipPins {
  line_id: number
  part_number: string
  piece: number
  pieces: number
  problem: string
  views: DrawingView[]
  pins: Pin[]
  checks: PinCheck[]
}

/** The room beside the pins for what they do, in millimeters. It is always there, so that the drawing never jumps. */
export const LABEL_ROOM = 17
const LONGEST = 16
/** Between the tip of a pin and its label. */
export const LABEL_GAP = 0.8
/** Around what belongs to the chosen pin. */
const FRAME = 0.35
/** Between the frames of two pins beside each other, so that a frame does not touch the texts of the next pin. */
const APART = 0.15
/** How far a click counts inside the body, for a pin without a name. */
const INSIDE = 3

export const pinTitle = ({ name, number }: Pick<SymbolPin, 'name' | 'number'>) => (name && name !== number ? `${name} (pin ${number})` : `Pin ${number}`)

/** What a pin does, short enough to fit beside it. */
export function shortLabel(functions: string[]) {
  const text = functions.join(' + ')
  return text.length > LONGEST ? `${text.slice(0, LONGEST - 1)}…` : text
}

/** What a pin can be, short enough to fit beside it: the first function, and how many more there are. */
export function optionsLabel(options: string[]) {
  if (options.length < 2) return shortLabel(options)
  const more = ` +${options.length - 1}`
  const first = options[0]
  return `${first.length + more.length > LONGEST ? `${first.slice(0, LONGEST - 1 - more.length)}…` : first}${more}`
}

/** The functions in a typed or pasted text, such as "I2C1_SCL, TIM4_CH1". */
export const splitFunctions = (text: string) => text.split(/[,;\n\t]/).map((one) => one.trim()).filter(Boolean)

/** Adds functions to a list, each only once. */
export function addFunctions(functions: string[], added: string[]) {
  const known = new Map([...functions, ...added].reverse().map((one) => [one.toLowerCase(), one]))
  return [...known.values()].reverse()
}

/** The page where the pins of a part's symbol are changed. */
export const editPinsUrl = (id: string, more: { pin?: string; back?: string } = {}) => `/parts/pins?${new URLSearchParams({ id, ...more })}`
export const pinTableUrl = (id: string) => `/parts/pin-table?${new URLSearchParams({ id })}`

/** The numbers of the pins with a warning. */
export const pinsToCheck = (checks: PinCheck[]) => new Set(checks.filter((check) => check.is_warning).flatMap((check) => check.pins))

/** The view with room for labels on the sides that have pins. */
export function withRoom(view: DrawingView, sides: Set<Side>): DrawingView {
  const [x, y, width, height] = view.box
  const room = (side: Side) => (sides.has(side) ? LABEL_ROOM : 0)
  return {
    ...view,
    box: [x - room('left'), y - room('top'), width + room('left') + room('right'), height + room('top') + room('bottom')],
  }
}

type Corners = [left: number, top: number, right: number, bottom: number]

const toRect = ([left, top, right, bottom]: Corners) => ({ x: left, y: top, width: right - left, height: bottom - top })
const join = (boxes: Corners[]): Corners => [
  Math.min(...boxes.map(([left]) => left)),
  Math.min(...boxes.map(([, top]) => top)),
  Math.max(...boxes.map(([, , right]) => right)),
  Math.max(...boxes.map(([, , , bottom]) => bottom)),
]
const EMPTY: Corners = [Infinity, Infinity, -Infinity, -Infinity]
/** What a line of text reaches below its letters, as in an underscore, in parts of its size. */
const BELOW = 0.1
const DROP = { top: 1, middle: 0.5, bottom: 0 }

/** Where a text is on the drawing, given how long its letters are together. */
export function textBox({ x, y, size, angle, anchor, baseline }: DrawingText, length: number): Corners {
  const left = anchor === 'start' ? 0 : anchor === 'end' ? -length : -length / 2
  const bottom = DROP[baseline] * size
  const turn = (angle * Math.PI) / 180
  const corners = [[left, bottom - size], [left + length, bottom + BELOW * size]].map(([a, b]) => [
    x + a * Math.cos(turn) - b * Math.sin(turn),
    y + a * Math.sin(turn) + b * Math.cos(turn),
  ])
  return join(corners.map(([a, b]) => [a, b, a, b]))
}

/** The places in the list of texts that have the name and the number of a pin. */
export function textsOf({ tip, end, side }: PinPlace, texts: DrawingText[]) {
  const isSide = side === 'left' || side === 'right'
  const [along, across] = isSide ? [0, 1] : [1, 0]
  const inward = Math.sign(end[along] - tip[along]) || (side === 'left' || side === 'top' ? 1 : -1)
  const at = (text: DrawingText) => [text.x, text.y]
  const besideLine = (text: DrawingText) => Math.abs(at(text)[across] - tip[across]) < 0.4
  const from = (text: DrawingText) => (at(text)[along] - tip[along]) * inward
  const reach = Math.abs(end[along] - tip[along])
  const own = texts.flatMap((text, index) => ((text.style === 'name' || text.style === 'number') && besideLine(text) && from(text) > -0.01 ? [index] : []))
  // The name begins a bit inside the body. A name further in belongs to the pin on the other side.
  const names = own.filter((index) => texts[index].style === 'name').sort((a, b) => from(texts[a]) - from(texts[b]))
  const numbers = own.filter((index) => texts[index].style === 'number' && from(texts[index]) < reach + 0.01)
  return [...names.slice(0, 1).filter((index) => from(texts[index]) < reach + 3), ...numbers.slice(0, 1)]
}

/** The frame around a pin: its line, its name and number, and what it does. label is how long that text is, or 0.
 * It is never wider than its row, since the texts of the next pins begin there. */
export function pinFrame({ tip, end, side }: PinPlace, boxes: Corners[], label: number, labelSize: number, pitch: number) {
  const out = label ? LABEL_GAP + label : 0
  const half = label ? labelSize / 2 : 0
  const isSide = side === 'left' || side === 'right'
  const away = side === 'left' || side === 'top' ? -out : out
  const beside: Corners = isSide
    ? [Math.min(tip[0], tip[0] + away), tip[1] - half, Math.max(tip[0], tip[0] + away), tip[1] + half]
    : [tip[0] - half, Math.min(tip[1], tip[1] + away), tip[0] + half, Math.max(tip[1], tip[1] + away)]
  const [left, top, right, bottom] = join([beside, [end[0], end[1], end[0], end[1]], ...boxes])
  const inRow = (low: number, high: number) => {
    const middle = (low + high) / 2
    const half = Math.min((high - low) / 2 + FRAME, (pitch - APART) / 2)
    return [middle - half, middle + half]
  }
  const [x0, x1] = isSide ? [left - FRAME, right + FRAME] : inRow(left, right)
  const [y0, y1] = isSide ? inRow(top, bottom) : [top - FRAME, bottom + FRAME]
  return toRect([x0, y0, x1, y1])
}

/** Where a click or a finger counts for a pin: its row from the room for its label to the end of its name. */
export function pinArea({ tip, end, side }: PinPlace, pitch: number, boxes: Corners[] = []) {
  const half = pitch / 2
  const [left, top, right, bottom] = boxes.length ? join(boxes) : EMPTY
  const [x, y] = tip
  if (side === 'left') return toRect([x - LABEL_ROOM, y - half, Math.max(end[0] + INSIDE, right), y + half])
  if (side === 'right') return toRect([Math.min(end[0] - INSIDE, left), y - half, x + LABEL_ROOM, y + half])
  if (side === 'top') return toRect([x - half, y - LABEL_ROOM, x + half, Math.max(end[1] + INSIDE, bottom)])
  return toRect([x - half, Math.min(end[1] - INSIDE, top), x + half, y + LABEL_ROOM])
}

/** The smallest distance between two pins on the same side, at most the usual 2.54 mm. */
export function pitchOf(places: PinPlace[]) {
  let pitch = 2.54
  for (const side of ['left', 'right', 'top', 'bottom'] as const) {
    const axis = side === 'left' || side === 'right' ? 1 : 0
    const at = places
      .filter((place) => place.side === side)
      .map((place) => place.tip[axis])
      .sort((a, b) => a - b)
    at.forEach((value, index) => {
      const gap = value - at[index - 1]
      if (gap > 0.01) pitch = Math.min(pitch, gap)
    })
  }
  return pitch
}

export function findPins<Shown extends SymbolPin & { functions?: string[] }>(pins: Shown[], search: string) {
  const words = search.toLowerCase().split(/\s+/).filter(Boolean)
  return pins.filter((pin) => {
    const text = [pin.number, pin.name, ...(pin.functions ?? []), ...pin.can_be].join(' ').toLowerCase()
    return words.every((word) => text.includes(word))
  })
}

/** A pin of the pin table of a part, as its datasheet lists it. */
export interface TablePin {
  pin: string
  name: string
  type: string
  functions: string[]
  structure: string
  note: string
  agent: string
  source: string
  page: number | null
  is_checked: boolean
}

export interface PinTable {
  part_number: string
  pins: TablePin[]
  unchecked_by: string[]
  has_symbol: boolean
  types: { key: string; label: string }[]
}
