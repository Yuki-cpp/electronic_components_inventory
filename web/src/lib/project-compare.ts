/** Two projects beside each other. The Python side is in src/component_inventory/project_compare.py. */
import { queryOptions } from '@tanstack/react-query'

import { request } from './api'
import type { Rail } from './power'
import type { ProjectStatus, SupplierKey } from './types'

export const SIDES = ['first', 'second'] as const
export type Side = (typeof SIDES)[number]
/** What each project has. */
export type Both<Value> = Record<Side, Value>

export interface ComparedProject {
  id: number
  name: string
  description: string
  status: ProjectStatus
  /** For how many units the stock is enough. None for a project without parts. */
  buildable: number | null
  different_parts: number
  pieces: number
  missing: number
  /** With everything active at once. All of these are empty where nothing is known. */
  power_w: number | null
  average_w: number | null
  heat_w: number | null
  battery_hours: number | null
  overloaded: string[]
  open_checks: number
  problems: string[]
}

export interface ComparedPart {
  /** None for a part that is not in the inventory. */
  component_id?: string | null
  /** Set for a project that is used as a part. */
  project_id?: number
  part_number: string
  description: string
  quantity: number
  missing?: number
  note: string
}

export type Change = 'replaced' | 'added' | 'removed' | 'quantity' | 'same'

export interface PartRow extends Both<ComparedPart | null> {
  change: Change
}

export type ComparedRail = Pick<
  Rail,
  'name' | 'kind' | 'voltage_v' | 'made_by' | 'state' | 'current_a' | 'average_a' | 'limit_a' | 'percent' | 'heat_w' | 'battery_hours'
>

export interface Draw {
  part_number: string
  active_a: number
  average_a: number
}

export interface ProjectComparison extends Both<ComparedProject> {
  parts: PartRow[]
  modules: PartRow[]
  rails: (Both<ComparedRail | null> & { is_same: boolean })[]
  draws: (Both<Draw | null> & { is_same: boolean })[]
}

export interface ProjectCost {
  /** Such as "$4.20", or empty without any price. */
  total: string
  /** The same as a number, if all of it is in one currency. */
  amount: number | null
  priced: number
  /** The parts without a price. The total leaves them out. */
  unpriced: string[]
  /** By the part's ID, or # and its number in lower case. */
  parts: Record<string, { supplier: SupplierKey; total: string; unit: string; note: string }>
}

export interface ComparedCosts extends Both<ProjectCost> {
  /** From the first to the second, if their currencies allow that. */
  difference: { text: string; amount: number } | null
  can_compare: boolean
  problem: string
}

export const comparisonQuery = (first: number, second: number) =>
  queryOptions({
    queryKey: ['project', String(first), 'compare', second],
    queryFn: ({ signal }) => request<ProjectComparison>('projects/compare', { query: { first, second }, signal }),
    enabled: !!first && !!second && first !== second,
  })

export const compareProjectsUrl = (first: number, second?: number) =>
  `/projects/compare?${new URLSearchParams({ first: String(first), ...(second && { second: String(second) }) })}`

export const costOf = (cost: ProjectCost | undefined, part: ComparedPart) =>
  cost?.parts[part.component_id ?? `#${part.part_number.toLowerCase()}`]

/** Whether a price is missing for a part that only one project has, so that nobody can tell which one costs less. */
export const isCostOpen = ({ first, second }: ComparedCosts) =>
  first.unpriced.some((part) => !second.unpriced.includes(part)) || second.unpriced.some((part) => !first.unpriced.includes(part))

export interface Difference {
  text: string
  /** Whether the second project is better, worse, or neither. */
  verdict: 'better' | 'worse' | 'same' | 'unknown'
}

/** Says how the second number differs from the first, such as "1.2 W less (−40%)" or "3.5 times as long". */
export function describeDifference(
  first: number | null,
  second: number | null,
  { show, more, less, times, better }: { show: (value: number) => string; more: string; less: string; times?: string; better: 'more' | 'less' | 'neither' },
): Difference {
  if (first === null || second === null) return { text: '', verdict: 'unknown' }
  const change = second - first
  if (Math.abs(change) <= Math.max(Math.abs(first), Math.abs(second)) * 1e-6) return { text: 'No difference', verdict: 'same' }
  const isMore = change > 0
  const verdict = better === 'neither' ? 'same' : (better === 'more') === isMore ? 'better' : 'worse'
  const ratio = first > 0 ? second / first : null
  if (times && ratio !== null && ratio >= 2) {
    const text = ratio.toLocaleString('en-US', { maximumFractionDigits: ratio < 10 ? 1 : 0 })
    return { text: `${text} times as ${times}`, verdict }
  }
  const percent = ratio === null ? '' : showPercent(ratio - 1)
  return { text: `${show(Math.abs(change))} ${isMore ? more : less}${percent && ` (${percent})`}`, verdict }
}

/** Nothing for a share that is too large to say much. */
function showPercent(share: number) {
  const size = Math.abs(share) * 100
  if (size >= 1000) return ''
  return size < 1 ? 'less than 1%' : `${share > 0 ? '+' : '−'}${Math.round(size)}%`
}
