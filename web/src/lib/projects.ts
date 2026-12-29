import type { Part, ProjectLine, ProjectStatus } from './types'

export const STATUSES: Record<ProjectStatus, string> = { idea: 'Idea', building: 'Building', done: 'Done' }
export const MAX_UNITS = 10_000
export const MAX_PER_UNIT = 100_000

export interface Pick {
  part: Part
  location: string | null
  needed: number
  /** What the stock allows. */
  available: number
  notes: string[]
}

/** The lines with the parts of the projects among them in the place of those projects. */
export const allParts = (lines: ProjectLine[]) => lines.flatMap((line) => (line.module ? line.parts : [line]))

/** The parts to take for a build, each once even if several lines have it. */
export function listPicks(lines: ProjectLine[]): Pick[] {
  const picks = new Map<string, Pick>()
  for (const { component, needed, note } of allParts(lines)) {
    if (!component) continue
    const pick = picks.get(component.id) ?? { part: component, location: component.location, needed: 0, available: 0, notes: [] }
    pick.needed += needed
    pick.available = Math.min(pick.needed, component.quantity)
    if (note) pick.notes.push(note)
    picks.set(component.id, pick)
  }
  return [...picks.values()]
}

const LARGEST = 2000

/** Makes a large photo smaller, so that pages with photos stay fast. This also drops the place it was taken at. */
export async function shrinkPhoto(file: File): Promise<File> {
  if (!/^image\/(jpeg|webp|png)$/.test(file.type)) return file
  const picture = await createImageBitmap(file).catch(() => null)
  if (!picture) return file
  const scale = Math.min(1, LARGEST / Math.max(picture.width, picture.height))
  // A small drawing or screenshot stays sharp as it is.
  if (scale === 1 && file.type !== 'image/jpeg') return file
  const canvas = document.createElement('canvas')
  canvas.width = Math.round(picture.width * scale)
  canvas.height = Math.round(picture.height * scale)
  const context = canvas.getContext('2d')!
  // JPEG has no transparency, which would turn black.
  context.fillStyle = '#fff'
  context.fillRect(0, 0, canvas.width, canvas.height)
  context.drawImage(picture, 0, 0, canvas.width, canvas.height)
  picture.close()
  const smaller = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.88))
  return smaller ? new File([smaller], file.name.replace(/\.\w+$/, '') + '.jpg', { type: 'image/jpeg' }) : file
}
