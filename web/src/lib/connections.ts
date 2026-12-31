/** Which chips of a project talk to each other. The Python side is in src/component_inventory/connections.py, which does the checks. */
import { useQuery } from '@tanstack/react-query'

import { request } from './api'

export type ConnectionKind = 'i2c' | 'spi' | 'uart' | 'other'

/** One piece of a part of the project. */
export interface ChipKey {
  line_id: number
  piece: number
}

/** A chip on a connection. address and voltage_v are what the user chose, and the others what counts. */
export interface ConnectedChip extends ChipKey {
  part_number: string
  /** With the number of the piece, if the project has several. */
  label: string
  role: string
  address: string
  voltage_v: string | null
  input_key: string
  through_id: number | null
  channel: number
  signal_v: number | null
  signal_from: string
  uses_address: string
  /** All it can have, first the usual one. */
  addresses: string[]
  /** They are from the list of the app, not from its datasheet values. */
  is_usual: boolean
}

interface FixChoice {
  component_id: string
  description: string
  quantity: number
  stock: number
  location: string | null
  note: string
}

export interface AddressFix {
  kind: 'addresses'
  text: string
}

/** A part to add: one of the project already, one in stock or one to buy. */
export interface PartFix {
  kind: 'shifter' | 'multiplexer' | 'pull-ups'
  text: string
  choices: FixChoice[]
  listed: { line_id: number; part_number: string }[]
  to_buy: { part_number: string; description: string }
  through_id?: number | null
  channel?: number
}

export interface ConnectionCheck {
  level: 'problem' | 'warning' | 'unknown'
  text: string
  parts: ChipKey[]
  needs?: 'voltage'
  fix?: AddressFix | PartFix
}

/** The chips that are wired together directly: on the bus itself, or behind one channel of a shifter or multiplexer. */
export interface Segment {
  through_id: number | null
  channel: number
  name: string
  /** How many channels a multiplexer has. A level shifter has none. */
  channels: number
  parts: ChipKey[]
  signal_v: number | null
  resistors: { id: number; line_id: number; part_number: string; ohm: number | null }[]
  /** All pull-ups together, those on boards too, and what suits the speed. */
  pullup_ohm?: number | null
  pullup_min_ohm?: number
  pullup_max_ohm?: number
}

export interface Connection {
  id: number
  name: string
  kind: ConnectionKind
  speed_khz: number | null
  parts: ConnectedChip[]
  segments: Segment[]
  checks: ConnectionCheck[]
}

/** A part of the project, which can be on a connection. */
export interface ProjectChip {
  line_id: number
  part_number: string
  component_id: string | null
  module_id: number | null
  description: string
  pieces: number
  addresses: string[]
  is_controller: boolean
  speaks_i2c: boolean
  is_shifter: boolean
  channels: number
  is_passive: boolean
  inputs: { key: string; label: string; rail: { name: string; voltage_v: string } | null }[]
}

export interface Connections {
  name: string
  connections: Connection[]
  parts: ProjectChip[]
  kinds: { value: ConnectionKind; label: string; roles: { value: string; label: string }[] }[]
  speeds: number[]
}

export const useConnections = (project: string) =>
  useQuery({
    queryKey: ['project', project, 'connections'],
    queryFn: ({ signal }) => request<Connections>(`projects/${encodeURIComponent(project)}/connections`, { signal }),
  })

/** The wires of each kind. */
export const WIRES: Record<ConnectionKind, string[]> = {
  i2c: ['SDA', 'SCL'],
  spi: ['SCK', 'MOSI', 'MISO'],
  uart: ['TX', 'RX'],
  other: ['Signals'],
}

export const chipKey = ({ line_id, piece }: ChipKey) => `${line_id} ${piece}`

/** The worst that the checks say about each chip. */
export function troubles(checks: ConnectionCheck[]) {
  const found = new Map<string, ConnectionCheck['level']>()
  // The checks come with the worst first.
  for (const { level, parts } of checks) for (const part of parts) if (!found.has(chipKey(part))) found.set(chipKey(part), level)
  return found
}

/** How many of all the checks are more than something to fill in. */
export const countTroubles = (connections: Connection[]) =>
  connections.reduce((sum, { checks }) => sum + checks.filter(({ level }) => level !== 'unknown').length, 0)

const MOST_PIECES = 8

/** The chips that a new connection starts with: for I²C those that speak it, with the first microcontroller. */
export function suggestChips(kind: ConnectionKind, parts: ProjectChip[]) {
  const controller = parts.find(({ is_controller }) => is_controller)
  const others = kind === 'i2c' ? parts.filter((part) => part.speaks_i2c && part !== controller && !part.is_shifter) : []
  return [...(controller ? [controller] : []), ...others].map(({ line_id }) => line_id)
}

/** The chips of these lines as the API takes them. The first microcontroller leads a bus. */
export function toChips(kind: ConnectionKind, parts: ProjectChip[], lines: number[]) {
  const chosen = parts.filter(({ line_id }) => lines.includes(line_id))
  const isBus = kind === 'i2c' || kind === 'spi'
  const controller = isBus ? chosen.find(({ is_controller }) => is_controller) : undefined
  return chosen.flatMap((part) =>
    Array.from({ length: Math.min(part.pieces, MOST_PIECES) }, (_, index) => ({
      line_id: part.line_id,
      piece: index + 1,
      role: !isBus ? 'both' : part === controller && index === 0 ? 'controller' : 'device',
    })),
  )
}

/** The next piece of each part that is not on a connection yet. */
export function freeChips(parts: ProjectChip[], connected: ChipKey[]) {
  const used = new Set(connected.map(chipKey))
  return parts.flatMap((part) => {
    // More than the connection has chips are never needed to find a free one.
    const pieces = Array.from({ length: Math.min(part.pieces, connected.length + 1) }, (_, index) => index + 1)
    const piece = pieces.find((piece) => !used.has(chipKey({ line_id: part.line_id, piece })))
    return piece ? [{ part, piece }] : []
  })
}

export function showOhm(ohm: number) {
  const [value, unit] = ohm >= 999_500 ? [ohm / 1e6, 'MΩ'] : ohm >= 999.5 ? [ohm / 1000, 'kΩ'] : [ohm, 'Ω']
  return `${Number(value.toPrecision(2))} ${unit}`
}

/** A color for each voltage, so that both sides of a level shifter look different. The number is always there too. */
export function voltageColor(volts: number | null) {
  if (volts === null) return 'var(--muted-foreground)'
  if (volts < 2.2) return 'oklch(0.6 0.17 300)'
  if (volts < 4) return 'oklch(0.62 0.14 195)'
  if (volts < 6) return 'oklch(0.65 0.18 40)'
  return 'oklch(0.58 0.21 15)'
}
