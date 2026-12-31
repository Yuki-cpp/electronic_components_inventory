import { describe, expect, it } from 'vitest'

import { chipKey, freeChips, showOhm, suggestChips, toChips, troubles, type ProjectChip } from './connections'

const chip = (line_id: number, more: Partial<ProjectChip> = {}): ProjectChip => ({
  line_id,
  part_number: `P${line_id}`,
  component_id: null,
  module_id: null,
  description: '',
  pieces: 1,
  addresses: [],
  is_controller: false,
  speaks_i2c: false,
  is_shifter: false,
  channels: 0,
  is_passive: false,
  inputs: [],
  ...more,
})
const parts = [chip(1, { speaks_i2c: true, pieces: 2 }), chip(2, { is_controller: true }), chip(3), chip(4, { speaks_i2c: true, is_shifter: true })]

describe('connections', () => {
  it('starts an I²C bus with the chips that speak it', () => {
    expect(suggestChips('i2c', parts)).toEqual([2, 1])
    expect(suggestChips('uart', parts)).toEqual([2])
  })

  it('puts every piece on it, with one controller', () => {
    expect(toChips('i2c', parts, [1, 2]).map(({ line_id, piece, role }) => `${line_id}.${piece} ${role}`)).toEqual(['1.1 device', '1.2 device', '2.1 controller'])
    expect(toChips('uart', parts, [2])[0].role).toBe('both')
  })

  it('offers the next piece of each part', () => {
    const free = freeChips(parts, [{ line_id: 1, piece: 1 }, { line_id: 2, piece: 1 }])
    expect(free.map(({ part, piece }) => chipKey({ line_id: part.line_id, piece }))).toEqual(['1 2', '3 1', '4 1'])
  })

  it('marks each chip with its worst trouble', () => {
    const found = troubles([
      { level: 'problem', text: '', parts: [{ line_id: 1, piece: 1 }] },
      { level: 'unknown', text: '', parts: [{ line_id: 1, piece: 1 }, { line_id: 3, piece: 1 }] },
    ])
    expect([...found]).toEqual([['1 1', 'problem'], ['3 1', 'unknown']])
  })

  it('shows resistances', () => {
    expect([967, 4700, 23600, 1e6].map(showOhm)).toEqual(['970 Ω', '4.7 kΩ', '24 kΩ', '1 MΩ'])
  })
})
