import { expect, test } from './fixtures'

const PAGES = [
  ['/projects/1/power', 'Power budget'],
  ['/projects/1/supply-designer', 'Supply designer'],
  ['/projects/supply-designer', 'Supply designer'],
  ['/projects/1/connections', 'Connection check'],
  ['/projects/1/pins', 'Pin planner'],
  ['/projects/1/diagram', 'Block diagram'],
  ['/projects/1/tray', '3D parts tray'],
  ['/projects/1/calculators', 'Calculators for parts'],
  ['/projects/compare', 'Project comparison'],
  ['/calculators?type=filter', 'RC filter'],
  ['/calculators?type=width', 'Trace and wire width'],
  ['/calculators?type=led', 'Calculators for parts'],
]

test.use({ hasTouch: true })

test('every feature explains itself on a phone, without hovering', async ({ page, open }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  for (const [path, title] of PAGES) {
    await open(path)
    await page.getByRole('button', { name: 'How it works' }).first().tap()
    const help = page.getByRole('dialog', { name: `How it works: ${title}` })
    await expect(help.getByRole('region', { name: 'Steps' }).getByRole('listitem').first()).toBeVisible()
    await expect(help.getByRole('region', { name: 'What it needs' }).getByRole('listitem').first()).toBeVisible()
    // Nothing sticks out at the side.
    expect(await help.evaluate((box) => box.scrollWidth - box.clientWidth), path).toBeLessThanOrEqual(0)
    await help.getByRole('button', { name: 'Close' }).tap()
    await expect(help).toBeHidden()
  }
})

test('a project says what a feature still lacks, and it is filled in right there', async ({ page, open }) => {
  await open('/parts/new')
  const id = 'GUIDE-LDO'
  await page.evaluate(async (part) => {
    const send = (path: string, body: unknown) =>
      fetch(`/api/${path}`, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Inventory': '1' }, body: JSON.stringify(body) }).then((reply) => reply.json())
    await send('parts', { id: part, component_type: 'Others', description: 'IC REG LINEAR 1A SOT223', quantity: 2 })
    const { id: project } = await send('projects', { name: 'Guided' })
    await send(`projects/${project}/parts`, { parts: [{ component_id: part, quantity: 1 }] })
    window.history.replaceState(null, '', `/projects/${project}/power`)
  }, id)
  await page.reload()
  const notice = page.getByRole('region', { name: 'Still missing' })
  await expect(notice).toContainText('The project has no power source yet.')
  await notice.getByRole('button', { name: `Fill in the values of ${id}` }).click()
  const form = page.getByRole('dialog', { name: `Datasheet values of ${id}` })
  await expect(form.getByText('The voltage it makes.', { exact: false })).toBeVisible()
  await expect(form.getByText('Needed for power budget and supply designer').first()).toBeVisible()
  await form.getByLabel('Type').selectOption('linear')
  await form.getByLabel('Fixed output voltage').fill('3.3 V')
  await form.getByRole('button', { name: 'Save' }).click()
  await expect(form).toBeHidden()
  await expect(notice.getByRole('button', { name: `Fill in the values of ${id}` })).toBeHidden()

  await open(`/parts/details?selected=${id}&tab=specs`)
  const ready = page.getByRole('region', { name: 'Ready for' })
  await expect(ready.getByRole('listitem').filter({ hasText: 'Power budget' }).getByRole('img', { name: 'Ready' })).toBeVisible()
  await expect(ready.getByRole('listitem').filter({ hasText: 'Calculators' })).toHaveCount(0)
})
