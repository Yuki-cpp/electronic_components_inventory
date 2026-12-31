/** The 3D tray of a project: where its pieces lie, and whether they fit on the board. All in millimeters, Y away from the viewer. */
import type { Part } from './types'

export interface Board {
  shape: 'rectangle' | 'round'
  width: number
  height: number
}

/** The middle of a piece on the board, and how far it is turned counterclockwise. */
export type Place = [x: number, y: number, turn: number]
export type Size = [width: number, depth: number, height: number]

export interface TrayLayout {
  board: Board | null
  /** Only the pieces that are on the board. */
  pieces: Record<string, Place>
  /** What the user typed for parts whose size is not known. */
  sizes: Record<string, Size>
}

export interface Package {
  name: string
  width: number
  depth: number
  height: number
  look: string
  pins: number
}

export interface TrayPart {
  key: string
  component: Part | null
  part_number: string
  description: string
  note: string
  quantity: number
  /** The project it comes from, for the parts of a project inside this one. */
  module: string | null
  footprint: { x: number; y: number; width: number; height: number } | null
  package: Package | null
}

export interface TrayData {
  name: string
  layout: TrayLayout
  parts: TrayPart[]
}

export interface Piece {
  key: string
  part: string
}

export interface Rect {
  x: number
  y: number
  width: number
  depth: number
  turn: number
}

/** More would make a phone stutter, and nobody places that many by hand. */
export const MOST_PIECES = 400
/** Between parts that the app places, and to the edge of the board. */
const GAP = 0.5
const EDGE = 1
export const GRID = 0.5
export const LARGEST_BOARD = 1000
export const SMALLEST_BOARD = 5

export const PRESETS: { name: string; board: Board }[] = [
  { name: '50 × 50 mm', board: { shape: 'rectangle', width: 50, height: 50 } },
  { name: '100 × 100 mm', board: { shape: 'rectangle', width: 100, height: 100 } },
  { name: 'Credit card', board: { shape: 'rectangle', width: 85.6, height: 54 } },
  { name: 'Arduino Uno', board: { shape: 'rectangle', width: 68.6, height: 53.4 } },
  { name: 'Raspberry Pi HAT', board: { shape: 'rectangle', width: 65, height: 56.5 } },
]

/** The pieces to show. With too many, each part keeps at least one, and the largest numbers are cut. */
export function listPieces(parts: { key: string; quantity: number }[], most = MOST_PIECES): Piece[] {
  let limit = most
  const total = () => parts.reduce((sum, { quantity }) => sum + Math.min(quantity, limit), 0)
  while (limit > 1 && total() > most) limit = Math.floor(limit * 0.8)
  return parts.flatMap(({ key, quantity }) =>
    Array.from({ length: Math.min(quantity, limit) }, (_, index) => ({ key: `${key}.${index}`, part: key })),
  )
}

/** A board for a start: with about three times the room of the parts, in steps of 5 mm. */
export function suggestBoard(sizes: Size[]): Board {
  const area = sizes.reduce((sum, [width, depth]) => sum + width * depth, 0)
  const longest = Math.max(0, ...sizes.flatMap(([width, depth]) => [width, depth]))
  const round = (value: number) => Math.min(LARGEST_BOARD, Math.max(20, Math.ceil(value / 5) * 5))
  const height = round(Math.sqrt((area * 3) / 1.4))
  return { shape: 'rectangle', width: round(Math.max(height * 1.4, longest + 4)), height }
}

// --- Rectangles ---

function corners({ x, y, width, depth, turn }: Rect): [number, number][] {
  const angle = (turn * Math.PI) / 180
  const [cosine, sine] = [Math.cos(angle), Math.sin(angle)]
  return [
    [-1, -1],
    [1, -1],
    [1, 1],
    [-1, 1],
  ].map(([a, b]) => {
    const [dx, dy] = [(a * width) / 2, (b * depth) / 2]
    return [x + dx * cosine - dy * sine, y + dx * sine + dy * cosine]
  })
}

/** Tells whether two rectangles cover each other. Ones that only touch do not. */
export function overlaps(a: Rect, b: Rect, gap = 0) {
  const reach = (Math.hypot(a.width, a.depth) + Math.hypot(b.width, b.depth)) / 2 + gap
  if (Math.hypot(a.x - b.x, a.y - b.y) >= reach) return false
  const [first, second] = [corners(a), corners(b)]
  // Apart if there is a direction, along the sides of either, in which there is room between them.
  return [a.turn, a.turn + 90, b.turn, b.turn + 90].every((turn) => {
    const [cosine, sine] = [Math.cos((turn * Math.PI) / 180), Math.sin((turn * Math.PI) / 180)]
    const along = (points: [number, number][]) => points.map(([x, y]) => x * cosine + y * sine)
    const [one, other] = [along(first), along(second)]
    const room = Math.max(Math.min(...other) - Math.max(...one), Math.min(...one) - Math.max(...other))
    return room < gap - 1e-6
  })
}

/** Tells whether a rectangle is all on the board, this far from its edge. */
export function isInside(rect: Rect, { shape, width, height }: Board, edge = 0) {
  return corners(rect).every(([x, y]) =>
    shape === 'round'
      ? Math.hypot(x, y) <= width / 2 - edge + 1e-6
      : Math.abs(x) <= width / 2 - edge + 1e-6 && Math.abs(y) <= height / 2 - edge + 1e-6,
  )
}

/** Tells whether any of it is over the board. */
export function touchesBoard(rect: Rect, { shape, width, height }: Board) {
  if (!overlaps(rect, { x: 0, y: 0, width, depth: height, turn: 0 })) return false
  if (shape === 'rectangle') return true
  // The point of the rectangle that is closest to the middle of the round board.
  const angle = (-rect.turn * Math.PI) / 180
  const x = -rect.x * Math.cos(angle) + rect.y * Math.sin(angle)
  const y = -rect.x * Math.sin(angle) - rect.y * Math.cos(angle)
  const past = (value: number, half: number) => Math.max(0, Math.abs(value) - half)
  return Math.hypot(past(x, rect.width / 2), past(y, rect.depth / 2)) < width / 2
}

export const snap = (value: number) => Math.round(value / GRID) * GRID

// --- Finding places ---

/** Returns the first free place on the board for a piece, from the far left corner on, or null. */
export function findPlace([width, depth]: Size, taken: Rect[], board: Board): Place | null {
  const [halfX, halfY] = [board.width / 2, board.height / 2]
  // Beside what is there already, or at the edge. The steps between help on a round board and beside turned parts.
  const steps = Array.from({ length: 13 }, (_, index) => index / 12)
  const lefts = [-halfX + EDGE, ...steps.map((step) => -halfX + EDGE + step * board.width)]
  const tops = [halfY - EDGE, ...steps.map((step) => halfY - EDGE - step * board.height)]
  for (const rect of taken) {
    const points = corners(rect)
    lefts.push(Math.max(...points.map(([x]) => x)) + GAP)
    tops.push(Math.min(...points.map(([, y]) => y)) - GAP)
  }
  lefts.sort((a, b) => a - b)
  tops.sort((a, b) => b - a)
  const turns: [number, number, number][] = [
    [width, depth, 0],
    [depth, width, 90],
  ]
  for (const top of tops) {
    for (const left of lefts) {
      for (const [across, down, turn] of turns) {
        // Rounded away from what is beside it.
        const x = Math.ceil((left + across / 2) * 20 - 1e-6) / 20
        const y = Math.floor((top - down / 2) * 20 + 1e-6) / 20
        const rect = { x, y, width, depth, turn }
        if (isInside(rect, board, EDGE - 0.06) && !taken.some((other) => overlaps(rect, other, GAP - 0.01))) return [x, y, turn]
      }
    }
  }
  return null
}

/** Finds places for the pieces that have none, the largest first. The others stay where they are. */
export function arrange(pieces: Piece[], sizes: Record<string, Size>, placed: Record<string, Place>, board: Board) {
  const taken = pieces.filter(({ key }) => placed[key]).map(({ key, part }) => toRect(placed[key], sizes[part]))
  const result = { ...placed }
  // Pieces of a size for which there was no room need not be tried again.
  const tooLarge = new Set<string>()
  let left = 0
  const waiting = pieces.filter(({ key }) => !placed[key])
  waiting.sort((a, b) => sizes[b.part][1] * sizes[b.part][0] - sizes[a.part][1] * sizes[a.part][0])
  for (const { key, part } of waiting) {
    const name = sizes[part].slice(0, 2).join()
    const place = tooLarge.has(name) ? null : findPlace(sizes[part], taken, board)
    if (place) {
      result[key] = place
      taken.push(toRect(place, sizes[part]))
    } else {
      tooLarge.add(name)
      left += 1
    }
  }
  return { pieces: result, left }
}

export const toRect = ([x, y, turn]: Place, [width, depth]: Size): Rect => ({ x, y, width, depth, turn })

export interface Verdict {
  placed: number
  overlapping: Set<string>
  overEdge: Set<string>
  /** The share of the board under parts, from 0. */
  covered: number
  /** The height of the tallest piece on the board. */
  tallest: number
}

/** Tells how the pieces on the board get along. */
export function judge(pieces: Piece[], sizes: Record<string, Size>, places: Record<string, Place>, board: Board): Verdict {
  const placed = pieces.filter(({ key }) => places[key])
  const rects = placed.map(({ key, part }) => toRect(places[key], sizes[part]))
  const overlapping = new Set<string>()
  const overEdge = new Set<string>()
  rects.forEach((rect, index) => {
    if (!isInside(rect, board)) overEdge.add(placed[index].key)
    for (let other = index + 1; other < rects.length; other += 1) {
      // Not for less than what rounding can cause.
      if (overlaps(rect, rects[other], -0.02)) overlapping.add(placed[index].key).add(placed[other].key)
    }
  })
  const area = board.shape === 'round' ? (Math.PI * board.width ** 2) / 4 : board.width * board.height
  return {
    placed: placed.length,
    overlapping,
    overEdge,
    covered: rects.reduce((sum, { width, depth }) => sum + width * depth, 0) / area,
    tallest: Math.max(0, ...placed.map(({ part }) => sizes[part][2])),
  }
}

// --- The tray ---

export interface Compartment {
  part: string
  /** The left and front edge. */
  x: number
  y: number
  width: number
  depth: number
}

export interface Tray {
  x: number
  y: number
  width: number
  depth: number
  /** The strip with the name in front of each compartment. */
  label: number
  compartments: Compartment[]
  /** Where each piece lies while it is not on the board. */
  slots: Record<string, Place>
}

/** Sorts the pieces into compartments, one for each part, in rows as wide as the board or more. In front of the board. */
export function buildTray(pieces: Piece[], sizes: Record<string, Size>, board: Board): Tray {
  const groups = new Map<string, Piece[]>()
  for (const piece of pieces) groups.set(piece.part, [...(groups.get(piece.part) ?? []), piece])
  const area = pieces.reduce((sum, { part }) => sum + (sizes[part][0] + 1.5) * (sizes[part][1] + 1.5), 0)
  const longest = Math.max(0, ...pieces.map(({ part }) => sizes[part][0]))
  const target = Math.max(board.width * 1.6, Math.sqrt(area * 6), longest + 8, 60)
  const label = Math.min(9, Math.max(2.4, target / 42))
  const wall = label * 0.35
  const cells = [...groups].map(([part, own]) => {
    const [width, depth] = sizes[part]
    const gap = Math.max(0.6, Math.min(width, depth) * 0.35)
    // About twice as wide as deep, but never wider than the tray.
    const most = Math.max(1, Math.floor((target - 2 * wall - gap) / (width + gap)))
    const wished = Math.ceil(Math.sqrt((own.length * 2 * (depth + gap)) / (width + gap)))
    const columns = Math.min(own.length, most, wished)
    const rows = Math.ceil(own.length / columns)
    return { part, own, gap, columns, rows, width: Math.max(columns * (width + gap) + gap, label * 5), depth: rows * (depth + gap) + gap }
  })
  cells.sort((a, b) => b.depth - a.depth)
  const rows: (typeof cells)[] = []
  let used = Infinity
  for (const cell of cells) {
    if (used + cell.width + wall > target) {
      rows.push([])
      used = wall
    }
    rows.at(-1)!.push(cell)
    used += cell.width + wall
  }
  const width = Math.max(target, ...rows.map((row) => row.reduce((sum, cell) => sum + cell.width + wall, wall)))
  const compartments: Compartment[] = []
  const slots: Record<string, Place> = {}
  const top = -board.height / 2 - Math.max(6, target * 0.06)
  let y = top - wall
  for (const row of rows) {
    const depth = Math.max(...row.map((cell) => cell.depth))
    // What is left over goes to all of them, so that the row is full.
    const extra = (width - wall - row.reduce((sum, cell) => sum + cell.width + wall, 0)) / row.length
    let x = -width / 2 + wall
    for (const cell of row) {
      const [partWidth, partDepth] = sizes[cell.part]
      const own = { part: cell.part, x, y: y - depth, width: cell.width + extra, depth }
      compartments.push(own)
      cell.own.forEach((piece, index) => {
        const column = index % cell.columns
        const line = Math.floor(index / cell.columns)
        slots[piece.key] = [
          own.x + own.width / 2 + (column - (cell.columns - 1) / 2) * (partWidth + cell.gap),
          own.y + depth / 2 - (line - (cell.rows - 1) / 2) * (partDepth + cell.gap),
          0,
        ]
      })
      x += own.width + wall
    }
    y -= depth + label + wall
  }
  return { x: -width / 2, y, width, depth: top - y, label, compartments, slots }
}

// --- How large a part is ---

export interface Measured {
  size: Size
  /** The middle of the model as it is placed on its footprint. */
  middle: [number, number]
}

export type SizeSource = 'footprint' | 'model' | 'typed' | 'package' | 'unknown'

const UNKNOWN: Size = [10, 10, 3]
/** Of a part whose footprint is known, but nothing else. */
const USUAL_HEIGHT = 1.5

/** Returns the room that a part takes. What was measured counts before what is usual. */
export function sizeOf({ footprint, package: known }: Pick<TrayPart, 'footprint' | 'package'>, typed?: Size, measured?: Measured) {
  if (footprint) {
    const height = measured?.size[2] ?? typed?.[2] ?? known?.height
    const size: Size = [footprint.width, footprint.height, height ?? USUAL_HEIGHT]
    return { size, source: 'footprint' as SizeSource, isHeightSure: height !== undefined }
  }
  if (measured) return { size: measured.size, source: 'model' as SizeSource, isHeightSure: true }
  if (typed) return { size: typed, source: 'typed' as SizeSource, isHeightSure: true }
  if (known) return { size: [known.width, known.depth, known.height] as Size, source: 'package' as SizeSource, isHeightSure: true }
  return { size: UNKNOWN, source: 'unknown' as SizeSource, isHeightSure: false }
}

export const showSize = (size: number[]) => `${size.map((value) => Number(value.toFixed(value < 10 ? 2 : 1))).join(' × ')} mm`
