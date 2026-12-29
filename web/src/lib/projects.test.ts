import { describe, expect, it } from 'vitest'

import { groupByLocation } from './locations'
import { listPicks } from './projects'
import type { Part, ProjectLine } from './types'

const line = (id: string, needed: number, quantity: number, location: string | null = null, note = '') =>
  ({ component: { id, quantity, location } as Part, needed, note }) as ProjectLine

describe('the pick list of a build', () => {
  it('has each part once, and no more than there is', () => {
    const picks = listPicks([line('A', 4, 10, null, 'R1'), line('B', 3, 1), line('A', 8, 10, null, 'R2')])
    expect(picks.map(({ part, needed, available, notes }) => [part.id, needed, available, notes])).toEqual([
      ['A', 12, 10, ['R1', 'R2']],
      ['B', 3, 1, []],
    ])
  })

  it('leaves out parts that are not in the inventory, and goes drawer by drawer', () => {
    const missing = { component: null, part_number: 'NEW', needed: 1 } as ProjectLine
    const picks = listPicks([line('A', 1, 1), line('B', 1, 1, 'Drawer 10'), missing, line('C', 1, 1, 'Drawer 2')])
    expect(groupByLocation(picks).map(({ name, parts }) => [name, parts.map(({ part }) => part.id)])).toEqual([
      ['Drawer 2', ['C']],
      ['Drawer 10', ['B']],
      ['', ['A']],
    ])
  })
})
