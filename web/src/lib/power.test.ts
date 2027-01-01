import { describe, expect, it } from 'vitest'

import { currentInput, loadInput, nameLoads, railsBelow, railTree, showCurrent, showDuration, showPower, type Load, type Rail } from './power'

const rail = (id: number, fed_by: number | null) => ({ id, fed_by }) as Rail

describe('currents and powers', () => {
  it('are shown in the unit that suits them', () => {
    expect([0, 1.234, 0.0495, 0.001, 0.0000035, 5e-8].map(showCurrent)).toEqual(['0 A', '1.23 A', '49.5 mA', '1 mA', '3.5 µA', '50 nA'])
    expect(showPower(0.0383)).toBe('38.3 mW')
  })

  it('go back into their fields with every digit', () => {
    expect(['0.0123456', '0.000007', '1500', null].map(currentInput)).toEqual(['12.3456 mA', '7 µA', '1500 A', ''])
    expect(loadInput({ rail_id: 3, current_a: '0.005', sleep_current_a: null, active_percent: '10' })).toEqual({
      rail_id: '3',
      current_a: '5 mA',
      sleep_current_a: '',
      active_percent: '10',
    })
  })
})

describe('the battery life', () => {
  it('is shown in the unit that suits it', () => {
    expect([0.5, 1, 20, 72, 2000, 26298, 1e9].map(showDuration)).toEqual([
      '30 minutes',
      '1 hour',
      '20 hours',
      '3 days',
      '2.7 months',
      '3 years',
      'More than 100 years',
    ])
  })
})

describe('the rails', () => {
  const rails = [rail(1, null), rail(2, 4), rail(3, 1), rail(4, 1)]
  it('come after what feeds them', () => {
    expect(railTree(rails).map(({ rail, depth }) => [rail.id, depth])).toEqual([[1, 0], [3, 1], [4, 1], [2, 2]])
  })
  it('know which ones cannot feed them', () => {
    expect([...railsBelow(rails, 4)]).toEqual([4, 2])
  })
})

describe('the panels of the parts', () => {
  const load = (line_id: number, component_id: string | null, part_number = component_id ?? '') => ({ line_id, component_id, module_id: null, part_number }) as Load

  it('of the same part are next to each other, with a number', () => {
    const named = nameLoads([load(1, 'LED'), load(2, 'MCU'), load(3, null, 'Motor'), load(4, 'LED'), load(5, null, 'motor')])
    expect(named.map(({ load: { line_id }, name, first }) => [line_id, name, first?.line_id])).toEqual([
      [1, 'LED (group 1)', undefined],
      [4, 'LED (group 2)', 1],
      [2, 'MCU', undefined],
      [3, 'Motor (group 1)', undefined],
      [5, 'motor (group 2)', 3],
    ])
  })
})
