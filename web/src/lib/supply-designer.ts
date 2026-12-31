/** The supply designer: what it is asked, what it answers, and how a design is laid out as a tree from left to right. */
import { currentInput } from '@/lib/power'

/** The fields of the power source, as they are typed. */
export interface SourceForm {
  /** Which of the choices it started from. */
  choice: string
  name: string
  voltage: string
  lowest: string
  highest: string
  max_current: string
  battery: string
  usable: string
  /** The part of the inventory that gives the power, or the rail that the project has already. */
  component_id: string | null
  rail_id: number | null
}

/** An input of a part, or a rail that only passes this one on. */
export interface Use {
  line_id?: number
  input?: string
  rail_id?: number
  name: string
  current_a: number
  /** It is on no rail yet, so its voltage is a suggestion. */
  is_new?: boolean
}

export interface NeedForm {
  /** Tells the rows apart while they are edited. */
  id: number
  voltage: string
  current: string
  average: string
  uses: Use[]
}

export interface Preset {
  key: string
  name: string
  voltage: string
  lowest: string
  highest: string
  max_current?: string
  battery?: string
}

export interface OwnSource {
  component_id: string
  description: string
  quantity: number
  voltage_v: string
  max_current_a: string | null
  battery_mah: string | null
}

export interface SavedNeed {
  voltage_v: string
  current_a: number
  average_a: number
  uses: Use[]
}

export interface ProjectSource {
  rail_id: number
  name: string
  part: string | null
  voltage_v: string
  max_current_a: string | null
  battery_mah: string | null
  usable_percent: string | null
  replaces: string[]
  needs: SavedNeed[]
}

export interface Start {
  presets: Preset[]
  own_sources: OwnSource[]
  max_needs: number
  project: { id: number; name: string; sources: ProjectSource[]; needs: SavedNeed[]; unknown: string[]; problem: string | null } | null
}

export type Goal = 'balanced' | 'cool' | 'battery' | 'own' | 'linear' | 'quiet'

export interface DesignRegulator {
  part_number: string
  description: string
  component_id: string | null
  module_id: number | null
  topology: 'linear' | 'buck' | 'boost' | 'buck-boost'
  efficiency_percent: number | null
  is_guess: boolean
  own_current_a: number
  is_own: boolean
  stock: number | null
  location: string | null
}

/** One voltage of a design, with the regulator that makes it. */
export interface DesignRail {
  node: number
  /** Which of the needs it is, or none for a voltage in between. */
  need: number | null
  /** The node that feeds it, or none for the source. */
  fed_by: number | null
  voltage_v: number
  current_a: number
  limit_a: number | null
  percent: number | null
  heat_w: number
  is_hot?: boolean
  notes: string[]
  /** None for what is straight on the source. */
  regulator: DesignRegulator | null
}

export interface Design {
  key: string
  goals: Goal[]
  rails: DesignRail[]
  source_current_a: number
  source_average_a: number
  source_power_w: number
  heat_w: number
  efficiency_percent: number | null
  battery_hours: number | null
  to_buy: { part_number: string; quantity: number }[]
  own: number
  is_over: boolean
  notes: string[]
}

export interface Designs {
  designs: Design[]
  problems: string[]
  incomplete: string[]
  goals: Record<Goal, { label: string; text: string }>
  source: { voltage_v: number; min_v: number; max_v: number }
}

export interface DesignPrices {
  designs: Record<string, { total: string; missing: string[] }>
  parts: Record<string, { unit: string; supplier: string; url: string }>
  cheapest: string[]
  problem: string
}

export const TOPOLOGIES = { linear: 'Linear regulator', buck: 'Buck converter', boost: 'Boost converter', 'buck-boost': 'Buck-boost converter' }

export const volts = (value: number | string) => `${Number(Number(value).toPrecision(6))} V`

/** A current as it is typed, with four digits, which is more than anyone knows it by. */
const current = (amperes: number) => currentInput(String(Number(amperes.toPrecision(4))))

export const toNeeds = (needs: SavedNeed[]): NeedForm[] =>
  needs.map((need, id) => ({
    id,
    voltage: volts(need.voltage_v),
    current: current(need.current_a),
    average: need.average_a < need.current_a * 0.999 ? current(need.average_a) : '',
    uses: need.uses,
  }))

const EMPTY = { choice: '', name: '', voltage: '', lowest: '', highest: '', max_current: '', battery: '', usable: '', component_id: null, rail_id: null }

export const fromPreset = (preset: Preset): SourceForm => ({
  ...EMPTY,
  choice: `preset:${preset.key}`,
  name: preset.name,
  voltage: `${preset.voltage} V`,
  lowest: `${preset.lowest} V`,
  highest: `${preset.highest} V`,
  max_current: preset.max_current ?? '',
  battery: preset.battery ? `${preset.battery} mAh` : '',
})

export const fromPart = (part: OwnSource): SourceForm => ({
  ...EMPTY,
  choice: `part:${part.component_id}`,
  name: part.component_id.slice(0, 40),
  component_id: part.component_id,
  voltage: volts(part.voltage_v),
  max_current: currentInput(part.max_current_a),
  battery: part.battery_mah ? `${Number(part.battery_mah)} mAh` : '',
})

export const fromRail = (rail: ProjectSource): SourceForm => ({
  ...EMPTY,
  choice: `rail:${rail.rail_id}`,
  name: rail.name,
  rail_id: rail.rail_id,
  voltage: volts(rail.voltage_v),
  max_current: currentInput(rail.max_current_a),
  battery: rail.battery_mah ? `${Number(rail.battery_mah)} mAh` : '',
  usable: rail.usable_percent ?? '',
})

/** What is sent to the app: only what counts, so that the same question is not asked twice. */
export function toQuestion(project: string | undefined, { choice: _choice, ...source }: SourceForm, needs: NeedForm[]) {
  return {
    project: project ?? '',
    source,
    needs: needs
      .filter(({ voltage, current }) => voltage.trim() || current.trim())
      .map(({ voltage, current, average, uses }) => ({
        voltage,
        current,
        average,
        uses: uses.map(({ line_id, input, rail_id }) => ({ line_id, input, rail_id })),
      })),
  }
}

export const isComplete = (source: SourceForm, needs: NeedForm[]) =>
  !!source.voltage.trim() &&
  needs.some(({ voltage, current }) => voltage.trim() && current.trim()) &&
  needs.every(({ voltage, current }) => !!voltage.trim() === !!current.trim())

/** What the best design has of a figure, to mark it, unless they are all the same. */
export function bestOf(designs: Design[], value: (design: Design) => number | null, isHighest = false) {
  const values = designs.map(value).filter((item) => item !== null)
  if (values.length < 2) return null
  const [low, high] = [Math.min(...values), Math.max(...values)]
  return high - low <= Math.abs(high) * 0.005 ? null : isHighest ? high : low
}

export const CARD = { width: 232, height: 104, gap: 16, wire: 64, source: 148 }

export interface Placed {
  /** None for the source. */
  rail: DesignRail | null
  x: number
  y: number
  width: number
}

export interface Wire {
  /** The node it comes from, none for the source, and the one it leads to. */
  from: number | null
  to: number
  power_w: number
  path: string
}

/** Places the source at the left, and each voltage one column after what feeds it, with what it feeds beside it. */
export function layoutDesign(design: Pick<Design, 'rails'>, card = CARD) {
  const nodes: Placed[] = []
  const wires: Wire[] = []
  let row = 0
  let columns = 0
  const x = (depth: number) => (depth === 0 ? 0 : card.source + card.wire + (depth - 1) * (card.width + card.wire))
  const place = (id: number | null, rail: DesignRail | null, depth: number): number => {
    columns = Math.max(columns, depth)
    const fed = design.rails.filter(({ fed_by }) => fed_by === id).sort((a, b) => b.voltage_v - a.voltage_v)
    const middles = fed.map((child) => [child, place(child.node, child, depth + 1)] as const)
    const y = middles.length ? (middles[0][1] + middles.at(-1)![1]) / 2 : row++ * (card.height + card.gap)
    const width = rail ? card.width : card.source
    nodes.push({ rail, x: x(depth), y, width })
    for (const [child, childY] of middles) {
      const [x0, x1, y0, y1] = [x(depth) + width, x(depth + 1), y + card.height / 2, childY + card.height / 2]
      const middle = (x0 + x1) / 2
      wires.push({
        from: id,
        to: child.node,
        power_w: child.voltage_v * child.current_a + child.heat_w,
        path: `M${x0},${y0} C${middle},${y0} ${middle},${y1} ${x1},${y1}`,
      })
    }
    return y
  }
  place(null, null, 0)
  const last = x(columns) + (columns ? card.width : card.source)
  return { nodes, wires, width: last, height: Math.max(row, 1) * (card.height + card.gap) - card.gap }
}

/** How many voltages the longest chain of a design has. */
export function depthOf({ rails }: Pick<Design, 'rails'>) {
  const depth = (id: number | null): number => (id === null ? 0 : 1 + depth(rails.find(({ node }) => node === id)!.fed_by))
  return Math.max(0, ...rails.map(({ node }) => depth(node)))
}

/** The sizes that make a design fill a width: wider when there is room, and narrower on a phone, until it has to scroll. */
export function fitCards(design: Pick<Design, 'rails'>, width: number): typeof CARD {
  const depth = Math.max(depthOf(design), 1)
  const between = (low: number, value: number, high: number) => Math.round(Math.max(low, Math.min(value, high)))
  const isNarrow = width < CARD.source + depth * (CARD.width + CARD.wire)
  if (isNarrow) {
    const [source, wire] = [108, 28]
    return { ...CARD, source, wire, width: between(172, Math.floor((width - source) / depth) - wire, CARD.width) }
  }
  const card = between(CARD.width, (width - CARD.source) / depth - 120, 300)
  return { ...CARD, width: card, wire: between(CARD.wire, Math.floor((width - CARD.source) / depth) - card, 200) }
}

/** How thick a wire is drawn: by its share of the power of the source, but never too thin to see. */
export const wireWidth = (power: number, total: number, most = 10) => (total > 0 ? Math.max(1.5, Math.min(1, power / total) * most) : 1.5)
