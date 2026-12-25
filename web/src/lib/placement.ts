/** The numbers that place a 3D model on its footprint. */
export const PLACEMENT_GROUPS = [
  { key: 'offset', title: 'Position (mm)', name: 'Position', step: 0.1, low: -1000, high: 1000 },
  { key: 'rotate', title: 'Rotation (degrees)', name: 'Rotation', step: 90, low: -360, high: 360 },
  { key: 'scale', title: 'Scale', name: 'Scale', step: 0.1, low: 0.0001, high: 10_000 },
] as const

export const round = (value: number) => Number(value.toFixed(4))

/** Returns the number in a field, or null. Some keyboards only offer a comma. */
export function readNumber(text: string, low: number, high: number) {
  const value = text.trim() ? Number(text.trim().replace(',', '.')) : NaN
  return Number.isFinite(value) && value >= low && value <= high ? value : null
}

/** Adds a step. Turning goes around, so that it never reaches an end. */
export function stepBy(value: number, step: number, { key, low, high }: Pick<(typeof PLACEMENT_GROUPS)[number], 'key' | 'low' | 'high'>) {
  const next = round(value + step)
  if (key === 'rotate') return next > 180 ? next - 360 : next <= -180 ? next + 360 : next
  return next < low || next > high ? value : next
}
