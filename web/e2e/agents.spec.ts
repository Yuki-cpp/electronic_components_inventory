import { expect, test } from './fixtures'

test('an agent gets a key, changes the stock once it may, and is locked out again', async ({ page, open, app }) => {
  await open('/settings#agents')
  const section = page.getByRole('region', { name: 'AI agents' })
  await section.getByLabel('Name of the agent').fill('Claude Code')
  await section.getByRole('button', { name: 'Add agent' }).click()
  const connect = section.getByRole('region', { name: 'Connect Claude Code' })
  await expect(connect).toContainText(`${app.url}/mcp`)
  const header = await connect.getByText(/^Authorization: Bearer inventory_/).innerText()

  const use = async (name: string, args: object = {}) => {
    const reply = await page.request.post(`${app.url}/mcp`, {
      headers: { Authorization: header.replace('Authorization: ', '') },
      data: { jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name, arguments: args } },
    })
    return { status: reply.status(), result: reply.ok() ? (await reply.json()).result : undefined }
  }
  const change = { part: 'NRS5020T100MMGJ', change: -2, note: 'Test board' }
  expect((await use('change_stock', change)).result.isError).toBe(true)

  await section.getByRole('switch', { name: 'Claude Code may change the stock' }).click()
  await expect(page.getByText('Claude Code can now change the stock.')).toBeVisible()
  expect((await use('change_stock', change)).result.isError).toBe(false)

  await page.goto(app.url + '/parts/details?selected=NRS5020T100MMGJ&tab=files')
  const history = page.getByRole('list', { name: 'Changes of the stock' })
  await expect(history).toContainText('Agent: Claude Code, Test board')
  await history.getByRole('button', { name: 'Undo −2' }).click()
  await expect(history).toContainText('Undone: Claude Code, Test board')

  await page.goto(app.url + '/settings#agents')
  await expect(section).toContainText('Last used')
  // The key is gone for good.
  await expect(section).not.toContainText('inventory_')
  await section.getByRole('button', { name: 'Remove Claude Code' }).click()
  await page.getByRole('alertdialog').getByRole('button', { name: 'Remove' }).click()
  // The open dialog hides the page behind it, so the list would seem to be gone before the agent is.
  await expect(page.getByRole('alertdialog')).toBeHidden()
  await expect(section.getByRole('list', { name: 'Agents' })).toHaveCount(0)
  expect((await use('list_projects')).status).toBe(401)
})
