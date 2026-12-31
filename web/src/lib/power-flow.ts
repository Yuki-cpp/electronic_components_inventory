/** Where the power of a project goes, and how to lay it out as a flow diagram from left to right. */
import { useQuery } from '@tanstack/react-query'

import { request } from '@/lib/api'

export type FlowMode = 'active' | 'average'

export interface FlowNode {
  id: string
  kind: 'source' | 'rail' | 'part' | 'heat'
  label: string
  /** The part that makes a rail. */
  detail: string | null
  voltage_v: number | null
  current_a: number | null
  power_w: number
  rail_id?: number
  line_id?: number
}

export interface FlowLink {
  source: string
  target: string
  power_w: number
  current_a: number | null
}

export interface PowerFlow {
  mode: FlowMode
  nodes: FlowNode[]
  links: FlowLink[]
  total_w: number
  delivered_w: number
  heat_w: number
  efficiency_percent: number | null
  problem: string | null
}

export const usePowerFlow = (project: string, mode: FlowMode) =>
  useQuery({
    queryKey: ['project', project, 'power', 'flow', mode],
    queryFn: ({ signal }) => request<PowerFlow>(`projects/${encodeURIComponent(project)}/power/flow`, { query: { mode }, signal }),
  })

export interface PlacedNode extends FlowNode {
  column: number
  /** Whether its label is beside it, which only the parts and the heat at the right have. */
  isLast: boolean
  x: number
  y: number
  height: number
  /** The space it takes with its label, which is never less than the label needs. */
  slot: number
  /** Its place among the rails, for its color. Parts and heat have none. */
  colorIndex: number | null
}

export interface PlacedLink extends FlowLink {
  width: number
  /** Where it leaves its source and where it reaches its target, at the top of the band. */
  y0: number
  y1: number
  x0: number
  x1: number
  /** Where it passes the columns between its two ends, at the top of the band, so that it goes around their nodes. */
  through: { x: number; y: number }[]
  colorIndex: number | null
}

export interface FlowLayout {
  width: number
  height: number
  nodes: PlacedNode[]
  links: PlacedLink[]
}

export const NODE_WIDTH = 14
// A label has two lines: the name and the figures.
export const LABEL_HEIGHT = 34
// The one line above a source or a rail.
export const LABEL_ABOVE = 18
const GAP = 10
// Room for the labels of the last column, which are to the right of it.
export const LABEL_ROOM = 190
const MIN_BAND = 1.5

/** Places the nodes in columns, the sources first and the parts and the heat last, with bands as wide as their watts. */
export function layoutFlow(flow: Pick<PowerFlow, 'nodes' | 'links'>, width: number): FlowLayout {
  const byId = new Map(flow.nodes.map((node) => [node.id, node]))
  const links = flow.links.filter(({ source, target }) => byId.has(source) && byId.has(target))
  // A rail is one column after the rail that feeds it.
  const feeder = new Map<string, string>()
  for (const { source, target } of links) if (byId.get(target)!.kind === 'rail') feeder.set(target, source)
  const depth = (id: string, seen = 0): number => {
    const above = feeder.get(id)
    return above === undefined || seen > flow.nodes.length ? 0 : depth(above, seen + 1) + 1
  }
  const railNodes = flow.nodes.filter(({ kind }) => kind === 'source' || kind === 'rail')
  const last = Math.max(0, ...railNodes.map(({ id }) => depth(id))) + 1
  const columnOf = (node: FlowNode) => (node.kind === 'part' || node.kind === 'heat' ? last : depth(node.id))
  const colors = new Map(railNodes.map(({ id }, index) => [id, index]))
  // What a node passes on, or takes in, whichever is more.
  const value = (node: FlowNode) => {
    const out = links.filter(({ source }) => source === node.id).reduce((sum, { power_w }) => sum + power_w, 0)
    const into = links.filter(({ target }) => target === node.id).reduce((sum, { power_w }) => sum + power_w, 0)
    return Math.max(out, into, node.power_w)
  }
  const columns: FlowNode[][] = Array.from({ length: last + 1 }, () => [])
  for (const node of flow.nodes) columns[columnOf(node)].push(node)
  const columnTotals = columns.map((nodes) => nodes.reduce((sum, node) => sum + value(node), 0))
  const most = Math.max(...columnTotals, 0)
  const count = Math.max(...columns.map((nodes) => nodes.length), 1)
  // So that the busiest column fits in a height that suits the number of nodes.
  const usable = Math.min(Math.max(count * 40, 200), 520)
  const scale = most > 0 ? usable / most : 0
  const step = last > 0 ? Math.max(width - NODE_WIDTH - LABEL_ROOM, 120) / last : 0
  const placed = new Map<string, PlacedNode>()
  // A band that skips a column gets a place of its own there, above the nodes, or below them when it goes to the heat.
  const bandOf = (row: FlowLink) => Math.max(row.power_w * scale, MIN_BAND)
  const key = ({ source, target }: FlowLink) => `${source}>${target}`
  const through = new Map(links.map((row) => [key(row), [] as { x: number; y: number }[]]))
  const passing = (column: number) =>
    links.filter((row) => columnOf(byId.get(row.source)!) < column && column < columnOf(byId.get(row.target)!))
  let height = 0
  columns.forEach((nodes, column) => {
    // Parts sit where the band from the rail that feeds them arrives, so that few bands cross. The heat comes last.
    const order = (node: FlowNode) => {
      if (node.kind === 'heat') return Number.MAX_SAFE_INTEGER
      const from = links.find(({ target }) => target === node.id)
      return from ? (through.get(key(from))!.at(-1)?.y ?? placed.get(from.source)!.y) : 0
    }
    const sorted = column === 0 ? nodes : [...nodes].sort((a, b) => order(a) - order(b) || value(b) - value(a))
    let y = 0
    const from = (row: FlowLink) => through.get(key(row))!.at(-1)?.y ?? placed.get(row.source)!.y
    const skipping = passing(column).sort((a, b) => from(a) - from(b) || b.power_w - a.power_w)
    const pass = (row: FlowLink) => {
      through.get(key(row))!.push({ x: column * step, y })
      y += bandOf(row) + GAP
    }
    skipping.filter(({ target }) => target !== 'heat').forEach(pass)
    for (const node of sorted) {
      const size = Math.max(value(node) * scale, 3)
      // In the last column the label is beside the node. Elsewhere it is above it, out of the way of the bands.
      const isLast = column === last
      const above = isLast ? 0 : LABEL_ABOVE
      const slot = isLast ? Math.max(size, LABEL_HEIGHT) : size + above
      placed.set(node.id, {
        ...node,
        column,
        x: column * step,
        // A thin node at the right sits in the middle of the room that its label needs, so that the label fits there.
        y: y + above + (isLast ? (slot - size) / 2 : 0),
        height: size,
        slot,
        isLast,
        colorIndex: node.kind === 'source' || node.kind === 'rail' ? (colors.get(node.id) ?? null) : null,
      })
      y += slot + GAP
    }
    skipping.filter(({ target }) => target === 'heat').forEach(pass)
    height = Math.max(height, y - GAP)
  })
  // The bands leave and reach each node in the order of what is at their other end, so that they do not cross there.
  const placedLinks: PlacedLink[] = []
  const outOffset = new Map<string, number>()
  const inOffset = new Map<string, number>()
  // What a band heads for first after its source, and where it comes from last before its target.
  const next = (row: FlowLink) => through.get(key(row))![0]?.y ?? placed.get(row.target)!.y
  const previous = (row: FlowLink) => through.get(key(row))!.at(-1)?.y ?? placed.get(row.source)!.y
  const sorted = [...links].sort((a, b) => next(a) - next(b))
  for (const row of sorted) {
    const source = placed.get(row.source)!
    const band = bandOf(row)
    const out = outOffset.get(row.source) ?? 0
    outOffset.set(row.source, out + band)
    placedLinks.push({
      ...row,
      width: band,
      y0: source.y + out,
      y1: 0,
      x0: source.x + NODE_WIDTH,
      x1: placed.get(row.target)!.x,
      through: through.get(key(row))!,
      colorIndex: row.target === 'heat' ? null : source.colorIndex,
    })
  }
  for (const row of [...placedLinks].sort((a, b) => previous(a) - previous(b) || a.y0 - b.y0)) {
    const target = placed.get(row.target)!
    const into = inOffset.get(row.target) ?? 0
    inOffset.set(row.target, into + row.width)
    row.y1 = target.y + into
  }
  return { width: last * step + NODE_WIDTH + LABEL_ROOM, height: Math.max(height, LABEL_HEIGHT), nodes: [...placed.values()], links: placedLinks }
}

/** The text that fits in a width, with an ellipsis where it is cut. A character of the labels is about 6.6 pixels wide. */
export function fitText(text: string, width: number) {
  const most = Math.max(Math.floor(width / 6.6), 4)
  return text.length <= most ? text : `${text.slice(0, most - 1)}…`
}

/** The room for the label of a node: beside it at the right, or above it up to the next column. */
export function labelRoom(layout: Pick<FlowLayout, 'nodes'>, node: PlacedNode) {
  if (node.isLast) return LABEL_ROOM - NODE_WIDTH - 10
  const next = Math.min(...layout.nodes.filter(({ column }) => column > node.column).map(({ x }) => x))
  return (Number.isFinite(next) ? next : node.x + LABEL_ROOM) - node.x - 8
}

/** The outline of a band, from the right edge of its source to the left edge of its target, around the nodes between. */
export function bandPath({ x0, x1, y0, y1, width, through = [] }: Pick<PlacedLink, 'x0' | 'x1' | 'y0' | 'y1' | 'width'> & { through?: PlacedLink['through'] }) {
  // The top edge, as pairs of where a curve starts and where it ends, with a straight piece across each column it passes.
  const points: [number, number][] = [[x0, y0]]
  for (const { x, y } of through) points.push([x, y], [x + NODE_WIDTH, y])
  points.push([x1, y1])
  const edge = (from: [number, number][], shift: number) => {
    const parts: string[] = []
    for (let index = 1; index < from.length; index++) {
      const [ax, ay] = from[index - 1]
      const [bx, by] = from[index]
      if (ay === by && Math.abs(bx - ax) <= NODE_WIDTH) parts.push(`L${bx},${by + shift}`)
      else {
        const middle = (ax + bx) / 2
        parts.push(`C${middle},${ay + shift} ${middle},${by + shift} ${bx},${by + shift}`)
      }
    }
    return parts
  }
  const back = [...points].reverse()
  return [`M${x0},${y0}`, ...edge(points, 0), `L${x1},${y1 + width}`, ...edge(back, width), 'Z'].join(' ')
}
