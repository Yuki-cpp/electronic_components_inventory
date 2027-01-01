import { describe, expect, it } from 'vitest'

import { blockOf, chipsOf, freeSpot, heightOf, leftOver, listWires, placeSupplies, placeWires, planConnection, stateOf, WIDTH, type Block, type Connection, type Diagram, type Supply } from './diagram'
import type { ProjectLine } from './types'

const line = (id: number, quantity = 1, missing = 0, type = 'Others') =>
  ({ id, quantity, missing, part_number: `P${id}`, component: { component_type: type } }) as ProjectLine
const block = (id: number, parts: [number, number][] = [], more: Partial<Block> = {}): Block => ({
  id,
  name: `B${id}`,
  kind: 'other',
  x: id * 300,
  y: 0,
  parts: parts.map(([line_id, quantity]) => ({ line_id, quantity })),
  ...more,
})
const bus = (id: number, kind: Connection['kind'], ...parts: [number, number, string][]): Connection => ({
  id,
  name: '',
  kind,
  parts: parts.map(([line_id, piece, role]) => ({ line_id, piece, role, part_number: `P${line_id}` })),
  checks: [],
})
const diagram = (blocks: Block[], more: Partial<Diagram> = {}): Diagram => ({ blocks, links: [], power: [], supplies: [], ...more })
const linesOf = (...lines: ProjectLine[]) => new Map(lines.map((one) => [one.id, one]))

describe('the blocks of a diagram', () => {
  it('are ready only when the stock has all of their parts', () => {
    const lines = linesOf(line(1), line(2, 1, 1))
    expect(stateOf(block(1), lines)).toBe('empty')
    expect(stateOf(block(1, [[1, 1]]), lines)).toBe('ready')
    expect(stateOf(block(1, [[1, 1], [2, 1]]), lines)).toBe('short')
  })

  it('leave over the pieces that are in none of them', () => {
    const left = leftOver([line(1, 5), line(2, 1), line(3, 2)], [block(1, [[1, 2], [2, 1]]), block(2, [[1, 1]])])
    expect(left.map(({ line: { id }, quantity }) => [id, quantity])).toEqual([[1, 2], [3, 2]])
  })

  it('get a place where they cover no other', () => {
    const first = block(1, [], freeSpot([]))
    const second = freeSpot([first])
    expect(second.x >= first.x + WIDTH || second.y >= first.y + heightOf(first)).toBe(true)
  })
})

describe('a supply that no part makes', () => {
  const supply = (rail_id: number, more: Partial<Supply> = {}): Supply => ({
    id: -rail_id, rail_id, name: 'USB', kind: 'source', voltage_v: '5', max_current_a: null, battery_mah: null, x: null, y: null, ...more,
  })

  it('gets a free place at the left, unless the user moved it', () => {
    const blocks = [block(1, [], { x: 40, y: 40 }), block(2, [], { x: 340, y: 40 })]
    const [first, second, moved] = placeSupplies([supply(1), supply(2), supply(3, { x: 600, y: 20 })], blocks)
    expect([first.x, second.x]).toEqual([40, 40])
    expect(first.y).toBeGreaterThanOrEqual(40 + heightOf(blocks[0]))
    expect(second.y).toBeGreaterThanOrEqual(first.y + heightOf(first))
    expect([moved.x, moved.y]).toEqual([600, 20])
  })

  it('is not placed where its wire would run behind another block', () => {
    const blocks = [block(1, [], { x: 40, y: 40 }), block(2, [], { x: 40, y: 260 })]
    const power = [{ rail_id: 7, name: 'USB', voltage_v: '5', from_block: -7, to_block: 1 }]
    // Below block 2, the wire to block 1 would look as if it came from block 2.
    expect(placeSupplies([supply(7)], [blocks[0], { ...blocks[1], y: 140 }], power)[0].x).toBe(340)
    // Between the two there is room.
    expect(placeSupplies([supply(7)], [blocks[0], { ...blocks[1], y: 400 }], power)[0].x).toBe(40)
  })

  it('is joined to the blocks it supplies', () => {
    const blocks = [block(1)]
    const supplies = [supply(7)]
    const wires = listWires(diagram(blocks, { supplies, power: [{ rail_id: 7, name: 'USB', voltage_v: '5', from_block: -7, to_block: 1 }] }))
    expect(placeWires(wires, [...blocks, ...placeSupplies(supplies, blocks)]).map(({ from, to, label }) => [from, to, label])).toEqual([[-7, 1, 'USB']])
  })
})

describe('the lines of a diagram', () => {
  it('follow the chips of a bus, from its controller to each other block once', () => {
    const blocks = [block(1, [[1, 1]]), block(2, [[2, 2]]), block(3, [[2, 1], [1, 1]])]
    expect(blockOf(blocks, 2, 2)).toBe(2)
    expect(blockOf(blocks, 2, 3)).toBe(3)
    expect(blockOf(blocks, 2, 4)).toBe(null)
    const wires = listWires(diagram(blocks), [bus(7, 'i2c', [2, 1, 'device'], [2, 2, 'device'], [2, 3, 'device'], [1, 1, 'controller'])])
    expect(wires.map(({ from, to, label }) => [from, to, label])).toEqual([[1, 2, 'I²C'], [1, 3, 'I²C']])
  })

  it('replace a planned line of the same kind between the same blocks', () => {
    const blocks = [block(1, [[1, 1]]), block(2, [[2, 1]])]
    const link = { id: 1, from_block: 2, to_block: 1, kind: 'i2c' as const, label: '' }
    const links = [link, { ...link, id: 2, kind: 'other' as const, label: 'IRQ' }]
    expect(listWires(diagram(blocks, { links })).map(({ label }) => label)).toEqual(['I²C', 'IRQ'])
    const wires = listWires(diagram(blocks, { links }), [bus(7, 'i2c', [1, 1, 'controller'], [2, 1, 'device'])])
    expect(wires.map(({ key }) => key)).toEqual(['bus 7 1 2', 'link 2'])
  })

  it('lie side by side between the same blocks', () => {
    const blocks = [block(1), block(2)]
    const link = { from_block: 1, to_block: 2, kind: 'other' as const, label: '' }
    const placed = placeWires(listWires(diagram(blocks, { links: [{ ...link, id: 1 }, { ...link, id: 2, from_block: 2, to_block: 1 }] })), blocks)
    expect(Math.abs(placed[0].y - placed[1].y)).toBeGreaterThan(20)
    expect(placed[0].x).toBe(placed[1].x)
  })

  it('keep their label out from behind a block in between', () => {
    const blocks = [block(1), block(2), block(3)]
    const [wire] = placeWires(listWires(diagram(blocks, { links: [{ id: 1, from_block: 1, to_block: 3, kind: 'other', label: 'IRQ' }] })), blocks)
    expect(wire.x < blocks[1].x || wire.x > blocks[1].x + WIDTH).toBe(true)
  })
})

describe('linking two chips', () => {
  const blocks = [block(1, [[1, 1]], { kind: 'controller' }), block(2, [[3, 4], [2, 1]], { kind: 'sensor' }), block(3, [[2, 1]])]
  const lines = linesOf(line(1), line(2, 2), line(3, 4, 0, 'Resistors'))
  const [mcu] = chipsOf(blocks[0], blocks, lines)
  const [sensor] = chipsOf(blocks[1], blocks, lines)
  const [other] = chipsOf(blocks[2], blocks, lines)

  it('offers the chips before the resistors, each piece by itself', () => {
    expect([sensor.name, sensor.isChip, other.name, other.piece]).toEqual(['P2 (1)', true, 'P2 (2)', 2])
  })

  it('makes a new bus with the microcontroller in control', () => {
    const plan = planConnection([], 'i2c', '', [sensor, mcu])
    expect(plan.parts.map(({ line_id, role }) => [line_id, role])).toEqual([[2, 'device'], [1, 'controller']])
    expect(planConnection([], 'uart', '', [sensor, mcu]).parts.map(({ role }) => role)).toEqual(['both', 'both'])
  })

  it('joins the bus that one of them is on', () => {
    const i2c = bus(7, 'i2c', [1, 1, 'controller'], [2, 1, 'device'])
    const plan = planConnection([i2c], 'i2c', '', [mcu, other])
    expect([plan.join?.id, plan.isDone, plan.parts]).toEqual([7, false, [{ line_id: 2, piece: 2, role: 'device' }]])
    expect(planConnection([i2c], 'i2c', '', [mcu, sensor]).isDone).toBe(true)
    expect(planConnection([i2c], 'spi', '', [mcu, sensor]).join).toBeUndefined()
    // A UART joins two chips, so another pair gets its own.
    expect(planConnection([{ ...i2c, kind: 'uart' }], 'uart', '', [mcu, other]).join).toBeUndefined()
  })
})
