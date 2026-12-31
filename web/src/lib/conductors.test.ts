import { describe, expect, it } from 'vitest'

import { drawingScale, explainSize, lengthInput, showLoss, showVoltage, showWidth, type Sizes, type Trace } from './conductors'

const trace = (changes: Partial<Trace> = {}): Trace => ({
  width_mm: 0.3,
  heat_width_mm: 0.3,
  loss_width_mm: null,
  set_by: 'heat',
  rise_c: 10,
  is_beyond: false,
  resistance_ohm: null,
  loss_v: null,
  loss_percent: null,
  loss_w: null,
  ...changes,
})

describe('the size of traces and cables', () => {
  it('is shown without needless digits', () => {
    expect(showWidth(0.30000000000000004)).toBe('0.3 mm')
    expect(showVoltage(0.0234)).toBe('23.4 mV')
    expect(showVoltage(0.0000031)).toBe('3.1 µV')
    expect(showLoss(trace())).toBe('')
    expect(showLoss(trace({ loss_v: 0.0234 }))).toBe('23.4 mV')
    expect(showLoss(trace({ loss_v: 0.0234, loss_percent: 0.709 }))).toBe('23.4 mV (0.71%)')
    expect(showLoss(trace({ loss_v: 1e-5, loss_percent: 0.0003 }))).toBe('10 µV (under 0.01%)')
  })

  it('has lengths the way they are typed', () => {
    expect(lengthInput(null, 'mm')).toBe('')
    expect(lengthInput('50', 'mm')).toBe('50 mm')
    expect(lengthInput('300', 'cm')).toBe('30 cm')
    expect(lengthInput('1500', 'cm')).toBe('1.5 m')
  })

  it('says what sets it', () => {
    expect(explainSize(trace({ set_by: 'loss' }))).toContain('loss')
    expect(explainSize(trace({ set_by: 'board' }))).toContain('board maker')
  })

  it('is drawn as large as the widest allows', () => {
    const sizes: Sizes = { outer: trace(), inner: trace({ width_mm: 5 }), cable: null }
    expect(drawingScale(sizes, 200, 100)).toBe(40)
    expect(drawingScale({ ...sizes, inner: trace() }, 200, 100)).toBe(120)
    expect(drawingScale({ ...sizes, inner: trace(), cable: { ...trace(), awg: 10, area_mm2: Math.PI, rated_a: 15, set_by: 'heat' } }, 200, 100)).toBe(50)
  })
})
