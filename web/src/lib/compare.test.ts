import { Vector3 } from 'three'
import { describe, expect, it } from 'vitest'

import { ViewLink } from '@/components/previews/view-link'
import { apiUrl } from './api'
import { describeExtent, frameAlike, isDifferent, lineUp } from './compare'
import { compareUrl } from './text'
import type { DrawingView } from './types'

describe('lining up what parts say', () => {
  it('has a row for each name, in the order of the part that says the most', () => {
    const rows = lineUp([
      [['Size', '0402']],
      [
        ['Resistance', '10 kΩ'],
        ['Size', '0603'],
      ],
    ])
    expect(rows).toEqual([
      { label: 'Resistance', texts: ['', '10 kΩ'] },
      { label: 'Size', texts: ['0402', '0603'] },
    ])
  })

  it('finds names in any case, and keeps both of two fields with one name', () => {
    expect(
      lineUp([
        [
          ['Note', 'a'],
          ['Note', 'b'],
        ],
        [['note ', 'c']],
      ]),
    ).toEqual([{ label: 'Note', texts: ['a, b', 'c'] }])
  })

  it('knows what differs, also when a part does not say', () => {
    expect(isDifferent(['X7R', 'x7r '])).toBe(false)
    expect(isDifferent(['X7R', ''])).toBe(true)
    expect(isDifferent(['X7R'])).toBe(false)
  })
})

it('describes the size of a 3D model with its longer side first', () => {
  expect(describeExtent([1.6, 3.04, 0.55])).toBe('3 × 1.6 × 0.55 mm')
  expect(describeExtent([10, 20, 0])).toBe('20 × 10 × 0 mm')
})

it('frames drawings at one scale, each in the middle', () => {
  const view = (box: DrawingView['box']) => ({ name: '', box, shapes: [], texts: [] })
  const [small, large] = frameAlike([view([-1, -2, 2, 4]), view([0, 0, 10, 6])])
  expect(small.box).toEqual([-5, -5, 10, 10])
  expect(large.box).toEqual([0, -2, 10, 10])
})

it('writes the address for several parts, also with signs in their names', () => {
  expect(compareUrl(['A/1', 'B&C'])).toBe('/parts/compare?id=A%2F1&id=B%26C')
  expect(apiUrl('compare/prices', { id: ['A', 'B'], quantity: 5 })).toBe('/api/compare/prices?id=A&id=B&quantity=5')
})

describe('linked 3D models', () => {
  const view = (size: number) => {
    const seen = { size, shown: 0, direction: new Vector3(), times: 0 }
    return Object.assign(seen, {
      show: (direction: Vector3, shown: number) => Object.assign(seen, { direction, shown, times: seen.times + 1 }),
    })
  }

  it('show as much as the largest one, until each fills its picture', () => {
    const [small, large] = [view(1), view(5)]
    const link = new ViewLink(true)
    link.join(small)
    expect(small.shown).toBe(1)
    link.join(large)
    expect([small.shown, large.shown]).toEqual([5, 5])
    link.setSameScale(false)
    expect([small.shown, large.shown]).toEqual([1, 5])
    link.setSameScale(true)
    link.leave(large)
    expect(small.shown).toBe(1)
  })

  it('turn with the one that the user turns, also one that comes later', () => {
    const [first, second, third] = [view(1), view(1), view(1)]
    const link = new ViewLink(true)
    link.join(first)
    link.join(second)
    const before = first.times
    link.turn(first, new Vector3(1, 0, 0))
    expect(first.times).toBe(before)
    expect(second.direction.toArray()).toEqual([1, 0, 0])
    link.join(third)
    expect(third.direction.toArray()).toEqual([1, 0, 0])
  })
})
