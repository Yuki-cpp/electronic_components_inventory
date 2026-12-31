import { describe, expect, test } from 'vitest'

import {
  arrange,
  buildTray,
  findPlace,
  isInside,
  judge,
  listPieces,
  overlaps,
  suggestBoard,
  touchesBoard,
  toRect,
  type Board,
  type Rect,
  type Size,
} from './tray'

const BOARD: Board = { shape: 'rectangle', width: 40, height: 20 }
const ROUND: Board = { shape: 'round', width: 40, height: 40 }
const rect = (x: number, y: number, width = 10, depth = 10, turn = 0): Rect => ({ x, y, width, depth, turn })

describe('overlapping', () => {
  test('counts turned rectangles as they lie', () => {
    expect(overlaps(rect(0, 0), rect(9, 0))).toBe(true)
    expect(overlaps(rect(0, 0), rect(10, 0))).toBe(false)
    // Turned by 45 degrees, a square reaches further to the sides and less to the corners.
    expect(overlaps(rect(0, 0), rect(11.5, 0, 10, 10, 45))).toBe(true)
    expect(overlaps(rect(0, 0, 10, 10, 45), rect(9, 9, 10, 10, 0))).toBe(false)
  })
  test('can ask for a gap', () => {
    expect(overlaps(rect(0, 0), rect(10.3, 0), 0.5)).toBe(true)
    expect(overlaps(rect(0, 0), rect(10.5, 0), 0.5)).toBe(false)
  })
})

describe('the board', () => {
  test('tells what is on it, and what is over its edge', () => {
    expect(isInside(rect(15, 5), BOARD)).toBe(true)
    expect(isInside(rect(16, 5), BOARD)).toBe(false)
    expect(touchesBoard(rect(24, 0), BOARD)).toBe(true)
    expect(touchesBoard(rect(26, 0), BOARD)).toBe(false)
  })
  test('can be round', () => {
    expect(isInside(rect(0, 14), ROUND)).toBe(true)
    expect(isInside(rect(14, 14), ROUND)).toBe(false)
    expect(touchesBoard(rect(14, 14), ROUND)).toBe(true)
    expect(touchesBoard(rect(19.5, 19.5), ROUND)).toBe(false)
    expect(touchesBoard(rect(18.5, 18.5, 10, 10, 45), ROUND)).toBe(false)
  })
  test('is suggested with room for all parts', () => {
    expect(suggestBoard([])).toEqual({ shape: 'rectangle', width: 30, height: 20 })
    const { width, height } = suggestBoard(Array.from({ length: 20 }, (): Size => [10, 10, 1]))
    expect(width * height).toBeGreaterThan(6000)
    expect(suggestBoard([[90, 2, 1]]).width).toBeGreaterThanOrEqual(94)
  })
})

describe('pieces', () => {
  test('are cut to a number that can be shown, but no part goes missing', () => {
    expect(listPieces([{ key: '1', quantity: 2 }]).map(({ key }) => key)).toEqual(['1.0', '1.1'])
    const many = listPieces([{ key: '1', quantity: 5000 }, { key: '2', quantity: 3 }], 100)
    expect(many.length).toBeLessThanOrEqual(100)
    expect(many.filter(({ part }) => part === '2')).toHaveLength(3)
  })
})

describe('placing', () => {
  const sizes: Record<string, Size> = { chip: [10, 10, 2], small: [2, 1, 0.5] }
  const pieces = listPieces([{ key: 'small', quantity: 30 }, { key: 'chip', quantity: 2 }])

  test.each([BOARD, ROUND])('puts everything where it fits on a $shape board', (board) => {
    const mine = { 'chip.0': [0, 0, 45] as [number, number, number] }
    const { pieces: places, left } = arrange(pieces, sizes, mine, board)
    expect(left).toBe(0)
    expect(places['chip.0']).toEqual([0, 0, 45])
    const verdict = judge(pieces, sizes, places, board)
    expect(verdict).toMatchObject({ placed: 32, tallest: 2 })
    expect(verdict.overlapping.size + verdict.overEdge.size).toBe(0)
  })
  test('says how many are left', () => {
    const { pieces: places, left } = arrange(pieces, { ...sizes, chip: [18, 18, 2] }, {}, { ...BOARD, width: 20 })
    expect(left).toBe(31)
    expect(Object.keys(places)).toEqual(['chip.0'])
  })
  test('turns a part that only fits the other way', () => {
    expect(findPlace([18, 30, 1], [], BOARD)).toMatchObject({ 2: 90 })
    expect(findPlace([30, 30, 1], [], BOARD)).toBeNull()
  })
  test('finds what overlaps and what sticks out', () => {
    const verdict = judge(pieces, sizes, { 'chip.0': [0, 0, 0], 'chip.1': [5, 0, 0], 'small.0': [20, 0, 0] }, BOARD)
    expect([...verdict.overlapping]).toEqual(['chip.0', 'chip.1'])
    expect([...verdict.overEdge]).toEqual(['small.0'])
    expect(verdict.covered).toBeCloseTo(202 / 800)
  })
})

test('the tray has room for every piece, in front of the board', () => {
  const sizes: Record<string, Size> = { a: [2, 1, 1], b: [51, 21, 4], c: [10, 10, 2], d: [1, 0.5, 0.4] }
  const parts = [{ key: 'a', quantity: 120 }, { key: 'b', quantity: 1 }, { key: 'c', quantity: 7 }, { key: 'd', quantity: 3 }]
  const pieces = listPieces(parts)
  const tray = buildTray(pieces, sizes, BOARD)
  const rects = pieces.map(({ key, part }) => toRect(tray.slots[key], sizes[part]))
  rects.forEach((one, index) => {
    const own = tray.compartments.find(({ part }) => part === pieces[index].part)!
    expect(Math.abs(one.x - own.x - own.width / 2) + one.width / 2).toBeLessThanOrEqual(own.width / 2)
    expect(Math.abs(one.y - own.y - own.depth / 2) + one.depth / 2).toBeLessThanOrEqual(own.depth / 2)
    expect(rects.slice(index + 1).some((other) => overlaps(one, other))).toBe(false)
    expect(touchesBoard(one, BOARD)).toBe(false)
  })
  for (const { x, y, width, depth } of tray.compartments) {
    expect(x).toBeGreaterThanOrEqual(tray.x)
    expect(x + width).toBeLessThanOrEqual(tray.x + tray.width + 1e-6)
    expect(y - tray.label).toBeGreaterThanOrEqual(tray.y)
    expect(y + depth).toBeLessThanOrEqual(tray.y + tray.depth)
  }
})
