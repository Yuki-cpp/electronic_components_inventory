/** The fields of a part, which the forms and the filters share. Their names are those of the API. */
import type { CustomField, ListName, Overview, RawForm } from './types'

export interface SpecField {
  name: string
  label: string
  placeholder?: string
  required?: boolean
  source?: ListName
  options?: 'diode_types'
  units?: 'capacitance' | 'inductance'
  defaultUnit?: string
}

const TOLERANCE = { name: 'tolerance_percent', label: 'Tolerance (± %)', placeholder: 'e.g. 1' }
const POWER = { name: 'power_w', label: 'Power (W)', placeholder: 'e.g. 0.125' }
const SIZE = { name: 'size_code', label: 'Size / case code', source: 'sizes', required: true } as const
const CURRENT = { name: 'current_a', label: 'Current rating (A)', placeholder: 'e.g. 1.5 or 500m' }

export const SPEC_FIELDS: Record<string, SpecField[]> = {
  Resistors: [
    { name: 'resistance_ohm', label: 'Resistance (Ω)', placeholder: 'e.g. 10.5k, 10K or 1M', required: true },
    // A jumper of 0 Ω has none. The app checks it, because it understands every way to write a value.
    TOLERANCE,
    { ...POWER, required: true },
    { ...SIZE, placeholder: 'e.g. 0603' },
  ],
  Capacitors: [
    {
      name: 'capacitance',
      label: 'Capacitance',
      placeholder: 'e.g. 100',
      units: 'capacitance',
      defaultUnit: 'uF',
      required: true,
    },
    { name: 'capacitor_type', label: 'Capacitor type / dielectric', placeholder: 'e.g. X7R', required: true },
    { ...TOLERANCE, placeholder: 'e.g. 10', required: true },
    { name: 'voltage_v', label: 'Voltage rating (V)', placeholder: 'e.g. 16', required: true },
    { ...SIZE, placeholder: 'e.g. 0805' },
  ],
  Inductors: [
    {
      name: 'inductance',
      label: 'Inductance',
      placeholder: 'e.g. 10',
      units: 'inductance',
      defaultUnit: 'uH',
      required: true,
    },
    CURRENT,
    { ...TOLERANCE, placeholder: 'e.g. 20' },
    { ...SIZE, placeholder: 'e.g. 0805' },
  ],
  LEDs: [
    { name: 'led_color', label: 'Color', placeholder: 'e.g. Red', source: 'led_colors', required: true },
    { ...SIZE, placeholder: 'e.g. 0603 or 5 mm' },
  ],
  Diodes: [
    { name: 'diode_type', label: 'Diode type', options: 'diode_types', required: true },
    { name: 'voltage_v', label: 'Zener or max reverse voltage (V)', placeholder: 'e.g. 5.1', required: true },
    CURRENT,
    { ...POWER, placeholder: 'e.g. 0.5' },
    { ...SIZE, placeholder: 'e.g. SOD-123' },
  ],
}

export interface PartValues {
  values: Record<string, string>
  customFields: CustomField[]
}

/** Turns what the API sent into text for every field. */
export function readForm(form: RawForm, defaults: Record<string, string> = {}): PartValues {
  const values: Record<string, string> = { capacitance_unit: 'uF', inductance_unit: 'uH', ...defaults }
  for (const [name, value] of Object.entries(form)) {
    if (typeof value === 'string' && (value || !(name in values))) values[name] = value
  }
  const customFields = Array.isArray(form.custom_fields) ? form.custom_fields.map((field) => ({ ...field })) : []
  return { values, customFields }
}

const amount = (text: string | undefined, unit: string) => {
  const [, number, prefix = ''] = /^(\d*\.?\d+)([kKmM]?)$/.exec(text?.trim() ?? '') ?? []
  if (!number) return ''
  // Large plain numbers read better as k or M, such as 4700 as 4.7 k.
  const [size, letter] = !prefix && +number >= 1e6 ? [1e6, 'M'] : !prefix && +number >= 1e3 ? [1e3, 'k'] : [1, prefix]
  return `${+(+number / +size).toPrecision(12)} ${letter === 'K' ? 'k' : letter}${unit}`
}

/** Describes a part by its specifications, such as "Resistor 10 kΩ ±1% 0.1 W 0603", or returns '' without any. */
export function describeValues(values: Record<string, string>) {
  const fields = SPEC_FIELDS[values.component_type] ?? []
  const has = (name: string) => fields.some((field) => field.name === name)
  const get = (name: string, unit: string) => (has(name) ? amount(values[name], unit) : '')
  const text = (name: string) => (has(name) ? (values[name]?.trim() ?? '') : '')
  const micro = (unit = '') => unit.replace('u', 'μ')
  const tolerance = text('tolerance_percent')
  const specs = [
    get('resistance_ohm', 'Ω'),
    get('capacitance', micro(values.capacitance_unit)),
    get('inductance', micro(values.inductance_unit)),
    get('voltage_v', 'V'),
    get('current_a', 'A'),
    text('capacitor_type'),
    tolerance && `±${tolerance}%`,
    get('power_w', 'W'),
    text('size_code'),
  ].filter(Boolean)
  const kind = text('led_color') || text('diode_type')
  const nouns: Record<string, string> = {
    Resistors: 'Resistor',
    Capacitors: 'Capacitor',
    Inductors: 'Inductor',
    LEDs: 'LED',
    Diodes: kind ? 'diode' : 'Diode',
  }
  if (!specs.length && !kind) return ''
  return [kind, nouns[values.component_type], ...specs].filter(Boolean).join(' ')
}

/** The form for a part like another one. What belongs to only one part number is left out. */
export function copyForm(form: RawForm): PartValues {
  const fields = Array.isArray(form.custom_fields) ? form.custom_fields : []
  return readForm(
    {
      ...form,
      id: '',
      quantity: '',
      datasheet_url: '',
      // The other types get a new one from their specifications.
      description: form.component_type === 'Others' ? form.description : '',
      custom_fields: fields.filter(({ name }) => !/(part number|mpn|description)$/i.test(name.trim())),
    },
    { quantity: '1' },
  )
}

const COMMON = ['component_type', 'id', 'description', 'quantity', 'minimum_quantity', 'category', 'location']

/** Returns what to send: the common fields, the fields of the chosen type, and the custom fields that have a name. */
export function writeForm({ values, customFields }: PartValues) {
  const names = [...COMMON, 'datasheet_url']
  for (const field of SPEC_FIELDS[values.component_type] ?? []) {
    names.push(field.name)
    if (field.units) names.push(`${field.name}_unit`)
  }
  return {
    ...Object.fromEntries(names.map((name) => [name, values[name] ?? ''])),
    description: values.description?.trim() || describeValues(values),
    custom_fields: customFields.filter((field) => field.name.trim() || field.value.trim()),
  }
}

export const unitOptions = (app: Pick<Overview, 'units'>, field: SpecField) => (field.units ? app.units[field.units] : [])
