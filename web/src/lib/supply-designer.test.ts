import { describe, expect, it } from 'vitest'

import { bestOf, CARD, depthOf, fitCards, fromPreset, isComplete, layoutDesign, toNeeds, toQuestion, wireWidth, type Design, type DesignRail } from './supply-designer'

const rail = (node: number, fed_by: number | null, voltage_v: number, current_a = 0.1): DesignRail => ({
  node,
  need: node,
  fed_by,
  voltage_v,
  current_a,
  limit_a: null,
  percent: null,
  heat_w: 0,
  notes: [],
  regulator: null,
})

describe('the drawing of a design', () => {
  const rails = [rail(0, 1, 1.8), rail(1, null, 5), rail(2, 1, 3.3), rail(3, null, 12)]
  const { nodes, wires, width, height } = layoutDesign({ rails })
  const at = (node: number | null) => nodes.find((place) => (place.rail?.node ?? null) === node)!

  it('puts every voltage one column after what feeds it, the highest at the top', () => {
    expect(at(null).x).toBe(0)
    expect(at(1).x).toBe(at(3).x)
    expect(at(0).x).toBe(at(2).x)
    expect(at(0).x).toBe(at(1).x + CARD.width + CARD.wire)
    expect(at(3).y).toBeLessThan(at(2).y)
    expect(at(2).y).toBeLessThan(at(0).y)
  })

  it('fits everything without two cards on each other', () => {
    for (const node of nodes) {
      expect(node.x + node.width).toBeLessThanOrEqual(width)
      expect(node.y + CARD.height).toBeLessThanOrEqual(height)
      for (const other of nodes) if (other !== node && other.x === node.x) expect(Math.abs(other.y - node.y)).toBeGreaterThanOrEqual(CARD.height + CARD.gap)
    }
  })

  it('has one wire to each voltage, with the power that goes in, heat included', () => {
    expect(wires.map(({ from, to }) => [to, from]).sort()).toEqual([
      [0, 1],
      [1, null],
      [2, 1],
      [3, null],
    ])
    const { wires: hot } = layoutDesign({ rails: [{ ...rail(0, null, 5), heat_w: 0.25 }] })
    expect(hot[0].power_w).toBeCloseTo(0.75)
  })

  it('fills the width it has, and only scrolls when the cards would get too narrow to read', () => {
    expect(depthOf({ rails })).toBe(2)
    for (const room of [560, 700, 760, 900, 1100]) expect(layoutDesign({ rails }, fitCards({ rails }, room)).width).toBeLessThanOrEqual(room)
    expect(layoutDesign({ rails }, fitCards({ rails }, 1100)).width).toBeGreaterThan(1090)
    expect(fitCards({ rails }, 300).width).toBe(172)
    const one = { rails: [rail(0, null, 5)] }
    expect(layoutDesign(one, fitCards(one, 312)).width).toBeLessThanOrEqual(312)
  })

  it('draws a wire by its share of the power, and never too thin or too thick', () => {
    expect(wireWidth(5, 10)).toBe(5)
    expect(wireWidth(0, 10)).toBe(1.5)
    expect(wireWidth(20, 10)).toBe(10)
    expect(wireWidth(1, 0)).toBe(1.5)
  })
})

describe('the form of the designer', () => {
  const source = fromPreset({ key: 'usb', name: 'USB', voltage: '5', lowest: '4.5', highest: '5.5', max_current: '500 mA' })
  const need = { id: 0, voltage: '3.3 V', current: '100 mA', average: '', uses: [] }

  it('takes the needs of a project, with the average only where it is lower', () => {
    const uses = [{ line_id: 7, input: '', name: 'MCU', current_a: 0.08 }]
    const needs = toNeeds([
      { voltage_v: '3.3', current_a: 0.08, average_a: 0.002, uses },
      { voltage_v: '5.0', current_a: 0.5, average_a: 0.5, uses: [] },
    ])
    expect(needs.map(({ voltage, current, average }) => [voltage, current, average])).toEqual([
      ['3.3 V', '80 mA', '2 mA'],
      ['5 V', '500 mA', ''],
    ])
    expect(toQuestion('3', source, needs).needs[0].uses).toEqual([{ line_id: 7, input: '', rail_id: undefined }])
  })

  it('leaves out empty rows, and waits while one is half filled in', () => {
    const empty = { ...need, id: 1, voltage: '', current: '' }
    expect(toQuestion(undefined, source, [need, empty]).needs).toHaveLength(1)
    expect(isComplete(source, [need, empty])).toBe(true)
    expect(isComplete(source, [need, { ...empty, voltage: '5 V' }])).toBe(false)
    expect(isComplete({ ...source, voltage: ' ' }, [need])).toBe(false)
    expect(isComplete(source, [empty])).toBe(false)
  })
})

it('marks the best of a figure, unless the designs are as good as each other', () => {
  const designs = (...heat: number[]) => heat.map((heat_w) => ({ heat_w }) as Design)
  expect(bestOf(designs(0.4, 0.1, 0.2), ({ heat_w }) => heat_w)).toBe(0.1)
  expect(bestOf(designs(0.4, 0.1), ({ heat_w }) => heat_w, true)).toBe(0.4)
  expect(bestOf(designs(0.4, 0.4), ({ heat_w }) => heat_w)).toBeNull()
  expect(bestOf(designs(0.4), ({ heat_w }) => heat_w)).toBeNull()
})
