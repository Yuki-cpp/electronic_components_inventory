/** Power profiles: what a part or a project needs and gives in a project. The Python side is profiles.py. */
import { useQuery } from '@tanstack/react-query'

import { request } from './api'
import type { RailKind } from './power'

export type ParamKind = 'number' | 'choice' | 'flag'

export interface ProfileParam {
  key: string
  label: string
  kind: ParamKind
  unit: string
  default: string
  choices: string[]
  hint: string
}

/** Each field is a value with its unit, or a formula that starts with =. */
export interface ProfileInput {
  key: string
  label: string
  min_v: string
  max_v: string
  current: string
  sleep_current: string
  active_percent: string
}

export interface ProfileOutput {
  key: string
  label: string
  kind: RailKind | ''
  /** The input it is made from. */
  from: string
  voltage: string
  max_current: string
  efficiency: string
  own_current: string
  battery_mah: string
}

export interface Profile {
  params: ProfileParam[]
  inputs: ProfileInput[]
  outputs: ProfileOutput[]
  script: string
}

export interface ProfileReply {
  profile: Profile
  /** Without its own, it follows its datasheet values, or what a project gives. */
  is_own: boolean
  agent: string
  is_checked: boolean
  summary: string
  /** What it would be without its own. */
  derived: Profile
}

export interface ProfileTemplate {
  key: string
  label: string
  text: string
  profile: Partial<Profile>
  companions: Record<string, string>[]
}

export interface ProfileHelp {
  templates: ProfileTemplate[]
  units: string[]
  output_kinds: { value: RailKind; label: string }[]
}

/** What a profile gives at the voltages and loads that were typed to try it. */
export interface TriedProfile {
  inputs: Record<string, Record<string, string | null>>
  outputs: Record<string, Record<string, string | null>>
  companions: { type: string; value: number | null; purpose: string; quantity: number; name: string }[]
  warnings: string[]
  problems: string[]
}

export type ProfileOwner = { kind: 'part'; id: string; name: string } | { kind: 'project'; id: number; name: string }

export const profilePath = (owner: ProfileOwner) =>
  owner.kind === 'part' ? 'part/profile' : `projects/${owner.id}/profile`

export const profileQuery = (owner: ProfileOwner) => (owner.kind === 'part' ? { id: owner.id } : undefined)

export const useProfile = (owner: ProfileOwner, enabled = true) =>
  useQuery({
    enabled,
    queryKey: owner.kind === 'part' ? ['part', owner.id, 'profile'] : ['project', String(owner.id), 'profile'],
    queryFn: () => request<ProfileReply>(profilePath(owner), { query: profileQuery(owner) }),
  })

export const useProfileHelp = () =>
  useQuery({ queryKey: ['profile-help'], queryFn: () => request<ProfileHelp>('profiles/help'), staleTime: Infinity })

export const emptyInput = (key: string): ProfileInput => ({ key, label: '', min_v: '', max_v: '', current: '', sleep_current: '', active_percent: '' })

export const emptyOutput = (key: string, from = ''): ProfileOutput => ({
  key,
  label: '',
  kind: 'linear',
  from,
  voltage: '',
  max_current: '',
  efficiency: '',
  own_current: '',
  battery_mah: '',
})

export const emptyParam = (key: string): ProfileParam => ({ key, label: '', kind: 'number', unit: '', default: '', choices: [], hint: '' })

/** Fills in what a template leaves out, so that the editor has every field. */
export function completeProfile(profile: Partial<Profile>): Profile {
  return {
    params: (profile.params ?? []).map((param) => ({ ...emptyParam(param.key), ...param })),
    inputs: (profile.inputs ?? []).map((input) => ({ ...emptyInput(input.key), ...input })),
    outputs: (profile.outputs ?? []).map((output) => ({ ...emptyOutput(output.key), ...output })),
    script: profile.script ?? '',
  }
}

/** A short name that is not taken yet, such as VIN2. */
export function newKey(taken: string[], base: string) {
  if (!taken.includes(base)) return base
  let number = 2
  while (taken.includes(`${base}${number}`)) number += 1
  return `${base}${number}`
}

export const isFormula = (text: string) => text.trim().startsWith('=')
