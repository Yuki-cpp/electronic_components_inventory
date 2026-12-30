import type { Page } from '@playwright/test'

import { expect, test } from './fixtures'

/** Sends a request like the app does, and returns the answer. */
async function send(page: Page, method: string, path: string, data: object) {
  const url = new URL(`/api/${path}`, page.url()).href
  const response = await page.request.fetch(url, { method, data, headers: { 'X-Inventory': '1' } })
  expect(response.ok(), await response.text()).toBe(true)
  return response.json()
}

test('a project connects its power, and lists the companions it lacks', async ({ page, open }) => {
  await open('/projects')
  const { id } = await send(page, 'POST', 'projects', { name: 'Connected board' })
  for (const part of ['CONNECT-MCU', 'CONNECT-LDO', 'CONNECT-USB'])
    await send(page, 'POST', 'parts', { id: part, component_type: 'Others', description: `Made-up ${part}`, quantity: 1 })
  await send(page, 'PUT', 'part/profile?id=CONNECT-USB', { profile: { outputs: [{ key: 'VBUS', kind: 'source', voltage: '5 V', max_current: '500 mA' }] } })
  await send(page, 'PUT', 'part/profile?id=CONNECT-LDO', {
    profile: {
      inputs: [{ key: 'VIN', min_v: '4.5 V', max_v: '15 V' }],
      outputs: [{ key: 'VOUT', kind: 'linear', from: 'VIN', voltage: '3.3 V' }],
    },
  })
  await send(page, 'PUT', 'part/profile?id=CONNECT-MCU', { profile: { inputs: [{ key: 'VDD', min_v: '2 V', max_v: '3.6 V', current: '50 mA' }] } })
  await send(page, 'POST', 'part/companions?id=CONNECT-MCU', { type: 'Others', name: 'Made-up 8 MHz crystal', purpose: 'Clock' })
  await send(page, 'POST', 'part/companions?id=CONNECT-MCU', { type: 'Others', name: 'Made-up debug header', purpose: 'Programming' })
  const parts = ['CONNECT-USB', 'CONNECT-LDO', 'CONNECT-MCU'].map((component_id) => ({ component_id, quantity: 1 }))
  await send(page, 'POST', `projects/${id}/parts`, { parts })

  await open(`/projects/${id}/power`)
  const attention = page.getByRole('region', { name: 'What needs attention' })
  await expect(attention).toContainText('CONNECT-MCU: It is on no rail yet')
  await attention.getByRole('button', { name: 'Show CONNECT-MCU' }).click()
  await expect(page.getByRole('listitem', { name: 'CONNECT-MCU', exact: true })).toBeFocused()
  // The regulator goes first, and the rail that it makes then suits the microcontroller.
  await page.getByRole('button', { name: 'Connect what fits' }).click()
  await expect(page.getByLabel('Rail of CONNECT-MCU')).toHaveValue(/\d+/)
  await expect(page.getByText('No problems found with the rails and voltages.')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Connect what fits' })).toHaveCount(0)

  await page.getByRole('navigation', { name: 'Project' }).getByRole('link', { name: 'Companions' }).click()
  await expect(page.getByText('2 companions not in the project yet.')).toBeVisible()
  await page.getByRole('button', { name: 'Do without Made-up debug header' }).click()
  await expect(page.getByText('This project does without it')).toBeVisible()
  await expect(page.getByRole('listitem').filter({ hasText: 'This project does without it' })).not.toContainText('×')
  await page.getByRole('button', { name: 'Add it as a part to buy' }).click()
  await expect(page.getByText('In the project as a part to buy')).toBeVisible()
  await expect(page.getByText('Every companion that is needed is in the project.')).toBeVisible()
  await page.getByRole('button', { name: 'Use Made-up debug header after all' }).click()
  await expect(page.getByText('1 companion not in the project yet.')).toBeVisible()
  // The app cannot tell that this is one, so the user says so.
  await page.getByLabel('Part of the project that is Made-up debug header').selectOption('CONNECT-USB')
  await expect(page.getByText('In the project as CONNECT-USB')).toBeVisible()
  await page.getByRole('button', { name: 'Choose again for Made-up debug header' }).click()
  await expect(page.getByText('1 companion not in the project yet.')).toBeVisible()
})

test('the missing companions are added with the parts picked in their rows', async ({ page, open }) => {
  await open('/projects')
  const { id } = await send(page, 'POST', 'projects', { name: 'Picked board' })
  for (const part of ['PICK-CHIP', 'PICK-A', 'PICK-B'])
    await send(page, 'POST', 'parts', { id: part, component_type: 'Others', description: part === 'PICK-CHIP' ? 'Chip' : 'Pickable gizmo', quantity: 5 })
  await send(page, 'POST', 'part/companions?id=PICK-CHIP', { type: 'Others', name: 'pickable gizmo', purpose: 'Test' })
  await send(page, 'POST', `projects/${id}/parts`, { parts: [{ component_id: 'PICK-CHIP', quantity: 1 }] })
  await open(`/projects/${id}/companions`)
  const pick = page.getByLabel('Part for pickable gizmo')
  const other = (await pick.inputValue()) === 'PICK-A' ? 'PICK-B' : 'PICK-A'
  await pick.selectOption(other)
  await page.getByRole('button', { name: 'Add the 1 missing one' }).click()
  await expect(page.getByText(`In the project as ${other}`)).toBeVisible()
})
