import { describe, expect, it } from 'vitest'

import { missingFor, toAdd, type CompanionGroup, type NeededCompanion } from './companions'

const companion = (state: NeededCompanion['state'], more: Partial<NeededCompanion> = {}) =>
  ({ key: state, state, short: 2, type: 'Capacitors', text: '100 nF', purpose: 'Decoupling', ...more }) as NeededCompanion
const group = (line_id: number, companions: NeededCompanion[]): CompanionGroup => ({
  line_id,
  part_number: `PART-${line_id}`,
  description: '',
  pieces: 1,
  companions,
})

describe('companions to offer', () => {
  it('are the missing ones of the new lines only', () => {
    const groups = [
      group(1, [companion('open'), companion('covered'), companion('short'), companion('unknown'), companion('skipped')]),
      group(2, [companion('open')]),
      group(3, [companion('covered')]),
    ]
    const found = missingFor(groups, [1, 3])
    expect(found.map(({ line_id }) => line_id)).toEqual([1])
    expect(found[0].companions.map(({ state }) => state)).toEqual(['open', 'short'])
  })

  it('become a part of the inventory, or one to buy', () => {
    const open = companion('open')
    expect(toAdd(group(1, [open]), open, 'C-1')).toEqual({ component_id: 'C-1', quantity: 2, note: 'Decoupling (PART-1)' })
    expect(toAdd(group(1, [open]), open)).toMatchObject({ part_number: '100 nF', description: 'Capacitor 100 nF', quantity: 2 })
  })
})
