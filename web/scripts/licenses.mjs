/** Collects the licenses of everything that ends up in the interface, because they have to go with it. */
import { execSync } from 'node:child_process'
import { existsSync, readdirSync, readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'

const web = fileURLToPath(new URL('..', import.meta.url))
const target = join(web, '../src/component_inventory/static/licenses.txt')
// Types and tools do not end up in it, but these two write parts of its styles.
const styles = ['tailwindcss', 'tw-animate-css'].map((name) => join(web, 'node_modules', name))
const listed = execSync('npm ls --omit=dev --all --parseable', { cwd: web, encoding: 'utf-8' }).trim().split(/\r?\n/)

const namesByText = new Map()
const add = (name, text) => namesByText.set(text, [...(namesByText.get(text) ?? []), name])
add('shadcn/ui', readFileSync(join(web, 'src/components/ui/LICENSE.txt'), 'utf-8').trim())
for (const folder of new Set([...listed.slice(1), ...styles])) {
  const { name, version } = JSON.parse(readFileSync(join(folder, 'package.json'), 'utf-8'))
  if (name.startsWith('@types/') || name === 'csstype') continue
  const file = readdirSync(folder).find((entry) => /^(licen[cs]e|copying)/i.test(entry))
  if (!file) throw new Error(`No license text found for ${name}.`)
  add(`${name} ${version}`, readFileSync(join(folder, file), 'utf-8').trim())
  if (name === 'occt-import-js') {
    // It contains another library, and the license of both asks to say where their source code is.
    const source = 'Source code: https://github.com/kovacsv/occt-import-js'
    add(`Open CASCADE Technology, in ${name} ${version}\n${source}`, readFileSync(join(folder, 'dist/license.occt.txt'), 'utf-8').trim())
  }
  if (name === 'zxing-wasm') {
    // It is made from another library, whose license it leaves out.
    add(`ZXing-C++, in ${name} ${version}`, readFileSync(join(web, 'licenses/zxing-cpp.txt'), 'utf-8').trim())
  }
}
if (!existsSync(join(target, '..'))) throw new Error('Build the interface first.')
const texts = [...namesByText].map(([text, names]) => `${names.sort().join('\n')}\n\n${text}`)
writeFileSync(target, `${texts.sort().join(`\n\n${'-'.repeat(80)}\n\n`)}\n`)
