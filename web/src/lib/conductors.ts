/** The size of traces and cables. The Python side is in src/component_inventory/conductors.py, which does the calculations. */
import { useQuery } from '@tanstack/react-query'

import { request } from './api'

/** What counts for every trace and cable, as it was typed. */
export interface WidthOptions {
  /** How much warmer a trace may get, in °C. */
  rise_c: string
  copper_oz: string
  max_loss_percent: string
  standard: string
  cable_use: string
}

interface Losses {
  /** All of these are empty without a length, and the percent also without a voltage. */
  resistance_ohm: number | null
  loss_v: number | null
  loss_percent: number | null
  loss_w: number | null
}

export interface Trace extends Losses {
  width_mm: number
  heat_width_mm: number
  loss_width_mm: number | null
  set_by: 'heat' | 'loss' | 'board'
  rise_c: number
  /** The curves were not made for so much current or width. */
  is_beyond: boolean
}

export interface Cable extends Losses {
  awg: number
  area_mm2: number
  rated_a: number
  set_by: 'heat' | 'loss' | 'thinnest'
}

export interface Sizes {
  outer: Trace
  inner: Trace
  /** Empty if even the thickest wire is too thin. */
  cable: Cable | null
}

/** What a trace of a width, and a wire of a gauge, can carry. */
export interface TraceCurrent extends Losses {
  current_a: number
  width_mm: number
  rise_c: number
  is_beyond: boolean
  /** Thinner than every board maker can make. */
  is_thinner: boolean
}

export interface Currents {
  outer: TraceCurrent
  inner: TraceCurrent
  /** Empty when no wire was chosen. */
  cable: (Losses & { awg: number; area_mm2: number; rated_a: number }) | null
}

/** The even gauges the app knows, thinnest first. */
export const GAUGES = [30, 28, 26, 24, 22, 20, 18, 16, 14, 12, 10]

export interface RailWidth {
  rail_id: number
  name: string
  voltage_v: string
  current_a: number
  trace_mm: string | null
  cable_mm: string | null
  /** Empty while nothing on the rail draws a current. */
  sizes: Sizes | null
}

export const DEFAULT_OPTIONS: WidthOptions = { rise_c: '10', copper_oz: '1', max_loss_percent: '3', standard: 'ipc-2221', cable_use: 'bundle' }

export const CHOICES: Record<'copper_oz' | 'standard' | 'cable_use', { value: string; label: string }[]> = {
  copper_oz: [
    { value: '0.5', label: '0.5 oz (17 µm)' },
    { value: '1', label: '1 oz (35 µm), the usual' },
    { value: '2', label: '2 oz (70 µm)' },
    { value: '3', label: '3 oz (104 µm)' },
  ],
  standard: [
    { value: 'ipc-2221', label: 'IPC-2221, the usual' },
    { value: 'ipc-2152', label: 'IPC-2152, newer' },
  ],
  cable_use: [
    { value: 'bundle', label: 'With other wires or in a case' },
    { value: 'air', label: 'One wire in free air' },
  ],
}

export const useRailWidths = (project: string) =>
  useQuery({
    queryKey: ['project', project, 'power', 'widths'],
    queryFn: ({ signal }) => request<{ options: WidthOptions; rails: RailWidth[] }>(`projects/${encodeURIComponent(project)}/power/widths`, { signal }),
  })

const round = (value: number, digits: number) => String(Number(value.toPrecision(digits)))

export const showWidth = (millimeters: number) => `${round(millimeters, 4)} mm`
export const showArea = (square: number) => `${round(square, 2)} mm²`

export function showVoltage(volts: number) {
  return volts >= 1 ? `${round(volts, 3)} V` : volts >= 1e-3 ? `${round(volts * 1e3, 3)} mV` : `${round(volts * 1e6, 3)} µV`
}

/** Such as "23 mV (0.7%)", or nothing without a length. */
export function showLoss({ loss_v, loss_percent }: Losses) {
  if (loss_v === null) return ''
  if (loss_percent === null) return showVoltage(loss_v)
  return `${showVoltage(loss_v)} (${loss_percent < 0.01 ? 'under 0.01' : round(loss_percent, 2)}%)`
}

/** A saved length as the user would type it. */
export function lengthInput(millimeters: string | null, unit: 'mm' | 'cm') {
  if (millimeters === null) return ''
  const value = Number(millimeters)
  if (value >= 1000) return `${round(value / 1000, 12)} m`
  return unit === 'cm' ? `${round(value / 10, 12)} cm` : `${round(value, 12)} mm`
}

/** Why a trace or a cable is this size. */
export function explainSize(size: Trace | Cable) {
  if (size.set_by === 'loss') return 'Set by the voltage loss'
  if (size.set_by === 'heat') return 'Set by the heat'
  return size.set_by === 'board' ? 'Thinnest that any board maker can make' : 'The thinnest one listed'
}

/** The scale of the drawing in pixels for each millimeter: as large as what is widest allows. */
export function drawingScale({ outer, inner, cable }: Sizes, room: number, height: number) {
  const diameter = cable ? Math.sqrt((4 * cable.area_mm2) / Math.PI) : 0
  return Math.min(120, room / Math.max(outer.width_mm, inner.width_mm), diameter ? height / diameter : Infinity)
}
