import { describe, expect, it } from 'vitest'

import { sheets, SIZES } from './labels'

describe('labels on sheets', () => {
  it('lays each sheet out like a real A4 sheet of labels', () => {
    for (const size of SIZES.filter(({ isRoll }) => !isRoll)) {
      // The labels and their gaps fill the width and the height of the paper between equal margins.
      expect(2 * size.left + size.columns * size.width + (size.columns - 1) * size.gap).toBeCloseTo(210, 0)
      expect(2 * size.top + size.rows * size.height).toBeCloseTo(297, 0)
    }
  })

  it('puts as many labels on a sheet as fit, and one on each page of a roll', () => {
    const small = SIZES.find(({ key }) => key === 'small')!
    const labels = Array.from({ length: 70 }, (_, index) => index)
    expect(sheets(labels, small).map((sheet) => sheet.length)).toEqual([65, 5])
    expect(sheets(labels, SIZES.find(({ key }) => key === 'roll')!)).toHaveLength(70)
    expect(sheets([], small)).toEqual([])
  })
})
