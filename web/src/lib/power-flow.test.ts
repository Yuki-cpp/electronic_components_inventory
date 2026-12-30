import { describe, expect, it } from 'vitest'

import { bandPath, layoutFlow, type FlowLink, type FlowNode } from './power-flow'

const node = (id: string, kind: FlowNode['kind'], power_w: number): FlowNode => ({
  id,
  kind,
  label: id,
  detail: null,
  voltage_v: null,
  current_a: null,
  power_w,
})
const link = (source: string, target: string, power_w: number): FlowLink => ({ source, target, power_w, current_a: null })

describe('the layout of a power flow', () => {
  const nodes = [node('bat', 'source', 1), node('ldo', 'rail', 0.6), node('mcu', 'part', 0.4), node('led', 'part', 0.4), node('heat', 'heat', 0.2)]
  const links = [link('bat', 'ldo', 0.6), link('bat', 'led', 0.4), link('ldo', 'mcu', 0.4), link('ldo', 'heat', 0.2)]

  it('puts the sources first, each rail after its feeder, and the parts and the heat last', () => {
    const layout = layoutFlow({ nodes, links }, 900)
    const columns = Object.fromEntries(layout.nodes.map(({ id, column }) => [id, column]))
    expect(columns).toEqual({ bat: 0, ldo: 1, mcu: 2, led: 2, heat: 2 })
    expect(layout.nodes.find(({ id }) => id === 'heat')!.y).toBeGreaterThan(layout.nodes.find(({ id }) => id === 'mcu')!.y)
  })

  it('makes the bands as wide as their power, and stacks them on each node without gaps or overlaps', () => {
    const layout = layoutFlow({ nodes, links }, 900)
    const bands = layout.links.filter(({ source }) => source === 'bat').sort((a, b) => a.y0 - b.y0)
    expect(bands[0].width / bands[1].width).toBeCloseTo(bands[0].power_w / bands[1].power_w)
    expect(bands[1].y0).toBeCloseTo(bands[0].y0 + bands[0].width)
    const battery = layout.nodes.find(({ id }) => id === 'bat')!
    expect(bands[0].y0).toBe(battery.y)
    // Labels in the last column never overlap.
    const last = layout.nodes.filter(({ isLast }) => isLast).sort((a, b) => a.y - b.y)
    for (let index = 1; index < last.length; index++) expect(last[index].y).toBeGreaterThanOrEqual(last[index - 1].y + 34)
  })

  it('ignores links to nodes that are not there, and draws a closed band', () => {
    const layout = layoutFlow({ nodes: [node('bat', 'source', 0)], links: [link('bat', 'nothing', 1)] }, 640)
    expect(layout.links).toEqual([])
    expect(bandPath({ x0: 0, x1: 10, y0: 0, y1: 5, width: 2 })).toBe('M0,0 C5,0 5,5 10,5 L10,7 C5,7 5,2 0,2 Z')
  })
})
