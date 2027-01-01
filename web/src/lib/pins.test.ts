import { expect, test } from 'vitest'

import { addFunctions, findPins, optionsLabel, splitFunctions, pinArea, pinFrame, pinsToCheck, pinTitle, pitchOf, shortLabel, textBox, textsOf, withRoom, type Pin, type PinPlace, type Side } from './pins'
import type { DrawingText } from './types'

const place = (side: Side, x: number, y: number): PinPlace => ({ view: 0, tip: [x, y], end: side === 'left' ? [x + 2, y] : [x - 2, y], side })
const pin = (number: string, name: string, more: Partial<Pin> = {}): Pin => ({
  number, name, type: 'bidirectional', can_be: [], functions: [], places: [], is_missing: false, ...more,
})

test('a pin is called by its name and number', () => {
  expect(pinTitle(pin('42', 'PB6'))).toBe('PB6 (pin 42)')
  expect(pinTitle(pin('3', ''))).toBe('Pin 3')
  expect(pinTitle(pin('3', '3'))).toBe('Pin 3')
})

test('labels are cut to fit beside a pin', () => {
  expect(shortLabel(['SDA', 'Red LED'])).toBe('SDA + Red LED')
  expect(shortLabel(['A very long function name'])).toHaveLength(16)
})

test('what a pin can be is shown by its first function and how many more there are', () => {
  expect(optionsLabel([])).toBe('')
  expect(optionsLabel(['I2C1_SCL'])).toBe('I2C1_SCL')
  expect(optionsLabel(['I2C1_SCL', 'TIM4_CH1', 'USART1_TX'])).toBe('I2C1_SCL +2')
  expect(optionsLabel(['A very long function name', 'B'])).toBe('A very long … +1')
  expect(optionsLabel(['A very long function name', 'B']).length).toBeLessThanOrEqual(16)
})

test('typed functions are split and added once, in their order', () => {
  expect(splitFunctions(' I2C1_SCL, TIM4_CH1;\nUSART1_TX,, ')).toEqual(['I2C1_SCL', 'TIM4_CH1', 'USART1_TX'])
  expect(addFunctions(['SDA', 'TX'], ['tx', 'RX', 'rx'])).toEqual(['SDA', 'TX', 'RX'])
})

test('the drawing gets room only where pins are', () => {
  const view = withRoom({ name: '', box: [0, 0, 10, 20], shapes: [], texts: [] }, new Set<Side>(['left', 'bottom']))
  expect(view.box).toEqual([-17, 0, 27, 37])
})

test('the area of a pin has its label, and does not reach its neighbors', () => {
  const pitch = pitchOf([place('left', 0, 0), place('left', 0, 1.27), place('right', 30, 0.5)])
  expect(pitch).toBeCloseTo(1.27)
expect(pinArea(place('left', 0, 0), pitch)).toEqual({ x: -17, y: -0.635, width: 22, height: 1.27 })
  // A long name counts to its end.
  expect(pinArea(place('right', 30, 0), pitch, [[12, -1, 27, 1]])).toMatchObject({ x: 12, width: 35 })
  // Pins that lie on each other count as one.
  expect(pitchOf([place('left', 0, 0), place('left', 0, 0)])).toBe(2.54)
})

test('pins are found by number, name and function, and only warnings mark them', () => {
  const pins = [pin('1', 'PB6', { can_be: ['I2C1_SCL'] }), pin('2', 'PB7', { functions: ['Red LED'] })]
  expect(findPins(pins, 'scl').map(({ number }) => number)).toEqual(['1'])
  expect(findPins(pins, 'pb red').map(({ number }) => number)).toEqual(['2'])
  const checks = [{ pins: ['1'], text: '', is_warning: true }, { pins: ['2'], text: '', is_warning: false }]
  expect([...pinsToCheck(checks)]).toEqual(['1'])
})

test('the frame of a pin holds its line, name, number and label, and nothing more', () => {
  const text = (style: string, x: number, y: number, more: Partial<DrawingText> = {}): DrawingText => ({
    style, runs: [['A', false]], x, y, size: 1, angle: 0, anchor: 'end', baseline: 'middle', ...more,
  })
  const number = { anchor: 'middle', baseline: 'bottom' } as const
  const texts = [text('field', 28.5, 0), text('name', 27.5, 0), text('name', 27.5, 2.54), text('number', 29, -0.25, number), text('name', 2.5, 0, { anchor: 'start' })]
  const right = place('right', 30, 0)
  expect(textsOf(right, texts)).toEqual([1, 3])
  expect(textsOf(place('left', 0, 0), texts)).toEqual([4])
  const boxes = [textBox(texts[1], 10), textBox(texts[3], 1)]
  expect(boxes[0]).toEqual([17.5, -0.5, 27.5, 0.6])
  const frame = pinFrame(right, boxes, 0, 1.6, 2.54)
  expect([frame.x, frame.x + frame.width]).toEqual([17.15, 30.35])
  // Its height is that of one row, less a gap.
  expect(frame.y).toBeCloseTo(-1.52)
  expect(frame.height).toBeCloseTo(2.39)
  // A label makes it longer, by just as much as it needs.
  expect(pinFrame(right, boxes, 4, 1.6, 2.54).width - frame.width).toBeCloseTo(4.8)
  // A text that runs upwards.
  const [x0, y0, x1, y1] = textBox(text('name', 5, 5, { angle: -90, anchor: 'start' }), 8)
  expect([x0, y0, x1, y1].map((value) => Math.round(value * 10) / 10)).toEqual([4.5, -3, 5.6, 5])
})

test('the frame of a pin stays off the texts of the pins beside it', () => {
  // As in KiCad: the letters are 1.27 mm high, and the pins 2.54 mm apart.
  const at = (y: number): DrawingText[] => [
    { style: 'name', runs: [['PA1', false]], x: 3, y, size: 1.27, angle: 0, anchor: 'start', baseline: 'middle' },
    { style: 'number', runs: [['4', false]], x: 1, y: y - 0.25, size: 1.27, angle: 0, anchor: 'middle', baseline: 'bottom' },
  ]
  const [[above], own, [, below]] = [at(-2.54), at(0), at(2.54)]
  const boxes = own.map((text) => textBox(text, 5))
  const { y, height } = pinFrame(place('left', 0, 0), boxes, 4, 1.6, 2.54)
  expect(y).toBeGreaterThan(above.y + 1.27 / 2)
  expect(y + height).toBeLessThan(below.y - 1.27)
  // Its own number and name are still inside.
  expect(y).toBeLessThan(own[1].y - 1.27)
  expect(y + height).toBeGreaterThan(own[0].y + 1.27 / 2)
})
