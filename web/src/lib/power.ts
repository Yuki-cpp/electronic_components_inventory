/** The power budget of a project. The Python side is in src/component_inventory/power.py, which does the calculations. */
import { useQuery } from '@tanstack/react-query'

import { request } from './api'
import type { ProfileParam } from './profiles'

/** Passthrough: gives the voltage of its input, such as a pin of a microcontroller or a load switch. */
export type RailKind = 'source' | 'linear' | 'switching' | 'passthrough'

/** A supply of the project. What was entered is decimal text in amperes, volts and percent. */
export interface Rail {
  id: number
  name: string
  kind: RailKind
  /** The rail before it. Only the source has none. */
  fed_by: number | null
  voltage_v: string
  max_current_a: string | null
  efficiency_percent: string | null
  own_current_a: string | null
  battery_mah: string | null
  usable_percent: string | null
  /** The part or project of this project that makes it, and its name. */
  line_id: number | null
  /** Which of its outputs: none for the first. */
  output_key: string
  made_by: string | null
  /** What cannot work about it. */
  warnings: string[]
  /** With everything active at once. */
  current_a: number
  average_a: number
  power_w: number
  /** The most it can give here, in amperes, and what sets that: its own rating, or what is left of the rail before it. */
  limit_a: number | null
  limited_by: 'rating' | 'feed' | null
  /** How much of that is used. It is empty without a limit, or if nothing is left for it. */
  percent: number | null
  /** What its regulator turns into heat. The source has none. */
  heat_w: number | null
  /** What its part takes from the rail that feeds it. */
  taken_a: number | null
  /** How long its battery lasts, if it has one and a load. */
  battery_hours: number | null
  state: 'ok' | 'nearly-full' | 'over' | 'no-limit'
}

export interface SavedLoad {
  rail_id: number | null
  current_a: string | null
  sleep_current_a: string | null
  active_percent: string | null
}

/** A part of the project, with what one piece of it draws. */
export interface Load extends SavedLoad {
  line_id: number
  pieces: number
  component_id: string | null
  /** Another project that is used as a part. */
  module_id: number | null
  component_type: string | null
  part_number: string
  description: string
  note: string
  /** What the same part draws in another project, while nothing is entered here. */
  known: (Omit<SavedLoad, 'rail_id'> & { project: string }) | null
  /** Set for a part that gives power, or seems to. */
  supply: Supply | null
  /** Where its inputs and outputs come from. */
  profile: { is_own: boolean; has_values: boolean; agent: string; is_checked: boolean; has_script: boolean }
  /** What its profile leaves to each project, and what this one chose. */
  params: (ProfileParam & { value: string })[]
  inputs: LineInput[]
  outputs: LineOutput[]
  warnings: string[]
  /** Mistakes in its formulas or script. */
  problems: string[]
}

type Currents = Record<'current_a' | 'sleep_current_a' | 'active_percent', string | null>

/** One input of a part: its rail, and what one piece draws there, by its profile or as typed. */
export interface LineInput {
  /** None for a part without inputs of its own, which has one. */
  key: string
  label: string
  rail_id: number | null
  typed: Currents
  profile: Currents
  /** What counts: what was typed, or else the profile. */
  effective: Currents
  is_typed: boolean
  min_v: string | null
  max_v: string | null
  /** The rails whose voltage suits it. */
  fitting: number[]
}

/** One output of a part, with the rail it makes or what it still needs for that. */
export interface LineOutput {
  key: string
  /** How the rail it makes knows it: none for the first. */
  stored_key: string
  label: string
  kind: RailKind | ''
  from: string
  rail: Supply['rail']
  missing: string[]
  rail_id: number | null
  /** Whether this project wants its rail. */
  is_used: boolean
}

/** What a part gives, by its datasheet values. */
export interface Supply {
  kind: 'source' | 'regulator' | ''
  /** The rail it makes. */
  rail_id: number | null
  has_values: boolean
  /** The values it still needs to make a rail by itself. */
  missing: string[]
  rail: { [name in 'name' | 'kind' | 'voltage_v' | 'max_current_a' | 'efficiency_percent' | 'own_current_a' | 'battery_mah']: string | null }
}

export interface PowerBudget {
  name: string
  rails: Rail[]
  loads: Load[]
  battery_hours: number | null
  /** Why the numbers as a whole are not right. */
  problems: string[]
  checks: Check[]
}

/** Something about a part or a rail that needs attention. */
export interface Check {
  about: string
  rail_id: number | null
  line_id: number | null
  text: string
}

export type LoadInput = Partial<Record<keyof SavedLoad, string>> & {
  /** Brings back the rail of a part after it was deleted. */
  makes_rail?: boolean
  /** Which output's rail. */
  output_key?: string
}

export const usePower = (project: string) =>
  useQuery({
    queryKey: ['project', project, 'power'],
    queryFn: ({ signal }) => request<PowerBudget>(`projects/${encodeURIComponent(project)}/power`, { signal }),
  })

export const saveLoad = (project: number | string, line: number, body: LoadInput, input = '') =>
  request(input ? `projects/${project}/power/inputs/${line}/${encodeURIComponent(input)}` : `projects/${project}/power/loads/${line}`, {
    method: 'PATCH',
    body,
  })

export const saveParams = (project: number | string, line: number, params: Record<string, string>) =>
  request(`projects/${project}/power/params/${line}`, { method: 'PUT', body: { params } })

/** Gives some pieces of a part a panel of their own, with the same settings except for the rail. */
export const splitPart = (project: number | string, line: number, body: { pieces: string; rail_id?: string; input?: string }) =>
  request<{ id: number; message: string }>(`projects/${project}/power/split/${line}`, { method: 'POST', body })

/** Puts the pieces of another panel of the same part on this one. */
export const joinParts = (project: number | string, line: number, other: number) =>
  request<{ message: string }>(`projects/${project}/power/join/${line}`, { method: 'POST', body: { other } })

export interface NamedLoad {
  load: Load
  /** Its part number, with a number when its pieces are split over several panels. */
  name: string
  /** The first panel with the same part, if this is another one. */
  first: Load | null
}

const partKey = ({ component_id, module_id, part_number }: Load) => (component_id ? `part ${component_id}` : module_id ? `project ${module_id}` : `other ${part_number.toLowerCase()}`)

/** The parts in their order, but with the panels of the same part one after the other. */
export function nameLoads(loads: Load[]): NamedLoad[] {
  const groups = new Map<string, Load[]>()
  for (const load of loads) groups.set(partKey(load), [...(groups.get(partKey(load)) ?? []), load])
  return [...groups.values()].flatMap((group) =>
    group.map((load, index) => ({ load, name: group.length > 1 ? `${load.part_number} (group ${index + 1})` : load.part_number, first: index ? group[0] : null })),
  )
}

/** Where a part or a rail is on the power page, as the ID of its element and the end of a link to it. */
export const partId = (line: number) => `part-${line}`
export const railId = (rail: number) => `rail-${rail}`
export const powerUrl = (project: number | string, id: string) => `/projects/${project}/power#${id}`

const PASSIVE = new Set(['Resistors', 'Capacitors', 'Inductors'])

/** Whether a part usually draws nothing that is worth entering. */
export const isPassive = (load: Load) => PASSIVE.has(load.component_type ?? '')

const STEPS = [
  [1, ''],
  [1e-3, 'm'],
  [1e-6, 'µ'],
  [1e-9, 'n'],
] as const

function withUnit(value: number, unit: string, digits: number) {
  if (!value) return `0 ${unit}`
  const [factor, prefix] = STEPS.find(([factor]) => value >= factor * (1 - 1e-9)) ?? STEPS[3]
  const number = Number((value / factor).toPrecision(digits))
  return `${number.toLocaleString('en-US', { maximumFractionDigits: 12, useGrouping: false })} ${prefix}${unit}`
}

export const showCurrent = (amperes: number) => withUnit(amperes, 'A', 3)
export const showPower = (watts: number) => withUnit(watts, 'W', 3)

/** A saved current as the user would type it, with all of its digits. */
export const currentInput = (amperes: string | null) => (amperes === null ? '' : withUnit(Number(amperes), 'A', 12))

/** What was saved for a part, in the form it is sent in. */
export const loadInput = ({ rail_id, current_a, sleep_current_a, active_percent }: SavedLoad): LoadInput => ({
  rail_id: rail_id === null ? '' : String(rail_id),
  current_a: currentInput(current_a),
  sleep_current_a: currentInput(sleep_current_a),
  active_percent: active_percent ?? '',
})

/** How long a battery lasts, in the unit that suits it. */
export function showDuration(hours: number) {
  const [number, unit] =
    hours < 1
      ? [hours * 60, 'minute']
      : hours < 48
        ? [hours, 'hour']
        : hours < 24 * 60
          ? [hours / 24, 'day']
          : hours < 24 * 365 * 2
            ? [hours / 24 / 30.44, 'month']
            : [hours / 24 / 365.25, 'year']
  if (unit === 'year' && number > 100) return 'More than 100 years'
  const text = number.toLocaleString('en-US', { maximumFractionDigits: number < 10 ? 1 : 0 })
  return `${text} ${unit}${text === '1' ? '' : 's'}`
}

/** The rails as a tree: each one right after what feeds it, with how deep it is. */
export function railTree(rails: Rail[], above: number | null = null, depth = 0): { rail: Rail; depth: number }[] {
  return rails
    .filter(({ fed_by }) => fed_by === above)
    .flatMap((rail) => [{ rail, depth }, ...railTree(rails, rail.id, depth + 1)])
}

/** The rails that this one feeds, directly or through others, and itself. None of them can feed it. */
export const railsBelow = (rails: Rail[], id: number) => new Set([id, ...railTree(rails, id).map(({ rail }) => rail.id)])
