/** Fetching KiCad files from the websites that allow it. */
import type { FetchReply } from './types'

type Site = FetchReply['sites'][number]

const list = (names: string[]) => names.join(', ')

/** Says in a sentence what a website had. */
export function summarize({ name, found, added, problem }: Site) {
  if (problem) return `${name}: ${problem}`
  if (added.length) return `${name}: added ${list(added)}.`
  return found.length ? `${name}: nothing new.` : `${name}: has no files for exactly this part number.`
}
