import { describe, expect, it } from 'vitest'

import { firstDecade, gainAt, phaseAt, readAt, showFrequency, showGain, showGains, showPhase, showShare } from './filter-curve'

describe('the frequency response of an RC filter', () => {
  it('loses 3 dB and turns by 45° at the cutoff frequency', () => {
    expect(gainAt(1, 'low')).toBeCloseTo(-3.0103, 4)
    expect(gainAt(1, 'high')).toBeCloseTo(-3.0103, 4)
    expect(phaseAt(1, 'low')).toBeCloseTo(-45)
    expect(phaseAt(1, 'high')).toBeCloseTo(45)
  })

  it('falls by 20 dB per decade on one side and passes the other', () => {
    expect(gainAt(1000, 'low') - gainAt(100, 'low')).toBeCloseTo(-20, 2)
    expect(gainAt(0.001, 'low')).toBeCloseTo(0, 4)
    expect(gainAt(0.001, 'high')).toBeCloseTo(-60, 4)
    expect(gainAt(1000, 'high')).toBeCloseTo(0, 4)
  })

  it('gives the lowest and highest gain with the tolerances', () => {
    const filter = { value: 1000, value_range: [800, 1250] as [number, number] }
    for (const pass of ['low', 'high'] as const) {
      const { gain, range } = readAt(2000, filter, pass)
      expect(range![0]).toBeLessThan(gain)
      expect(range![1]).toBeGreaterThan(gain)
    }
    expect(readAt(2000, { value: 1000, value_range: null }, 'low').range).toBeNull()
  })

  it('keeps the axis unless the frequency is nearer to another decade', () => {
    expect([400, 1000, 3000].map(firstDecade)).toEqual([1, 1, 1])
    expect([300, 4000].map(firstDecade)).toEqual([0, 2])
  })
})

it('writes frequencies, gains and phases', () => {
  expect([0.01, 1, 994.7, 999.9, 1592, 1e6, 1e10].map(showFrequency)).toEqual(['10 mHz', '1 Hz', '995 Hz', '1 kHz', '1.59 kHz', '1 MHz', '10 GHz'])
  expect(showGain(-3.01)).toBe('−3.0 dB')
  expect(showGain(-0.01)).toBe('0 dB')
  expect(showGains([-4.12, -2.2])).toBe('−4.1 to −2.2 dB')
  expect(showGains([-0.02, -0.01])).toBe('0 dB')
  expect(showPhase(-45)).toBe('−45°')
  expect(showShare(gainAt(1, 'low'))).toBe('71%')
  expect(showShare(0)).toBe('100%')
  expect(showShare(-60)).toBe('0.1%')
})
