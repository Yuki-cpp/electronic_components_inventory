/** The pin plan of a project: what each pin of its chips does. */
import type { DrawingView } from './types'

export interface Chip {
  line_id: number
  part_number: string
  description: string
  note: string
  pieces: number
  has_symbol: boolean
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

export interface Pin {
  number: string
  name: string
  type: string
  /** The functions that the symbol names for this pin. */
  can_be: string[]
  /** More than one means that the pin is used twice. */
  functions: string[]
  places: PinPlace[]
  /** It is in the plan, but not on the symbol. */
  is_missing: boolean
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

export const pinTitle = ({ name, number }: Pick<Pin, 'name' | 'number'>) => (name && name !== number ? `${name} (pin ${number})` : `Pin ${number}`)

/** What a pin does, short enough to fit beside it. */
export function shortLabel(functions: string[]) {
  const text = functions.join(' + ')
  return text.length > LONGEST ? `${text.slice(0, LONGEST - 1)}…` : text
}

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

/** Where the pin's area for clicks is: from its label to a bit inside the body, where its name is. */
export function pinArea({ tip, end, side }: PinPlace, pitch: number) {
  const inside = 6
  const half = pitch / 2
  if (side === 'left') return { x: tip[0] - LABEL_ROOM, y: tip[1] - half, width: LABEL_ROOM + end[0] - tip[0] + inside, height: pitch }
  if (side === 'right') return { x: end[0] - inside, y: tip[1] - half, width: LABEL_ROOM + tip[0] - end[0] + inside, height: pitch }
  if (side === 'top') return { x: tip[0] - half, y: tip[1] - LABEL_ROOM, width: pitch, height: LABEL_ROOM + end[1] - tip[1] + inside }
  return { x: tip[0] - half, y: end[1] - inside, width: pitch, height: LABEL_ROOM + tip[1] - end[1] + inside }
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

export function findPins(pins: Pin[], search: string) {
  const words = search.toLowerCase().split(/\s+/).filter(Boolean)
  return pins.filter((pin) => {
    const text = [pin.number, pin.name, ...pin.functions, ...pin.can_be].join(' ').toLowerCase()
    return words.every((word) => text.includes(word))
  })
}
