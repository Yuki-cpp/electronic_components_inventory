export const count = (number: number, noun: string, plural = `${noun}s`) =>
  `${number.toLocaleString('en-US')} ${number === 1 ? noun : plural}`

/** The size of a file, such as 3.4 MB. */
export function fileSize(bytes: number) {
  const megabytes = bytes / 1024 / 1024
  if (megabytes < 0.1) return `${Math.max(1, Math.round(bytes / 1024))} KB`
  return `${megabytes.toLocaleString('en-US', { maximumFractionDigits: megabytes < 10 ? 1 : 0 })} MB`
}

export function joinNames(names: string[], word = 'and') {
  return names.length < 2 ? (names[0] ?? '') : `${names.slice(0, -1).join(', ')} ${word} ${names.at(-1)}`
}

export const partUrl = (id: string) => `/parts?${new URLSearchParams({ selected: id })}`

/** The page with everything about a part. It takes the filters of the list too, to go through its parts and back to it. */
export function detailsUrl(id: string, filters = '') {
  const parameters = new URLSearchParams(filters)
  parameters.set('selected', id)
  return `/parts/details?${parameters}`
}

/** A calculator, filled in from this part. */
export const calculatorUrl = (type: string, part: string) => `/calculators?${new URLSearchParams({ type, part })}`

export const compareUrl = (ids: string[]) => `/parts/compare?${new URLSearchParams(ids.map((id) => ['id', id]))}`

/** Returns to a list as it was, with this part open, or to the page of the part. */
export function backToPart(back: string, id: string) {
  const [path, query] = back.split('?')
  if (path !== '/parts' && path !== '/parts/details') return back
  const parameters = new URLSearchParams(query)
  parameters.set('selected', id)
  return `${path}?${parameters}`
}

/** Only web pages may be opened: a link could come from a KiCad file or a supplier. */
export const safeUrl = (url: string | null | undefined) => (url && /^https?:\/\//i.test(url) ? url : undefined)

/** Such as "+0.4%". What rounds to nothing has no sign. */
export function formatError(error: number) {
  const size = Math.abs(error)
  const text = size.toFixed(size < 10 ? 1 : 0)
  return Number(text) === 0 ? '0%' : `${error > 0 ? '+' : '−'}${text}%`
}

/** Says who gets in without a password. */
export const openTo = ({ is_server }: { is_server: boolean }) =>
  is_server
    ? 'Everyone who can reach this server can see and change your inventory, change the settings and save a backup, which holds your supplier keys.'
    : 'Everyone who uses this computer can see and change your inventory. Other devices that you let in need no password either, but they cannot change the settings.'
