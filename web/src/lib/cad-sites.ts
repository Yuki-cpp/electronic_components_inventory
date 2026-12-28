/** Fetching KiCad files from the websites that allow it. */
import { request } from './api'
import type { FetchReply } from './types'

type Site = FetchReply['sites'][number]

const list = (names: string[]) => names.join(', ')

/** Says in a sentence what a website had. */
export function summarize({ name, found, added, problem }: Site) {
  if (problem) return `${name}: ${problem}`
  if (added.length) return `${name}: added ${list(added)}.`
  return found.length ? `${name}: nothing new.` : `${name}: has no files for exactly this part number.`
}

/** Fetches the files of many parts, one after the other, so that no website is asked too much at once. */
export async function fetchForParts(ids: string[], onProgress: (done: number) => void) {
  let withFiles = 0
  const problems = new Set<string>()
  for (const [index, id] of ids.entries()) {
    const { sites } = await request<FetchReply>('part/files/fetch', { method: 'POST', query: { id } })
    if (sites.some(({ found }) => found.length)) withFiles++
    for (const { problem } of sites) if (problem) problems.add(problem)
    onProgress(index + 1)
    // No website answers, so the rest would fail too.
    if (sites.every(({ problem }) => problem)) return { withFiles, asked: index + 1, problems: [...problems] }
  }
  return { withFiles, asked: ids.length, problems: [...problems] }
}
