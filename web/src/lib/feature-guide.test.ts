import { expect, test } from 'vitest'

import { mergeUses, placeUrl } from './feature-guide'

test('uses that say the same are told once, and what is needed comes first', () => {
  const use = (title: string, is_required: boolean, text: string) => ({ feature: title, title, is_required, text })
  expect(mergeUses([use('Power', false, 'warns'), use('Supply', true, 'heat'), use('Compare', false, 'warns')])).toEqual([
    { titles: ['Supply'], text: 'heat', isRequired: true },
    { titles: ['Power', 'Compare'], text: 'warns', isRequired: false },
  ])
})

test('each place where something is missing has its page', () => {
  expect(placeUrl({ component_id: 'A&B', go: 'pins' })).toBe('/parts/pins?id=A%26B')
  expect(placeUrl({ component_id: 'A&B', go: 'files' })).toBe('/parts/details?selected=A%26B&tab=files')
  expect(placeUrl({ component_id: 'A', go: 'profile' }, 3)).toBe('/parts/profile?id=A')
  expect(placeUrl({ component_id: null, go: '' }, 3)).toBe('/projects/3')
  expect(placeUrl({ component_id: null, go: '' })).toBeUndefined()
})
