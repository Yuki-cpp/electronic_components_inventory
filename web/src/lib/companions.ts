/** The companion parts of a project. The Python side is project_companions.py, which works them out. */
import type { Substitute } from './types'

export interface NeededCompanion {
  /** What tells it from the others of its part. */
  key: string
  /** Short: the project lists too few. Unknown: its value cannot be worked out yet. */
  state: 'covered' | 'short' | 'open' | 'unknown' | 'skipped' | 'not-needed'
  /** How many the project still has to list. */
  short: number
  /** None for one that a script added. */
  id: number | null
  is_from_script: boolean
  type: string
  text: string
  /** The value that its formula gave, before the tolerance. */
  ideal: string | null
  purpose: string
  /** How to choose or size it. */
  note: string
  condition: string
  formula: string
  /** Its condition is true here. */
  is_needed: boolean
  problem: string | null
  quantity: number
  /** For all pieces of its part. */
  needed: number
  choices: Substitute[]
  /** The line of the project that has some already. The ID is empty for one that is still to be bought. */
  covered_by: { line_id: number; part_number: string; component_id: string | null; is_chosen: boolean } | null
  search: Record<string, string> | null
}

export interface CompanionGroup {
  line_id: number
  part_number: string
  description: string
  pieces: number
  companions: NeededCompanion[]
}

/** A part to add to a project: one of the inventory, another project, or one that is not owned. */
export interface NewLine {
  component_id?: string
  /** Another project. */
  module_id?: number
  part_number?: string
  description?: string
  note?: string
  quantity: number | string
  /** The block of the diagram that it goes in. */
  block_id?: number
}

export const isMissing = ({ state }: NeededCompanion) => state === 'open' || state === 'short'

/** A part of the inventory, or without one, a part to buy. */
export const toAdd = (group: CompanionGroup, companion: NeededCompanion, part?: string): NewLine => ({
  ...(part
    ? { component_id: part }
    : { part_number: companion.text, description: `${companion.type.replace(/s$/, '').replace('Other', 'Part')} ${companion.text}` }),
  quantity: companion.short,
  note: `${companion.purpose} (${group.part_number})`.slice(0, 200),
})

/** Those of the lines that the project does not list yet. */
export const missingFor = (groups: CompanionGroup[], lines: number[]) =>
  groups
    .filter(({ line_id }) => lines.includes(line_id))
    .map((group) => ({ ...group, companions: group.companions.filter(isMissing) }))
    .filter(({ companions }) => companions.length)
