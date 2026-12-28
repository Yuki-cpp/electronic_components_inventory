import { afterEach, expect, test, vi } from 'vitest'

import { fetchForParts, summarize } from './cad-sites'

const site = { name: 'EasyEDA', found: [] as string[], added: [] as string[], problem: '' }

test('each result reads as a sentence', () => {
  expect(summarize(site)).toBe('EasyEDA: has no files for exactly this part number.')
  expect(summarize({ ...site, found: ['EasyEDA'] })).toBe('EasyEDA: nothing new.')
  expect(summarize({ ...site, found: ['EasyEDA'], added: ['EasyEDA'] })).toBe('EasyEDA: added EasyEDA.')
  expect(summarize({ ...site, problem: 'It could not be reached.' })).toBe('EasyEDA: It could not be reached.')
})

afterEach(() => vi.unstubAllGlobals())

test('fetching for many parts stops when no website answers', async () => {
  const replies = [[{ ...site, found: ['EasyEDA'] }], [{ ...site, problem: 'Wait.' }], [site]]
  const ask = vi.fn(async () => Response.json({ sites: replies[ask.mock.calls.length - 1] }))
  vi.stubGlobal('fetch', ask)
  const steps: number[] = []
  expect(await fetchForParts(['A', 'B', 'C'], (done) => steps.push(done))).toEqual({ withFiles: 1, asked: 2, problems: ['Wait.'] })
  expect(steps).toEqual([1, 2])
})
