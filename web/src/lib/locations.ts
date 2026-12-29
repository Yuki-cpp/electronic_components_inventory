import type { Part } from './types'

const compare = new Intl.Collator('en', { numeric: true, sensitivity: 'base' }).compare

/** Puts the parts under their storage location, in natural order. Parts without one go last, under ''. */
export function groupByLocation<Item extends Pick<Part, 'location'>>(parts: Item[]) {
  const places = new Map<string, { name: string; parts: Item[] }>()
  for (const part of parts) {
    const name = part.location?.trim() ?? ''
    // "drawer a1" and "Drawer A1" are the same drawer.
    const key = name.toLowerCase()
    const place = places.get(key)
    if (place) place.parts.push(part)
    else places.set(key, { name, parts: [part] })
  }
  return [...places.values()].sort((a, b) => Number(!a.name) - Number(!b.name) || compare(a.name, b.name))
}
