import { expect, test } from 'vitest'

import { summarize } from './cad-sites'

const site = { name: 'EasyEDA', found: [] as string[], added: [] as string[], problem: '' }

test('each result reads as a sentence', () => {
  expect(summarize(site)).toBe('EasyEDA: has no files for exactly this part number.')
  expect(summarize({ ...site, found: ['EasyEDA'] })).toBe('EasyEDA: nothing new.')
  expect(summarize({ ...site, found: ['EasyEDA'], added: ['EasyEDA'] })).toBe('EasyEDA: added EasyEDA.')
  expect(summarize({ ...site, problem: 'It could not be reached.' })).toBe('EasyEDA: It could not be reached.')
})
