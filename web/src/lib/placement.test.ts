import { expect, test } from 'vitest'

import { PLACEMENT_GROUPS, readNumber, stepBy } from './placement'

const [position, rotation, scale] = PLACEMENT_GROUPS

test('numbers may use a comma, and must be within their limits', () => {
  expect(readNumber(' -1,5 ', -1000, 1000)).toBe(-1.5)
  expect(readNumber('0', -1000, 1000)).toBe(0)
  for (const text of ['', ' ', '-', '1.2.3', 'abc', '1001', 'Infinity']) expect(readNumber(text, -1000, 1000)).toBeNull()
  expect(readNumber('0', scale.low, scale.high)).toBeNull()
})

test('steps stay exact, and turning goes around', () => {
  expect(stepBy(0.2, 0.1, position)).toBe(0.3)
  expect(stepBy(1000, 0.1, position)).toBe(1000)
  expect(stepBy(0.1, -0.1, scale)).toBe(0.1)
  expect(stepBy(180, 90, rotation)).toBe(-90)
  expect(stepBy(-90, -90, rotation)).toBe(180)
})
