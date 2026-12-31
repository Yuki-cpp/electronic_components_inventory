import { expect, test } from 'vitest'

import { compareProjectsUrl, costOf, describeDifference, isCostOpen, type ProjectCost } from './project-compare'

const heat = { show: (value: number) => `${value} W`, more: 'more', less: 'less', better: 'less' } as const

test('a difference says how much, and whether that is better', () => {
  expect(describeDifference(2, 1.5, heat)).toEqual({ text: '0.5 W less (−25%)', verdict: 'better' })
  expect(describeDifference(2, 3, heat)).toEqual({ text: '1 W more (+50%)', verdict: 'worse' })
  expect(describeDifference(2, 3, { ...heat, better: 'neither' }).verdict).toBe('same')
  expect(describeDifference(0, 3, heat).text).toBe('3 W more')
  expect(describeDifference(2, 0, heat).text).toBe('2 W less (−100%)')
  expect(describeDifference(1000, 1001, heat).text).toBe('1 W more (less than 1%)')
  expect(describeDifference(1, 1 + 1e-9, heat)).toEqual({ text: 'No difference', verdict: 'same' })
  expect(describeDifference(null, 3, heat)).toEqual({ text: '', verdict: 'unknown' })
})

test('a much longer battery life is told in times', () => {
  const life = { ...heat, times: 'long', better: 'more' } as const
  expect(describeDifference(20, 70, life)).toEqual({ text: '3.5 times as long', verdict: 'better' })
  expect(describeDifference(70, 20, life)).toEqual({ text: '50 W less (−71%)', verdict: 'worse' })
})

test('the cost of a part is found by its ID, or else by its number', () => {
  const price = { supplier: 'digikey', total: '$1', unit: '$1', note: '' } as const
  const cost: ProjectCost = { total: '$2', amount: 2, priced: 2, unpriced: [], parts: { LDO: price, '#sd card': price } }
  const part = { part_number: 'SD card', description: '', quantity: 1, note: '' }
  expect(costOf(cost, { ...part, component_id: null })).toBe(price)
  expect(costOf(cost, { ...part, component_id: 'LDO' })).toBe(price)
  expect(costOf(cost, { ...part, component_id: 'MCU' })).toBeUndefined()
  expect(costOf(undefined, part)).toBeUndefined()
})

test('costs cannot be judged while a part that only one project has is without a price', () => {
  const side = (...unpriced: string[]): ProjectCost => ({ total: '$1', amount: 1, priced: 1, unpriced, parts: {} })
  const costs = { difference: null, can_compare: true, problem: '' }
  expect(isCostOpen({ ...costs, first: side('A'), second: side('A') })).toBe(false)
  expect(isCostOpen({ ...costs, first: side('A'), second: side('A', 'B') })).toBe(true)
  expect(isCostOpen({ ...costs, first: side('A'), second: side() })).toBe(true)
})

test('the address names one project or both', () => {
  expect(compareProjectsUrl(1)).toBe('/projects/compare?first=1')
  expect(compareProjectsUrl(1, 2)).toBe('/projects/compare?first=1&second=2')
})
