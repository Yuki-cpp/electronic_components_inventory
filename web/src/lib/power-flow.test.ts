import { describe, expect, it } from 'vitest'

import { bandPath, fitText, layoutFlow, type FlowLink, type FlowNode } from './power-flow'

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
    const middles = layout.nodes
      .filter(({ isLast }) => isLast)
      .map(({ y, height }) => y + height / 2)
      .sort((a, b) => a - b)
    for (let index = 1; index < middles.length; index++) expect(middles[index]).toBeGreaterThanOrEqual(middles[index - 1] + 34)
    // Each label is inside the picture.
    for (const node of layout.nodes.filter(({ isLast }) => isLast)) expect(node.y + node.height / 2).toBeGreaterThanOrEqual(17)
  })

  it('takes a band that skips a column above the nodes there, and one to the heat below them', () => {
    const chain = [node('bat', 'source', 1), node('buck', 'rail', 0.8), node('ldo', 'rail', 0.4), node('can', 'part', 0.3), node('mcu', 'part', 0.3), node('heat', 'heat', 0.3)]
    const flows = [link('bat', 'buck', 1), link('buck', 'can', 0.3), link('buck', 'ldo', 0.5), link('buck', 'heat', 0.2), link('ldo', 'mcu', 0.3), link('ldo', 'heat', 0.1)]
    const layout = layoutFlow({ nodes: chain, links: flows }, 900)
    const ldo = layout.nodes.find(({ id }) => id === 'ldo')!
    expect(ldo.column).toBe(2)
    const can = layout.links.find(({ target }) => target === 'can')!
    expect(can.through).toHaveLength(1)
    expect(can.through[0].x).toBe(ldo.x)
    // The band and the label above the rail fit before the rail starts.
    expect(can.through[0].y + can.width).toBeLessThanOrEqual(ldo.y - 18)
    const heat = layout.links.find(({ source, target }) => source === 'buck' && target === 'heat')!
    expect(heat.through[0].y).toBeGreaterThanOrEqual(ldo.y + ldo.height)
    expect(layout.links.find(({ target }) => target === 'mcu')!.through).toEqual([])
    expect(bandPath(can)).toContain(`L${ldo.x + 14},${can.through[0].y}`)
  })

  it('puts the parts in the order in which their bands arrive, so that those do not cross', () => {
    const rails = [node('bat', 'source', 3), node('usb', 'source', 1), node('buck', 'rail', 1), node('ldo', 'rail', 0.5)]
    const parts = [node('small', 'part', 0.1), node('usb-part', 'part', 1), node('large', 'part', 1.9), node('buck-part', 'part', 0.5), node('ldo-part', 'part', 0.5)]
    const flows = [link('bat', 'small', 0.1), link('usb', 'usb-part', 1), link('bat', 'large', 1.9), link('bat', 'buck', 1), link('buck', 'ldo', 0.5), link('buck', 'buck-part', 0.5), link('ldo', 'ldo-part', 0.5)]
    const layout = layoutFlow({ nodes: [...rails, ...parts], links: flows }, 900)
    const arriving = layout.links.filter(({ through }) => through.length).sort((a, b) => a.through.at(-1)!.y - b.through.at(-1)!.y)
    expect(arriving).toHaveLength(4)
    for (let index = 1; index < arriving.length; index++) expect(arriving[index].y1).toBeGreaterThan(arriving[index - 1].y1)
  })

  it('cuts a label that would not fit', () => {
    expect(fitText('AMS1117-3.3', 176)).toBe('AMS1117-3.3')
    const cut = fitText('TINY-SENSOR-WITH-A-VERY-LONG-PART-NUMBER-INDEED', 176)
    expect(cut.endsWith('…')).toBe(true)
    expect(cut.length).toBeLessThanOrEqual(26)
  })

  it('ignores links to nodes that are not there, and draws a closed band', () => {
    const layout = layoutFlow({ nodes: [node('bat', 'source', 0)], links: [link('bat', 'nothing', 1)] }, 640)
    expect(layout.links).toEqual([])
    expect(bandPath({ x0: 0, x1: 10, y0: 0, y1: 5, width: 2 })).toBe('M0,0 C5,0 5,5 10,5 L10,7 C5,7 5,2 0,2 Z')
  })
})
