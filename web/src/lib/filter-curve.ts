/** The frequency response of a filter with one resistor and one capacitor. */
import type { CalculatorResult } from './types'

export type Pass = 'low' | 'high'

/** How many decades of frequency the chart shows, and the lowest gain in it. */
export const DECADES = 4
export const FLOOR = -40

/** The gain in dB, from the frequency divided by the cutoff frequency. */
export function gainAt(ratio: number, pass: Pass) {
  const square = pass === 'low' ? ratio ** 2 : ratio ** -2
  return -10 * Math.log10(1 + square)
}

/** By how many degrees the output is ahead of the input. */
export function phaseAt(ratio: number, pass: Pass) {
  const lag = (Math.atan(ratio) * 180) / Math.PI
  return pass === 'low' ? -lag : 90 - lag
}

/** The first power of ten of the chart. It only changes in whole decades, so that a small change moves the curve and not the axis. */
export const firstDecade = (wanted: number) => Math.round(Math.log10(wanted)) - DECADES / 2

export interface Reading {
  frequency: number
  gain: number
  phase: number
  /** The lowest and highest gain with the tolerances of the parts, if they are known. */
  range: [number, number] | null
}

export function readAt(frequency: number, { value, value_range }: Pick<CalculatorResult, 'value' | 'value_range'>, pass: Pass): Reading {
  const range = value_range?.map((cutoff) => gainAt(frequency / cutoff, pass)).sort((a, b) => a - b) as [number, number] | undefined
  return { frequency, gain: gainAt(frequency / value, pass), phase: phaseAt(frequency / value, pass), range: range ?? null }
}

const STEPS = [[1e9, 'G'], [1e6, 'M'], [1e3, 'k'], [1, ''], [1e-3, 'm'], [1e-6, 'μ'], [1e-9, 'n'], [1e-12, 'p']] as const

export function showFrequency(hertz: number) {
  // Rounded first, so that 999.9 Hz becomes 1 kHz.
  const rounded = Number(hertz.toPrecision(3))
  const [factor, prefix] = STEPS.find(([factor]) => rounded >= factor * (1 - 1e-9)) ?? STEPS[STEPS.length - 1]
  return `${Number((rounded / factor).toPrecision(3))} ${prefix}Hz`
}

const signed = (number: number, digits: number) => {
  const text = Math.abs(number).toFixed(digits)
  return Number(text) === 0 ? '0' : `${number < 0 ? '−' : ''}${text}`
}
export const showGain = (gain: number) => `${signed(gain, 1)} dB`
export const showGains = ([low, high]: [number, number]) =>
  signed(low, 1) === signed(high, 1) ? showGain(high) : `${signed(low, 1)} to ${showGain(high)}`
export const showPhase = (phase: number) => `${signed(phase, 0)}°`

/** How much of the input voltage is left, such as 71%. */
export function showShare(gain: number) {
  const percent = 100 * 10 ** (gain / 20)
  return `${Number(percent.toPrecision(percent < 1 ? 1 : 2))}%`
}
