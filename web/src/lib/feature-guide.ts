/** How the features explain themselves, and what a project still lacks for them. */
import { useQuery } from '@tanstack/react-query'

import { request } from '@/lib/api'
import { editPinsUrl } from '@/lib/pins'
import type { ValueUse } from '@/lib/types'

export type FeatureKey = 'power' | 'widths' | 'supply' | 'connections' | 'pins' | 'diagram' | 'tray' | 'compare' | 'filter' | 'calculators'

/** Where a part gets what it lacks: its datasheet values, its power profile, its files or the pins of its symbol. Nothing for the project. */
export type Place = 'values' | 'profile' | 'files' | 'pins' | ''

export interface LackingPart {
  name: string
  /** Null for a part that is not in the inventory. */
  component_id: string | null
  go: Place
  text: string
}

export interface FeatureNeed {
  key: string
  label: string
  text: string
  is_required: boolean
  /** Null where the app cannot tell. */
  state: {
    status: 'ready' | 'missing' | 'not_needed' | 'unknown'
    text: string
    parts: LackingPart[]
    /** The page of the project where it is put right, empty for its parts. */
    go: string | null
  } | null
}

export interface FeatureGuide {
  key: FeatureKey
  title: string
  purpose: string
  steps: string[]
  needs: FeatureNeed[]
  values: { kind: string; label: string; values: { name: string; label: string; is_required: boolean; text: string }[] }[]
  /** How much of what is needed is not there. */
  missing: number
}

export const useFeatureGuide = (feature: FeatureKey, project?: string | number | null) =>
  useQuery({
    queryKey: ['guide', feature, project ? String(project) : ''],
    queryFn: () => request<FeatureGuide>(`guide/${feature}`, { query: project ? { project } : {} }),
  })

export const isLacking = ({ is_required, state }: FeatureNeed) => is_required && state?.status === 'missing'

/** Says once what several features use a value for in the same way. Those that need it come first. */
export function mergeUses(uses: ValueUse[]) {
  const merged: { titles: string[]; text: string; isRequired: boolean }[] = []
  for (const { title, text, is_required } of uses) {
    const same = merged.find((row) => row.text === text && row.isRequired === is_required)
    if (same) same.titles.push(title)
    else merged.push({ titles: [title], text, isRequired: is_required })
  }
  return merged.sort((one, other) => Number(other.isRequired) - Number(one.isRequired))
}

/** The page for what a part lacks, if that is not its datasheet values, which have a form. */
export function placeUrl({ component_id: id, go }: Pick<LackingPart, 'component_id' | 'go'>, project?: string | number | null) {
  if (!id || !go) return project ? `/projects/${project}` : undefined
  if (go === 'pins') return editPinsUrl(id)
  if (go === 'profile') return `/parts/profile?${new URLSearchParams({ id })}`
  return `/parts/details?${new URLSearchParams({ selected: id, tab: go === 'files' ? 'files' : 'specs' })}`
}
