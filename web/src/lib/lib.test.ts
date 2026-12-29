import { describe, expect, it, vi } from 'vitest'

import { ApiError, apiUrl, errorMessages, onSignedOut, request } from './api'
import { readDrop } from './dropped-files'
import { groupByLocation } from './locations'
import { copyForm, describeValues, readForm, writeForm } from './part-form'
import { sortParts } from './sort'
import { backToPart, count, detailsUrl, fileSize, formatError, joinNames, partUrl, safeUrl } from './text'
import type { ListedPart } from './types'

const part = (id: string, more: Partial<ListedPart> = {}) =>
  ({ id, description: '', quantity: 0, location: '', cad: {}, cells: [], ...more }) as unknown as ListedPart

const reply = (status: number, body: unknown) => vi.fn(async () => new Response(JSON.stringify(body), { status }))

describe('sorting', () => {
  const ids = (parts: ListedPart[]) => parts.map(({ id }) => id)

  it('orders numbers inside texts by their value', () => {
    const parts = [part('R10'), part('R9'), part('r1')]
    expect(ids(sortParts(parts, [], { column: 'Part number', isDown: false }))).toEqual(['r1', 'R9', 'R10'])
  })

  it('puts parts without a value last in both directions', () => {
    const parts = [part('none'), part('b', { location: 'B' }), part('a', { location: 'A' })]
    expect(ids(sortParts(parts, [], { column: 'Location', isDown: false }))).toEqual(['a', 'b', 'none'])
    expect(ids(sortParts(parts, [], { column: 'Location', isDown: true }))).toEqual(['b', 'a', 'none'])
  })

  it('keeps the order when the column is gone', () => {
    const parts = [part('b'), part('a')]
    expect(sortParts(parts, ['Color'], { column: 'Resistance', isDown: false })).toBe(parts)
    expect(sortParts(parts, [], null)).toBe(parts)
  })
})

describe('the part form', () => {
  it('sends only the fields of the chosen type', () => {
    const form = readForm({ component_type: 'LEDs', id: 'L1', led_color: 'Red', resistance_ohm: '100' })
    const sent = writeForm({ ...form, customFields: [{ name: ' ', value: '' }, { name: 'Lens', value: 'Clear' }] })
    expect(sent).toMatchObject({ component_type: 'LEDs', led_color: 'Red', size_code: '', location: '' })
    expect(sent).not.toHaveProperty('resistance_ohm')
    expect(sent.custom_fields).toEqual([{ name: 'Lens', value: 'Clear' }])
  })

  it('keeps a default when the app sends nothing for it', () => {
    expect(readForm({ capacitance_unit: '', quantity: '' }, { quantity: '1' }).values).toMatchObject({
      capacitance_unit: 'uF',
      quantity: '1',
    })
  })
})

describe('texts', () => {
  it('counts and joins', () => {
    expect(count(1, 'part')).toBe('1 part')
    expect(count(1200, 'part')).toBe('1,200 parts')
    expect(joinNames(['DigiKey', 'Mouser'], 'or')).toBe('DigiKey or Mouser')
    expect(joinNames([])).toBe('')
  })

  it('keeps special characters of a part number in links', () => {
    expect(new URLSearchParams(partUrl('A/B #1&2').split('?')[1]).get('selected')).toBe('A/B #1&2')
  })

  it('links to web pages only', () => {
    expect(safeUrl('https://example.com')).toBe('https://example.com')
    expect(safeUrl('javascript:alert(1)')).toBeUndefined()
    expect(safeUrl(' data:text/html,x')).toBeUndefined()
    expect(safeUrl(null)).toBeUndefined()
  })
})

describe('requests', () => {
  it('leaves empty values out of the address', () => {
    expect(apiUrl('parts', { q: '10 k', group: '', stock: undefined })).toBe('/api/parts?q=10+k')
  })

  it('marks changes, which another website cannot do', async () => {
    const fetch = reply(200, {})
    vi.stubGlobal('fetch', fetch)
    await request('parts')
    await request('part/stock', { method: 'POST', body: { delta: 1 } })
    const headers = (fetch.mock.calls as unknown as [string, RequestInit][]).map(([, options]) => options.headers)
    expect(headers).toEqual([{}, { 'X-Inventory': '1', 'Content-Type': 'application/json' }])
  })

  it('tells about the end of the session', async () => {
    vi.stubGlobal('fetch', reply(401, { error: 'Sign in first.' }))
    const listener = vi.fn()
    const stop = onSignedOut(listener)
    await expect(request('parts')).rejects.toThrow('Sign in first.')
    expect(listener).toHaveBeenCalledOnce()
    stop()
    await expect(request('parts')).rejects.toThrow(ApiError)
    expect(listener).toHaveBeenCalledOnce()
  })

  it('explains a program that was closed, and replies that are not JSON', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')))
    await expect(request('parts')).rejects.toThrow('The app does not answer')
    vi.stubGlobal('fetch', vi.fn(async () => new Response('<h1>', { status: 500 })))
    await expect(request('parts')).rejects.toThrow('Something went wrong in the app.')
    expect(errorMessages(new ApiError(400, { error: 'a', errors: ['b', 'c'] }))).toEqual(['b', 'c'])
  })
})

it('reads dropped folders with everything inside them', async () => {
  const file = (name: string) => ({ isDirectory: false, name, file: (done: (file: File) => void) => done(new File([], name)) })
  const folder = (...batches: unknown[][]) => ({
    isDirectory: true,
    createReader: () => ({ readEntries: (done: (entries: unknown[]) => void) => done(batches.shift() ?? []) }),
  })
  const inner = folder([file('b.step')])
  const items = [
    { kind: 'string' },
    { kind: 'file', webkitGetAsEntry: () => folder([file('a.kicad_sym'), file('readme.txt')], [inner]), getAsFile: () => null },
    { kind: 'file', webkitGetAsEntry: () => null, getAsFile: () => new File([], 'c.zip') },
  ]
  const files = await readDrop({ items } as unknown as DataTransfer)
  expect(files.map(({ name }) => name)).toEqual(['a.kicad_sym', 'b.step', 'c.zip'])
})

describe('descriptions from specifications', () => {
  const describeForm = (raw: Record<string, string>) => describeValues(readForm(raw).values)

  it('writes values the usual way', () => {
    const resistor = { component_type: 'Resistors', tolerance_percent: '1', power_w: '0.1', size_code: '0603' }
    expect(describeForm({ ...resistor, resistance_ohm: '4700' })).toBe('Resistor 4.7 kΩ ±1% 0.1 W 0603')
    expect(describeForm({ ...resistor, resistance_ohm: '4.7K' })).toBe('Resistor 4.7 kΩ ±1% 0.1 W 0603')
    expect(describeForm({ ...resistor, resistance_ohm: '0' })).toContain('0 Ω')
    expect(describeForm({ component_type: 'Capacitors', capacitance: '1', capacitance_unit: 'uF' })).toContain('1 μF')
    expect(describeForm({ component_type: 'Diodes', diode_type: 'Schottky' })).toMatch(/^Schottky diode/)
  })

  it('has none without specifications, and keeps a written one', () => {
    expect(describeForm({ component_type: 'Resistors' })).toBe('')
    expect(describeForm({ component_type: 'Others', size_code: '0603' })).toBe('')
    const form = readForm({ component_type: 'LEDs', led_color: 'Red', description: 'Mine' })
    expect(writeForm(form).description).toBe('Mine')
  })

  it('copies a part without what belongs to one part number', () => {
    const custom_fields = [
      { name: 'DigiKey Part Number', value: '1' },
      { name: 'Series', value: 'RC' },
    ]
    const copy = copyForm({
      component_type: 'Resistors', id: 'R1', quantity: '80', description: 'RES 1K', resistance_ohm: '1000',
      location: 'A1', datasheet_url: 'https://example.com/r1.pdf', custom_fields,
    })
    expect(copy.values).toMatchObject({ id: '', quantity: '1', datasheet_url: '', location: 'A1', resistance_ohm: '1000' })
    expect(copy.values.description).toBe('')
    expect(copy.customFields.map(({ name }) => name)).toEqual(['Series'])
  })
})

it('groups parts by location in natural order', () => {
  const places = groupByLocation([
    part('a', { location: 'Drawer 10' }), part('b'), part('c', { location: 'drawer 2' }), part('d', { location: 'Drawer 2' }),
  ])
  expect(places.map(({ name, parts }) => [name, parts.length])).toEqual([['drawer 2', 2], ['Drawer 10', 1], ['', 1]])
})

it('returns to a list as it was', () => {
  expect(backToPart('/parts?q=10k&selected=old', 'R 1')).toBe('/parts?q=10k&selected=R+1')
  expect(backToPart('/parts/details?q=10k&selected=old', 'R 1')).toBe('/parts/details?q=10k&selected=R+1')
  expect(backToPart('/matrix?type=LEDs', 'R1')).toBe('/matrix?type=LEDs')
})

it('opens the page of a part with the filters of the list', () => {
  expect(detailsUrl('A/B #1')).toBe('/parts/details?selected=A%2FB+%231')
  expect(detailsUrl('R2', '?q=10k&selected=R1')).toBe('/parts/details?q=10k&selected=R2')
})

it('writes file sizes short', () => {
  expect([300, 60_000, 3_600_000, 1_300_000_000].map(fileSize)).toEqual(['1 KB', '59 KB', '3.4 MB', '1,240 MB'])
})

describe('the error of a calculator', () => {
  it('has a sign, unless it rounds to nothing', () => {
    expect([0.42, -12.6, 0.04, -0.04, 0].map(formatError)).toEqual(['+0.4%', '−13%', '0%', '0%', '0%'])
  })
})
