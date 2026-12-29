/** What the page that compares parts works out from them. */
import type { DrawingView, Part } from './types'

/** More would not fit beside each other. The API has the same limit for prices. */
export const MOST_COMPARED = 4

export interface TextRow {
  label: string
  /** One for each part. Empty if the part does not say. */
  texts: string[]
}

const plain = (text: string) => text.trim().toLowerCase()

export const isDifferent = (texts: string[]) => new Set(texts.map(plain)).size > 1

/** Lines up what each part says under a name. The part that says the most sets the order. */
export function lineUp(lists: [string, string][][]): TextRow[] {
  const rows = new Map<string, TextRow>()
  for (const list of [...lists].sort((one, other) => other.length - one.length)) {
    for (const [label] of list) {
      if (!rows.has(plain(label))) rows.set(plain(label), { label, texts: lists.map(() => '') })
    }
  }
  lists.forEach((list, index) => {
    for (const [label, text] of list) {
      const { texts } = rows.get(plain(label))!
      // A part can have two fields with the same name.
      texts[index] = texts[index] ? `${texts[index]}, ${text}` : text
    }
  })
  return [...rows.values()]
}

export const specRows = (parts: Part[]) => lineUp(parts.map((part) => part.specs))

export const fieldRows = (parts: Part[]) => lineUp(parts.map((part) => part.custom_fields.map(({ name, value }) => [name, value])))

const inMillimeters = (value: number) => (value < 1 ? value.toFixed(2) : value.toFixed(1)).replace(/\.?0+$/, '')

/** Such as "9 × 9 × 1.4 mm". A model can stand either way around, so the longer side comes first. */
export function describeExtent([x, y, z]: number[]) {
  return `${[Math.max(x, y), Math.min(x, y), z].map(inMillimeters).join(' × ')} mm`
}

/** Gives drawings frames of the same size, so that they show at the same scale. */
export function frameAlike(views: DrawingView[]): DrawingView[] {
  const side = Math.max(...views.map(({ box }) => Math.max(box[2], box[3])))
  return views.map((view) => {
    const [x, y, width, height] = view.box
    return { ...view, box: [x + (width - side) / 2, y + (height - side) / 2, side, side] }
  })
}
