import { expect, test } from 'vitest'

import { findPins, pinArea, pinsToCheck, pinTitle, pitchOf, shortLabel, withRoom, type Pin, type PinPlace, type Side } from './pins'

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

test('the drawing gets room only where pins are', () => {
  const view = withRoom({ name: '', box: [0, 0, 10, 20], shapes: [], texts: [] }, new Set<Side>(['left', 'bottom']))
  expect(view.box).toEqual([-17, 0, 27, 37])
})

test('the area of a pin has its label, and does not reach its neighbors', () => {
  const pitch = pitchOf([place('left', 0, 0), place('left', 0, 1.27), place('right', 30, 0.5)])
  expect(pitch).toBeCloseTo(1.27)
  expect(pinArea(place('left', 0, 0), pitch)).toEqual({ x: -17, y: -0.635, width: 25, height: 1.27 })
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
