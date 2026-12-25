import type { ListedPart } from './types'

export interface Sort {
  column: string
  isDown: boolean
}

type SortValue = string | number

/** Returns the value a part is sorted by in a column. Specification columns bring their own. */
export function sortValue(part: ListedPart, column: string, columns: string[]): SortValue {
  switch (column) {
    case 'Part number':
      return part.id
    case 'Value and specs':
      return part.value_key
    case 'Stock':
      return part.quantity
    case 'Refill':
      return Number(part.in_refill)
    case 'Library':
      return Number(part.in_library)
    case 'Location':
      return part.location ?? ''
    case 'KiCad':
      return Object.keys(part.cad).length
    case 'Datasheet':
      return part.has_datasheet ? 2 : part.datasheet_url ? 1 : 0
    default:
      return part.cells[columns.indexOf(column)]?.[1] ?? ''
  }
}

const compareText = new Intl.Collator('en', { numeric: true, sensitivity: 'base' }).compare

const isNumber = (value: SortValue) => value !== '' && Number.isFinite(Number(value))

export function sortParts(parts: ListedPart[], columns: string[], sort: Sort | null) {
  // A column of another part type may be gone. Then the list keeps the order of the app.
  if (!sort || (!FIXED_COLUMNS.has(sort.column) && !columns.includes(sort.column))) return parts
  return [...parts].sort((one, other) => {
    const a = sortValue(one, sort.column, columns)
    const b = sortValue(other, sort.column, columns)
    // Parts without a value go last, in both directions.
    if (a === '' || b === '') return Number(a === '') - Number(b === '')
    const order = isNumber(a) && isNumber(b) ? Number(a) - Number(b) : compareText(String(a), String(b))
    return sort.isDown ? -order : order
  })
}

export const FIXED_COLUMNS = new Set([
  'Part number',
  'Value and specs',
  'Stock',
  'Refill',
  'Library',
  'Location',
  'KiCad',
  'Datasheet',
])
