/** The block diagram of a project: what the API sends, and where everything is drawn. */
import { useQuery } from '@tanstack/react-query'

import { request } from './api'
import type { RailKind } from './power'
import type { ProjectLine } from './types'

export type BlockKind = 'power' | 'controller' | 'sensor' | 'radio' | 'display' | 'input' | 'output' | 'storage' | 'connector' | 'other'
export type LinkKind = 'i2c' | 'spi' | 'uart' | 'power' | 'other'

export interface Block {
  id: number
  name: string
  kind: BlockKind
  x: number
  y: number
  parts: { line_id: number; quantity: number }[]
}

/** Drawn by the user, for no particular chips. */
export interface BlockLink {
  id: number
  from_block: number
  to_block: number
  kind: LinkKind
  label: string
}

/** A rail that no part of the project makes, such as a USB port that is not in its parts list. */
export interface Supply {
  /** That of the rail below zero, so that it is never the ID of a block. */
  id: number
  rail_id: number
  name: string
  kind: RailKind
  voltage_v: string
  max_current_a: string | null
  battery_mah: string | null
  /** Empty until the user moves it. */
  x: number | null
  y: number | null
}

/** A supply where it is drawn. */
export type PlacedSupply = Supply & { x: number; y: number; parts: [] }

/** What lines can be drawn to. */
export type Box = Pick<Block, 'id' | 'name' | 'x' | 'y' | 'parts'>

/** A rail that a part in one block makes and one in another block uses. Supplies without a part are blocks here too. */
export interface PowerLink {
  rail_id: number
  name: string
  voltage_v: string
  from_block: number
  to_block: number
}

/** A bus of the project with the chips on it. The connection check keeps these. */
export interface Connection {
  id: number
  name: string
  kind: 'i2c' | 'spi' | 'uart' | 'other'
  parts: { line_id: number; piece: number; part_number: string; role: string }[]
  checks: { level: 'problem' | 'warning' | 'unknown'; text: string }[]
}

export interface Diagram {
  blocks: Block[]
  links: BlockLink[]
  power: PowerLink[]
  supplies: Supply[]
}

export const LINK_KINDS: Record<LinkKind, string> = { i2c: 'I²C', spi: 'SPI', uart: 'UART', power: 'Power', other: 'Something else' }
/** What a line can be that joins chips, and is checked. */
export const BUS_KINDS: LinkKind[] = ['i2c', 'spi', 'uart']

export const GRID = 20
export const WIDTH = 220
export const HEADER = 48
export const ROW = 28
const EDGE = 8
/** How many parts a block shows. The panel has all of them. */
export const SHOWN = 5
export const MAX_PLACE = 4000

export const diagramKey = (project: string) => ['project', project, 'blocks']

export const useDiagram = (project: string) =>
  useQuery({
    queryKey: diagramKey(project),
    queryFn: () => request<Diagram>(`projects/${encodeURIComponent(project)}/blocks`),
    placeholderData: (old, query) => (query?.queryKey[1] === project ? old : undefined),
  })

export const useConnections = (project: string) =>
  useQuery({
    queryKey: ['project', project, 'connections'],
    queryFn: () => request<{ connections: Connection[] }>(`projects/${encodeURIComponent(project)}/connections`),
  })

export const heightOf = ({ parts }: Pick<Block, 'parts'>) =>
  HEADER + EDGE + ROW * Math.max(1, parts.length > SHOWN ? SHOWN + 1 : parts.length)

/** On the grid, and inside of the drawing. */
export const snap = (place: number) => Math.min(MAX_PLACE, Math.max(0, Math.round(place / GRID) * GRID))

export type BlockState = 'empty' | 'ready' | 'short'

/** Whether the stock is enough for all parts of a block, for as many units as the lines are for. */
export function stateOf(block: Block, lines: Map<number, ProjectLine>): BlockState {
  const found = block.parts.flatMap(({ line_id }) => lines.get(line_id) ?? [])
  if (!found.length) return 'empty'
  return found.some(({ missing }) => missing) ? 'short' : 'ready'
}

/** The lines with pieces that are in no block, and how many those are. */
export function leftOver(lines: ProjectLine[], blocks: Block[]) {
  const placed = new Map<number, number>()
  for (const { line_id, quantity } of blocks.flatMap(({ parts }) => parts)) placed.set(line_id, (placed.get(line_id) ?? 0) + quantity)
  return lines.map((line) => ({ line, quantity: line.quantity - (placed.get(line.id) ?? 0) })).filter(({ quantity }) => quantity > 0)
}

/** The first place of a grid where a new block covers no other. */
export function freeSpot(blocks: Box[]) {
  for (let y = 40; y < MAX_PLACE; y += 220) {
    for (let x = 40; x < 1000; x += 300) {
      const isFree = blocks.every((block) => x + WIDTH + GRID <= block.x || block.x + WIDTH + GRID <= x || y + 120 <= block.y || block.y + heightOf(block) + GRID <= y)
      if (isFree) return { x, y }
    }
  }
  return { x: 40, y: 40 }
}

/**
 * Puts each supply that was not moved yet at the left, in the first place where it covers nothing. It goes further right
 * only where its wires would otherwise run behind another block, as if they went to that one.
 */
export function placeSupplies(supplies: Supply[], blocks: Block[], power: PowerLink[] = []): PlacedSupply[] {
  const isMoved = (supply: Supply): supply is Supply & { x: number; y: number } => supply.x !== null && supply.y !== null
  const taken: Box[] = [...blocks, ...supplies.filter(isMoved).map((supply) => ({ ...supply, parts: [] }))]
  return supplies.map((supply) => {
    if (isMoved(supply)) return { ...supply, parts: [] }
    const at = (x: number, y: number) => ({ ...supply, x, y, parts: [] as [] })
    const fed = taken.filter((box) => power.some(({ from_block, to_block }) => from_block === supply.id && to_block === box.id))
    const countHidden = (placed: Box) =>
      fed.reduce((sum, to) => sum + taken.filter((box) => box.id !== to.id && CURVE_STEPS.map(curveBetween(placed, to).along).some((spot) => isOn(box, spot, 0, 0))).length, 0)
    const bottom = Math.max(0, ...taken.map((box) => box.y + heightOf(box))) + 2 * GRID
    let best: { placed: PlacedSupply; hidden: number } | undefined
    for (let x = 2 * GRID; x < 1000 && best?.hidden !== 0; x += 300) {
      for (let y = 2 * GRID; y <= bottom && best?.hidden !== 0; y += GRID) {
        const placed = at(x, y)
        if (taken.some((box) => x < box.x + WIDTH + GRID && box.x < x + WIDTH + GRID && y < box.y + heightOf(box) + GRID && box.y < y + heightOf(placed) + GRID)) continue
        const hidden = countHidden(placed)
        if (!best || hidden < best.hidden) best = { placed, hidden }
      }
    }
    const placed = best?.placed ?? at(2 * GRID, 2 * GRID)
    taken.push(placed)
    return placed
  })
}

/** How large the drawing must be to show every block, with room to drag one further. */
export function extent(blocks: Box[]) {
  return {
    width: Math.max(0, ...blocks.map(({ x }) => x + WIDTH)) + 40,
    height: Math.max(0, ...blocks.map((block) => block.y + heightOf(block))) + 40,
  }
}

export interface Wire {
  key: string
  from: number
  to: number
  kind: LinkKind
  label: string
  /** The line that the user drew, if it is one. */
  link?: BlockLink
  rail?: PowerLink
  bus?: Connection
}

const isBetween = (wire: Wire, { from_block, to_block }: BlockLink) =>
  (wire.from === from_block && wire.to === to_block) || (wire.from === to_block && wire.to === from_block)

/** What the connection check found wrong, without what it does not know yet. */
export const problemsOf = (wire: Wire) => wire.bus?.checks.filter(({ level }) => level !== 'unknown') ?? []

/** The worst of them, which gives the wire its color. */
export const levelOf = (wire: Wire) => {
  const found = problemsOf(wire)
  return found.some(({ level }) => level === 'problem') ? 'problem' : found.length ? 'warning' : null
}

/** The block that a piece of a line is in. The blocks take the pieces in the order they were made. */
export function blockOf(blocks: Block[], line: number, piece: number) {
  let last = 0
  for (const { id, parts } of blocks) {
    last += parts.find(({ line_id }) => line_id === line)?.quantity ?? 0
    if (piece <= last) return id
  }
  return null
}

/** A bus is drawn from the block of its controller to each other block with a chip on it. */
function busWires(connections: Connection[], blocks: Block[]): Wire[] {
  return connections.flatMap((bus) => {
    const placed = bus.parts.flatMap(({ line_id, piece, role }) => {
      const block = blockOf(blocks, line_id, piece)
      return block === null ? [] : [{ block, role }]
    })
    const hub = (placed.find(({ role }) => role === 'controller') ?? placed[0])?.block
    const others = new Set(placed.map(({ block }) => block).filter((block) => block !== hub))
    return [...others].map((to): Wire => ({ key: `bus ${bus.id} ${hub} ${to}`, from: hub!, to, kind: bus.kind, label: bus.name || LINK_KINDS[bus.kind], bus }))
  })
}

/** Everything to draw between blocks. A line that was only planned makes way for the real one of its kind. */
export function listWires(diagram: Diagram, connections: Connection[] = []): Wire[] {
  const power = diagram.power.map((rail): Wire => ({
    key: `power ${rail.rail_id} ${rail.from_block} ${rail.to_block}`,
    from: rail.from_block,
    to: rail.to_block,
    kind: 'power',
    label: rail.name,
    rail,
  }))
  const real = [...power, ...busWires(connections, diagram.blocks)]
  const planned = diagram.links
    .filter((link) => !real.some((wire) => wire.kind === link.kind && isBetween(wire, link)))
    .map((link): Wire => ({ key: `link ${link.id}`, from: link.from_block, to: link.to_block, kind: link.kind, label: link.label || (link.kind === 'other' ? '' : LINK_KINDS[link.kind]), link }))
  return [...real, ...planned]
}

export interface PlacedWire extends Wire {
  path: string
  x: number
  y: number
}

interface Spot {
  x: number
  y: number
}

const CURVE_STEPS = Array.from({ length: 21 }, (_, step) => step / 20)

/** Whether a spot is on a block, or as near to it as the margins. */
const isOn = (box: Box, { x, y }: Spot, marginX: number, marginY: number) =>
  x >= box.x - marginX && x <= box.x + WIDTH + marginX && y >= box.y - marginY && y <= box.y + heightOf(box) + marginY

/** The curve from the side of one block that faces the other. */
function curveBetween(a: Box, b: Box, shift = 0) {
  const [heightA, heightB] = [heightOf(a), heightOf(b)]
  const across = b.x - a.x
  const down = b.y + heightB / 2 - (a.y + heightA / 2)
  // Beside each other, unless there is only room above or below.
  const isBeside = Math.abs(across) >= WIDTH || Math.abs(down) < (heightA + heightB) / 2
  const [x1, y1, x2, y2] = isBeside
    ? [across > 0 ? a.x + WIDTH : a.x, a.y + heightA / 2 + shift, across > 0 ? b.x : b.x + WIDTH, b.y + heightB / 2 + shift]
    : [a.x + WIDTH / 2 + shift * 3, down > 0 ? a.y + heightA : a.y, b.x + WIDTH / 2 + shift * 3, down > 0 ? b.y : b.y + heightB]
  const bend = Math.max(30, (isBeside ? Math.abs(x2 - x1) : Math.abs(y2 - y1)) / 2)
  const sign = (isBeside ? across : down) > 0 ? 1 : -1
  const [cx1, cy1, cx2, cy2] = isBeside ? [x1 + sign * bend, y1, x2 - sign * bend, y2] : [x1, y1 + sign * bend, x2, y2 - sign * bend]
  const along = (t: number): Spot => ({
    x: (1 - t) ** 3 * x1 + 3 * (1 - t) ** 2 * t * cx1 + 3 * (1 - t) * t ** 2 * cx2 + t ** 3 * x2,
    y: (1 - t) ** 3 * y1 + 3 * (1 - t) ** 2 * t * cy1 + 3 * (1 - t) * t ** 2 * cy2 + t ** 3 * y2,
  })
  return { path: `M${x1} ${y1}C${cx1} ${cy1} ${cx2} ${cy2} ${x2} ${y2}`, along }
}

/** Gives each wire its curve, from the side of one block that faces the other. Wires between the same blocks lie side by side. */
export function placeWires(wires: Wire[], blocks: Box[]): PlacedWire[] {
  const known = new Map(blocks.map((block) => [block.id, block]))
  const groups = new Map<string, Wire[]>()
  for (const wire of wires) {
    if (!known.has(wire.from) || !known.has(wire.to)) continue
    const key = [wire.from, wire.to].toSorted((a, b) => a - b).join(' ')
    groups.set(key, [...(groups.get(key) ?? []), wire])
  }
  return [...groups.values()].flatMap((group) =>
    group.map((wire, index) => {
      const [a, b] = [known.get(wire.from)!, known.get(wire.to)!]
      const { path, along } = curveBetween(a, b, (index - (group.length - 1) / 2) * 26)
      // The label goes in the middle, or where no block covers it.
      const spots = [0.5, 0.4, 0.6, 0.3, 0.7, 0.2, 0.8, 0.12, 0.88].map(along)
      const isFree = (spot: Spot) => !blocks.some((block) => isOn(block, spot, 15, 12))
      return { ...wire, path, ...(spots.find(isFree) ?? spots[0]) }
    }),
  )
}

export interface Chip {
  key: string
  line_id: number
  piece: number
  name: string
  block: BlockKind
  /** Resistors and the like are listed last, because a bus seldom goes to one. */
  isChip: boolean
}

const PASSIVE = new Set(['Resistors', 'Capacitors', 'Inductors', 'LEDs', 'Diodes'])
/** More pieces of one line than this are not chips to choose from. */
const MAX_PIECES = 16

/** The pieces in a block that a line can join, chips first. */
export function chipsOf(block: Block, blocks: Block[], lines: Map<number, ProjectLine>): Chip[] {
  const before = blocks.slice(0, blocks.findIndex(({ id }) => id === block.id))
  const chips = block.parts.flatMap(({ line_id, quantity }) => {
    const line = lines.get(line_id)
    if (!line) return []
    const first = before.flatMap(({ parts }) => parts).reduce((sum, part) => sum + (part.line_id === line_id ? part.quantity : 0), 1)
    return Array.from({ length: Math.min(quantity, MAX_PIECES) }, (_, index): Chip => {
      const piece = first + index
      const isChip = !PASSIVE.has(line.component?.component_type ?? '')
      return { key: `${line_id} ${piece}`, line_id, piece, name: line.quantity > 1 ? `${line.part_number} (${piece})` : line.part_number, block: block.kind, isChip }
    })
  })
  return chips.toSorted((a, b) => Number(b.isChip) - Number(a.isChip))
}

export interface ConnectionPlan {
  name: string
  /** The bus that one of the chips is on already. */
  join?: Connection
  isDone: boolean
  /** The chips to add to it, or those of a new one. */
  parts: { line_id: number; piece: number; role: string }[]
}

/** What to send so that two chips are connected. One more chip on a bus joins it, but UART only ever has two. */
export function planConnection(connections: Connection[], kind: LinkKind, name: string, chips: [Chip, Chip]): ConnectionPlan {
  const isOn = (bus: Connection, chip: Chip) => bus.parts.some(({ line_id, piece }) => line_id === chip.line_id && piece === chip.piece)
  const same = connections.filter((bus) => bus.kind === kind && (!name || bus.name === name))
  const both = same.find((bus) => chips.every((chip) => isOn(bus, chip)))
  if (both) return { name, join: both, isDone: true, parts: [] }
  const isBus = kind === 'i2c' || kind === 'spi'
  const controller = Math.max(0, chips.findIndex(({ block }) => block === 'controller'))
  const parts = chips.map((chip, index) => ({ line_id: chip.line_id, piece: chip.piece, role: !isBus ? 'both' : index === controller ? 'controller' : 'device' }))
  const join = isBus ? same.find((bus) => chips.some((chip) => isOn(bus, chip))) : undefined
  if (join) {
    const hasController = join.parts.some(({ role }) => role === 'controller')
    const missing = parts.filter((_, index) => !isOn(join, chips[index]))
    return { name, join, isDone: false, parts: missing.map((part) => (hasController ? { ...part, role: 'device' } : part)) }
  }
  return { name, isDone: false, parts }
}
